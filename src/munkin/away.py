"""What the window shows while you are away from your desk: nothing about your work."""
import fcntl
import os
import random
import struct
import sys
import termios
import threading
import time
from itertools import groupby
from operator import itemgetter
from pathlib import Path

from rich.segment import Segment
from rich.style import Style
from textual import events
from textual.app import ComposeResult
from textual.geometry import Region
from textual.message import Message
from textual.screen import Screen
from textual.strip import Strip
from textual.widget import Widget

from . import asking, cat_and_mouse, film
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


class Blocks(Widget):
    """The film in blocks, for every terminal. In a window too small for it, the page with the cat and the mouse."""

    def __init__(self) -> None:
        super().__init__()
        self.path: Path | None = None
        self.film: film.Film | None = None
        self.rows: list[bytes] = []
        self.high = 3 if asking.draws_small_blocks(dict(os.environ)) else 2
        # How each combination of blocks is drawn
        self.known: dict[bytes, tuple[str, Style]] = {}

    def on_mount(self) -> None:
        self.began, self.last = time.monotonic(), -1
        self.set_interval(1 / 24, self.next_frame)

    def on_resize(self) -> None:
        self.open(film.blocks(*self.size, self.high))
        self.next_frame()

    def open(self, path: Path | None) -> None:
        if path == self.path and self.film:
            return
        self.close()
        self.path, self.last = path, -1
        try:
            self.film = film.Film(path) if path else None
        except (OSError, ValueError, KeyError, TypeError):
            self.film = None
        if not self.film:
            if not self.query(Page):
                self.mount(Page())
            return
        self.query(Page).remove()

    def close(self) -> None:
        if self.film:
            self.film.close()
        self.film, self.rows = None, []

    def next_frame(self) -> None:
        if not self.film or (due := int((time.monotonic() - self.began) * self.film.fps) % self.film.count) == self.last:
            return
        self.last, before = due, self.rows
        try:
            self.rows = self.film.rows(due)
        except (OSError, ValueError, EOFError, RuntimeError, film.lzma.LZMAError):
            # A damaged file. The last picture stays and still hides everything
            return
        if len(before) != len(self.rows):
            self.refresh()
            return
        high = self.high
        top = (self.size.height - len(self.rows) // high) // 2
        changed = [y for y in range(0, len(self.rows), high) if self.rows[y:y + high] != before[y:y + high]]
        if changed:
            self.refresh(*(Region(0, top + y // high, self.size.width, 1) for y in changed))

    def cell(self, blocks: bytes) -> tuple[str, Style]:
        if blocks not in self.known:
            char, *colours = film.sign(blocks)
            front, behind = ("#" + self.film.colours[number * 3:number * 3 + 3].hex() for number in colours)
            self.known[blocks] = char, Style(color=front, bgcolor=behind)
        return self.known[blocks]

    def render_line(self, y: int) -> Strip:
        if not self.film:
            return Strip.blank(self.size.width)
        paper = Style(bgcolor=self.film.paper)
        at = (y - (self.size.height - len(self.rows) // self.high) // 2) * self.high
        if not 0 <= at < len(self.rows):
            return Strip.blank(self.size.width, paper)
        rows, wide = self.rows[at:at + self.high], self.film.width // 2
        drawn = [self.cell(b"".join(row[x:x + 2] for row in rows)) for x in range(0, wide * 2, 2)]
        cells = [Segment("".join(char for char, _ in run), style) for style, run in groupby(drawn, key=itemgetter(1))]
        left = (self.size.width - wide) // 2
        right = self.size.width - left - wide
        return Strip([Segment(" " * left, paper), *cells, Segment(" " * right, paper)], self.size.width)

    def on_unmount(self) -> None:
        self.close()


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
        self.app.write_to_terminal(film.clear())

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
        yield Blocks()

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
