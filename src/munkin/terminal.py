"""A live Claude Code session drawn inside the app: `claude attach` in a pseudo-terminal."""
import asyncio
import base64
import binascii
import fcntl
import os
import pty
import re
import signal
import struct
import subprocess
import termios
import time
from collections import namedtuple

import pyte
from rich.segment import Segment
from rich.style import Style
from textual import events
from textual.geometry import Offset
from textual.message import Message
from textual.strip import Strip
from textual.widget import Widget

from .copying import Selectable
from .keys import encode_key

# "!" replaces the arrow while typing a shell command
PROMPTS = ("❯", "!")
RULE = "───"
READY_TIMEOUT = 20
# pyte stores private modes shifted by five bits; these are the ones that ask for mouse events
MOUSE_MODES = {mode << 5 for mode in (1000, 1002, 1003)}
WHEEL_UP, WHEEL_DOWN = 64, 65
# A session has one size for everyone who looks at it: the last one asked for, here or in another window.
# Within this time after asking for ours, a full repaint is the answer to it
SETTLE_SECONDS = 1.5
# Asking for the size it already had is ignored, so a different one goes first
NUDGE_SECONDS = 0.15
MOVING, NO_BUTTON = 32, 3

# Escape sequences with text: 8 is a link, 52 the clipboard. pyte knows neither
OSC = re.compile(rb"\x1b\](\d+);(.*?)(?:\x07|\x1b\\)", re.DOTALL)
# How keys are to be sent, and questions about the terminal. Claude Code sends these to Ghostty and others that
# support them. pyte drops the sign and takes "ESC[>4;2m" for an underline and "ESC[>5u" for a move of the cursor
PRIVATE = re.compile(rb"\x1b\[[<>=][0-9;:]*[ -/]*[@-~]")
# Either of them may be cut in two
UNFINISHED = re.compile(rb"\x1b(?:\][^\x07]*|\[[<>=]?[0-9;:]*)?$")
LONGEST_OSC = 1 << 20

LinkedChar = namedtuple("LinkedChar", [*pyte.screens.Char._fields, "link"])


def color(name: str) -> str | None:
    if name == "default":
        return None
    if len(name) == 6 and all(c in "0123456789abcdefABCDEF" for c in name):
        return f"#{name}"
    # pyte calls yellow "brown"
    return name.replace("brown", "yellow").replace("bright", "bright_")


class Screen(pyte.Screen):
    """pyte fails on a few private sequences Claude Code sends; they do not affect the picture."""

    def __init__(self, columns: int, lines: int, reply) -> None:
        self.reply, self.link = reply, ""
        # Set when everything is painted anew, which happens only after a change of size
        self.repainted = False
        super().__init__(columns, lines)

    def select_graphic_rendition(self, *attrs: int, private: bool = False) -> None:
        if not private:
            super().select_graphic_rendition(*attrs)
            self.set_link(self.link)

    def set_link(self, link: str) -> None:
        """Text drawn from now on carries this link; empty ends it."""
        self.link = link
        style = self.cursor.attrs[:len(pyte.screens.Char._fields)]
        self.cursor.attrs = LinkedChar(*style, link) if link else pyte.screens.Char(*style)

    def erase_in_display(self, how: int = 0, *args, **kwargs) -> None:
        self.repainted |= how == 2
        super().erase_in_display(how, *args, **kwargs)

    def write_process_input(self, data: str) -> None:
        self.reply(data)


