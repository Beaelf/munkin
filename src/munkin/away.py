"""What the window shows while you are away from your desk: nothing about your work."""
import fcntl
import random
import struct
import sys
import termios
import threading
import time

from rich.segment import Segment
from rich.style import Style
from textual import events
from textual.app import ComposeResult
from textual.message import Message
from textual.screen import Screen
from textual.strip import Strip
from textual.widget import Widget

from . import cat_and_mouse, film
from .asking import Pictures
from .theme import LIGHT

FRAME_SECONDS = 0.1
# Orders the terminal has not taken yet. With more, frames are left out
MAX_BEHIND = 2


class Page(Widget):
    """An almost empty page with a cat and a mouse on it."""

    def on_mount(self) -> None:
        # Not the same scene every time
        self.began = time.monotonic() - random.uniform(0, 3000)
        self.cells: list[list[tuple[str, str | None, str | None]]] = []
        self.next_frame()
        self.set_interval(FRAME_SECONDS, self.next_frame)

    def next_frame(self) -> None:
        width, height = self.size
        if width and height:
            # Of an unknown background the darker colours are right: they show on both
            self.cells = cat_and_mouse.draw(time.monotonic() - self.began, width, height, light=self.app.palette is LIGHT)
        self.refresh()

    def render_line(self, y: int) -> Strip:
        if y >= len(self.cells):
            return Strip.blank(self.size.width)
        return Strip([Segment(char, Style(color=front, bgcolor=back)) for char, front, back in self.cells[y]]).simplify()


class Cinema(Widget):
    """Plays the film in the middle of a page in the colour of its paper, over and over."""

    class Ready(Message):
        def __init__(self, png: bytes) -> None:
            super().__init__()
            self.png = png

    def __init__(self, found: film.Film, pictures: Pictures) -> None:
        super().__init__()
        self.film, self.pictures = found, pictures
        self.over, self.taken = threading.Event(), threading.Event()
        self.turn, self.at = 0, (0, 0, 0, 0)

    def on_mount(self) -> None:
        threading.Thread(target=self.play, daemon=True).start()

    def play(self) -> None:
        """Prepares the frame that is due by the clock, so a slow computer leaves some out and the film keeps its speed."""
        began, last = time.monotonic(), -1
        while not self.over.is_set():
            due = int((time.monotonic() - began) * self.film.fps)
            if due > last:
                last = due
                try:
                    png = self.film.png(due % self.film.count)
                except (OSError, ValueError, EOFError, RuntimeError, film.lzma.LZMAError):
                    # A damaged file, or the page was closed. The paper stays and still hides everything
                    return
                self.taken.clear()
                self.post_message(self.Ready(png))
                self.taken.wait(1)
            self.over.wait(max(0.001, began + (last + 1) / self.film.fps - time.monotonic()))

    def cell(self) -> tuple[int, int]:
        """Asked every time, as the size of the letters may change."""
        try:
            lines, columns, wide, high = struct.unpack("HHHH", fcntl.ioctl(sys.__stdout__.fileno(), termios.TIOCGWINSZ, b"\0" * 8))
        except (OSError, ValueError, AttributeError):
            lines = columns = wide = high = 0
        found = (wide // columns, high // lines) if lines and columns else (0, 0)
        return found if all(found) else self.pictures.cell or (10, 20)

    def on_cinema_ready(self, event: Ready) -> None:
        event.stop()
        self.taken.set()
        if self.over.is_set() or not all(self.size) or self.behind() > MAX_BEHIND:
            return
        at = film.place(*self.size, self.cell(), self.film.width, self.film.height)
        self.app.write_to_terminal(film.show(event.png, self.turn, at, at != self.at))
        self.turn, self.at = self.turn + 1, at

    def behind(self) -> int:
        """Textual does not say how much waits to be written. Without an answer it would stop the whole app once it is full."""
        queue = getattr(getattr(self.app._driver, "_writer_thread", None), "_queue", None)
        return queue.qsize() if queue else 0

    def on_unmount(self) -> None:
        self.over.set()
        self.taken.set()
        self.film.close()
        self.app.write_to_terminal(film.CLEAR)

    def render_line(self, y: int) -> Strip:
        return Strip.blank(self.size.width, Style(bgcolor=self.film.paper))


class Away(Screen):
    """Any key or click brings the list back, and does nothing else."""

    def __init__(self, pictures: Pictures | None = None) -> None:
        super().__init__()
        self.pictures = pictures

    def compose(self) -> ComposeResult:
        if self.pictures:
            try:
                yield Cinema(film.Film(film.FILM), self.pictures)
                return
            except (OSError, ValueError, KeyError, TypeError):
                # Not there or damaged
                pass
        yield Page()

    def on_key(self, event: events.Key) -> None:
        event.stop()
        event.prevent_default()
        self.come_back()

    def on_click(self, event: events.Click) -> None:
        event.stop()
        self.come_back()

    def come_back(self) -> None:
        if self.is_current:
            self.dismiss()
