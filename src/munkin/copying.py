"""Select text with the mouse and copy it. The app receives the mouse, so the terminal's own selection does not work."""
import os
import re
import shutil
import subprocess

from rich.cells import cell_len
from rich.segment import Segment
from rich.style import Style
from textual import events
from textual.containers import VerticalScroll
from textual.message import Message
from textual.strip import Strip
from textual.timer import Timer

CLIPBOARD_COMMANDS = (["pbcopy"], ["wl-copy"], ["xclip", "-selection", "clipboard"], ["xsel", "--clipboard", "--input"])
# An id, path or link counts as one word, also when it touches Chinese text
WORD = re.compile(r"[A-Za-z0-9_\-./:@#?=&%+~]+|[^\W\x00-\x7f]+")

SCROLL_SECONDS = 0.05


def copy_with_command(text: str) -> bool:
    """False when there is no command for it, or when it would reach the clipboard of a remote machine."""
    if "SSH_CONNECTION" in os.environ:
        return False
    command = next((c for c in CLIPBOARD_COMMANDS if shutil.which(c[0])), None)
    if not command:
        return False
    try:
        # pbcopy reads its input in the locale's encoding
        subprocess.run(command, input=text.encode(), env=os.environ | {"LC_ALL": "en_US.UTF-8"}, timeout=3, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return False
    return True


def whole_characters(text: str, start: int, end: int) -> tuple[int, int]:
    """Widens a range of cells so it does not cut a wide character in half."""
    x = 0
    first, last = None, 0
    for character in text:
        width = cell_len(character)
        if x + width > start and x < end:
            first = x if first is None else first
            last = x + width
        x += width
    return (start, start) if first is None else (first, last)


class Selectable:
    """For widgets whose lines can be selected. Not a widget itself: Textual takes the default style of the first one it inherits from.

    Subclasses that draw themselves override draw_line, not render_line."""

    # Textual's own selection does not work on these contents
    ALLOW_SELECT = False
    # Selecting text must not move the keys to this widget; a plain click does
    FOCUS_ON_CLICK = False

    class Copied(Message):
        def __init__(self, text: str) -> None:
            super().__init__()
            self.text = text

    pressed: tuple[int, int] | None = None
    # Where a selection started; Shift+click extends from here
    origin: tuple[int, int] = (0, 0)
    scrolling: Timer | None = None
    # Both ends as (line, cell); the second cell is not included
    picked: tuple[tuple[int, int], tuple[int, int]] | None = None

    def draw_line(self, y: int) -> Strip:
        return super().render_line(y)

    def range_on(self, y: int, text: str) -> tuple[int, int] | None:
        if not self.picked or not self.picked[0][0] <= y <= self.picked[1][0]:
            return None
        (first, start), (last, end) = self.picked
        end_of_text = cell_len(text.rstrip())
        found = whole_characters(text, start if y == first else 0, min(end, end_of_text) if y == last else end_of_text)
        return found if found[0] < found[1] else None

    def render_line(self, y: int) -> Strip:
        strip = self.draw_line(y)
        found = self.range_on(y, strip.text)
        if not found:
            return strip
        background = self.app.palette.selected
        style = Style(bgcolor=background) if background else Style(reverse=True)
        middle = [Segment(s.text, (s.style or Style()) + style) for s in strip.crop(*found)]
        return Strip([*strip.crop(0, found[0]), *middle, *strip.crop(found[1])], strip.cell_length)

    def unpick(self) -> None:
        if self.picked:
            self.picked = None
            self.refresh()

    def copy(self) -> None:
        lines = []
        for y in range(max(0, self.picked[0][0]), min(self.picked[1][0] + 1, self.size.height)):
            strip = self.draw_line(y)
            found = self.range_on(y, strip.text)
            lines.append(strip.crop(*found).text if found else "")
        if text := "\n".join(lines).strip("\n"):
            self.post_message(self.Copied(text))

    def on_mouse_down(self, event: events.MouseDown) -> None:
        if event.button == 1:
            self.unpick()
            self.pressed = self.origin if event.shift else (event.y, event.x)
            self.origin = self.pressed
            self.capture_mouse()
            if event.shift:
                self.pick_to(event.y, event.x)

    def on_mouse_move(self, event: events.MouseMove) -> None:
        if self.pressed and (self.picked or (event.y, event.x) != self.pressed):
            self.pick_to(event.y, event.x)
            self.scroll_at_edge(event.screen_y, event.x)

    def pick_to(self, y: int, x: int) -> None:
        start, end = sorted((self.pressed, (y, x)))
        self.picked = (start, (end[0], end[1] + 1))
        self.refresh()

    def scroll_at_edge(self, screen_y: int, x: int) -> None:
        """Keeps scrolling, and selecting, while the mouse is held past the top or bottom."""
        self.stop_scrolling()
        view = self.parent
        if not isinstance(view, VerticalScroll):
            return
        step = -1 if screen_y < view.region.y else 1 if screen_y >= view.region.bottom else 0
        if step:
            def scroll() -> None:
                view.scroll_relative(y=step, animate=False)
                edge = view.region.y if step < 0 else view.region.bottom - 1
                self.pick_to(edge - view.region.y + round(view.scroll_y), x)
            self.scrolling = self.set_interval(SCROLL_SECONDS, scroll)

    def stop_scrolling(self) -> None:
        if self.scrolling:
            self.scrolling.stop()
            self.scrolling = None

    def on_mouse_up(self) -> None:
        self.stop_scrolling()
        self.release_mouse()
        if self.pressed and self.picked:
            self.copy()
        self.pressed = None

    def on_click(self, event: events.Click) -> None:
        if self.picked:
            # The end of a drag
            return
        if event.chain == 2:
            text = self.draw_line(event.y).text
            for word in WORD.finditer(text):
                start, end = cell_len(text[:word.start()]), cell_len(text[:word.end()])
                if start <= event.x < end:
                    self.picked = ((event.y, start), (event.y, end))
                    self.refresh()
                    self.copy()
        elif event.chain == 3:
            self.picked = ((event.y, 0), (event.y, self.size.width))
            self.refresh()
            self.copy()
        elif self.can_focus:
            self.focus()