class Terminal(Selectable, Widget, can_focus=True):
    class Left(Message):
        """The user asked to go back to the list."""

    class ToggleFull(Message):
        """The user asked for the whole window, or for the list next to it again."""

    class Ended(Message):
        def __init__(self, terminal: "Terminal") -> None:
            super().__init__()
            self.terminal = terminal

    def __init__(self, session_id: str) -> None:
        super().__init__()
        self.session_id = session_id
        self.screen_buffer = Screen(80, 24, self.write)
        self.stream = pyte.ByteStream(self.screen_buffer)
        self.process: subprocess.Popen | None = None
        self.master = -1
        self.unfinished = b""
        self.down: events.MouseDown | None = None
        self.held_back = self.dragged = False
        # When we last asked for our size; none before the first picture
        self.sized_at: float | None = None
        # Another window changed the size, and whether we already took it back without being asked
        self.resized_elsewhere = self.took_back = False

    # ---- process ----

    def on_resize(self, event: events.Resize) -> None:
        columns, lines = event.size
        if not columns or not lines:
            return
        self.screen_buffer.resize(lines, columns)
        if self.process is None:
            self.open(columns, lines)
        elif self.master >= 0:
            self.ask_for_size(columns, lines)

    def ask_for_size(self, columns: int, lines: int) -> None:
        if self.master >= 0:
            self.sized_at = time.monotonic()
            self.set_size(columns, lines)
            # The child has no controlling terminal, so the kernel does not send this itself
            self.process.send_signal(signal.SIGWINCH)

    def notice_resize(self) -> None:
        """Finds out from a repaint nobody here asked for that another window changed the size."""
        repainted, self.screen_buffer.repainted = self.screen_buffer.repainted, False
        if self.sized_at is None:
            self.sized_at = time.monotonic()
        elif repainted and time.monotonic() - self.sized_at > SETTLE_SECONDS:
            self.resized_elsewhere = True
            # Only once, and only while this window is in use: two windows must not fight over it
            if self.app.app_focus and self.is_on_screen and not self.took_back:
                self.took_back = True
                self.set_timer(NUDGE_SECONDS, self.take_back_size)

    def take_back_size(self) -> None:
        columns, lines = self.size
        if self.resized_elsewhere and columns > 1 and lines and self.master >= 0:
            self.resized_elsewhere = False
            self.ask_for_size(columns - 1, lines)
            self.set_timer(NUDGE_SECONDS, lambda: self.ask_for_size(*self.size) if self.size.area else None)

    def used(self) -> None:
        """The user is working here now, so the session should fit this window."""
        self.took_back = False
        self.take_back_size()

    def on_show(self) -> None:
        self.used()

    def on_focus(self) -> None:
        self.used()

    def set_size(self, columns: int, lines: int) -> None:
        fcntl.ioctl(self.master, termios.TIOCSWINSZ, struct.pack("HHHH", lines, columns, 0, 0))

    def open(self, columns: int, lines: int) -> None:
        self.master, child = pty.openpty()
        self.set_size(columns, lines)
        env = os.environ | {"TERM": "xterm-256color", "COLORTERM": "truecolor"}
        self.process = subprocess.Popen(["claude", "attach", self.session_id], stdin=child, stdout=child, stderr=child,
                                        env=env, start_new_session=True)
        os.close(child)
        os.set_blocking(self.master, False)
        asyncio.get_running_loop().add_reader(self.master, self.read)

    def read(self) -> None:
        try:
            data = os.read(self.master, 65536)
        except BlockingIOError:
            return
        except OSError:
            data = b""
        if data:
            self.feed(data)
            self.notice_resize()
            self.show_cursor()
            if not self.pressed:
                # The text under the selection may have moved
                self.unpick()
            self.refresh()
        else:
            self.close()
            self.post_message(self.Ended(self))

    def feed(self, data: bytes) -> None:
        data = self.unfinished + data
        self.unfinished = b""
        if (cut := UNFINISHED.search(data)) and len(cut.group()) < LONGEST_OSC:
            data, self.unfinished = data[:cut.start()], cut.group()
        data = PRIVATE.sub(b"", data)
        position = 0
        for found in OSC.finditer(data):
            self.stream.feed(data[position:found.start()])
            position = found.end()
            kind, _, value = found.group(2).partition(b";")
            if found.group(1) == b"8":
                self.screen_buffer.set_link(value.decode(errors="ignore"))
            elif found.group(1) == b"52" and self.display:
                self.copy_for_session(value)
        self.stream.feed(data[position:])

    def copy_for_session(self, encoded: bytes) -> None:
        try:
            text = base64.b64decode(encoded, validate=True).decode()
        except (binascii.Error, UnicodeDecodeError):
            return
        if text:
            self.app.copy_to_clipboard(text)

    def close(self) -> None:
        """Ends the view only. The session keeps running under Claude Code's own supervisor."""
        if self.master < 0:
            return
        asyncio.get_running_loop().remove_reader(self.master)
        os.close(self.master)
        self.master = -1
        # attach ignores SIGTERM
        self.process.kill()
        self.process.wait()

    def on_unmount(self) -> None:
        self.close()

    def write(self, text: str) -> None:
        if self.master >= 0 and text:
            try:
                os.write(self.master, text.encode())
            except OSError:
                # The process just ended; read() reports it
                pass

    # ---- input ----

    def prompt_row(self) -> int | None:
        """First row of the input the cursor is in, or None when it is not in one, as in a dialog.

        Earlier messages start with the same arrow; only the input has a rule right above it.
        """
        lines = self.screen_buffer.display
        for y in range(min(self.screen_buffer.cursor.y, len(lines) - 1), 0, -1):
            if lines[y].startswith(RULE):
                return None
            if lines[y].startswith(PROMPTS) and lines[y - 1].startswith(RULE):
                return y
        return None

    @property
    def at_prompt_start(self) -> bool:
        """The cursor is at the start of the input, which is where it sits when the input is empty."""
        cursor = self.screen_buffer.cursor
        return cursor.x <= 2 and cursor.y == self.prompt_row()

    @property
    def typing(self) -> bool:
        """There is text before the cursor, so the left arrow has somewhere to go."""
        return self.prompt_row() is not None and not self.at_prompt_start

    async def send_message(self, text: str) -> bool:
        """Types a whole message and sends it. Returns False, typing nothing, if the input never became free."""
        for _ in range(READY_TIMEOUT * 10):
            # No process yet means the view is still being placed on screen
            ended = self.process is not None and self.master < 0
            if self.at_prompt_start or ended:
                break
            await asyncio.sleep(0.1)
        if not self.at_prompt_start or ended:
            return False
        self.paste(text)
        # Enter right after a paste is taken as part of it
        await asyncio.sleep(0.5)
        self.write("\r")
        return True

    def paste(self, text: str) -> None:
        # An escape inside the text could end the paste early and be run as keystrokes
        self.write(f"\x1b[200~{text.replace(chr(27), '')}\x1b[201~")

    def on_key(self, event: events.Key) -> None:
        event.stop()
        event.prevent_default()
        self.used()
        if event.key == "ctrl+z" or (event.key == "left" and not self.typing):
            self.post_message(self.Left())
        elif event.key == "ctrl+backslash":
            self.post_message(self.ToggleFull())
        else:
            self.write(encode_key(event.key, event.character))

    def on_paste(self, event: events.Paste) -> None:
        event.stop()
        self.paste(event.text)

    # ---- mouse ----

    # Claude Code handles the mouse itself: placing the cursor, picking options, unfolding output, selecting and copying.
    # Only if it does not ask for the mouse does the selection of Selectable take over.

    def send_mouse(self, event: events.MouseEvent, button: int, end: str = "M") -> None:
        button += 4 * event.shift + 8 * event.meta + 16 * event.ctrl
        # Dragging can leave the widget
        x = min(max(event.x, 0), self.screen_buffer.columns - 1) + 1
        y = min(max(event.y, 0), self.screen_buffer.lines - 1) + 1
        self.write(f"\x1b[<{button};{x};{y}{end}")

    def takes(self, event: events.MouseEvent) -> bool:
        if not MOUSE_MODES & self.screen_buffer.mode:
            return False
        event.stop()
        event.prevent_default()
        return True

    def on_mouse_down(self, event: events.MouseDown) -> None:
        if self.takes(event):
            self.capture_mouse()
            self.down, self.dragged = event, False
            # The click that brings the keys here must not also pick an option, such as "Yes" in a permission prompt
            self.held_back = not self.has_focus and self.prompt_row() is None
            if not self.held_back:
                self.send_mouse(event, event.button - 1)

    def on_mouse_move(self, event: events.MouseMove) -> None:
        if not self.takes(event):
            return
        if not self.down:
            if self.has_focus:
                self.send_mouse(event, MOVING + NO_BUTTON)
        elif (event.x, event.y) != (self.down.x, self.down.y) or self.dragged:
            if self.held_back:
                self.send_mouse(self.down, self.down.button - 1)
            self.held_back, self.dragged = False, True
            self.send_mouse(event, MOVING + self.down.button - 1)

    def on_mouse_up(self, event: events.MouseUp) -> None:
        if self.takes(event):
            self.release_mouse()
            if self.down and not self.held_back:
                self.send_mouse(event, self.down.button - 1, "m")
            # Selecting text leaves the keys where they are
            if self.down and not self.dragged:
                self.focus()
            self.down = None

    def on_click(self, event: events.Click) -> None:
        self.takes(event)

    def on_mouse_scroll_up(self, event: events.MouseScrollUp) -> None:
        if self.takes(event):
            self.send_mouse(event, WHEEL_UP)

    def on_mouse_scroll_down(self, event: events.MouseScrollDown) -> None:
        if self.takes(event):
            self.send_mouse(event, WHEEL_DOWN)

    # ---- drawing ----

    def show_cursor(self) -> None:
        # Input methods place their candidate window at the real cursor
        if self.has_focus:
            cursor = self.screen_buffer.cursor
            self.app.cursor_position = self.content_region.offset + Offset(cursor.x, cursor.y)

    def draw_line(self, y: int) -> Strip:
        buffer, width = self.screen_buffer, self.size.width
        if y >= buffer.lines:
            return Strip.blank(width)
        cursor = buffer.cursor
        cursor_x = cursor.x if self.has_focus and not cursor.hidden and cursor.y == y else -1
        segments, row = [], buffer.buffer[y]
        for x in range(min(width, buffer.columns)):
            cell = row[x]
            # The right half of a wide character is stored as an empty cell
            if cell.data:
                style = Style(color=color(cell.fg), bgcolor=color(cell.bg), bold=cell.bold, italic=cell.italics,
                              underline=cell.underscore, strike=cell.strikethrough,
                              reverse=cell.reverse != (x == cursor_x), link=getattr(cell, "link", None))
                segments.append(Segment(cell.data, style))
        return Strip(Segment.simplify(segments)).adjust_cell_length(width)
