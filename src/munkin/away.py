"""What the window shows while you are away from your desk: nothing about your work."""
import random
import time

from rich.segment import Segment
from rich.style import Style
from textual import events
from textual.app import ComposeResult
from textual.screen import Screen
from textual.strip import Strip
from textual.widget import Widget

from . import cat_and_mouse
from .theme import LIGHT

FRAME_SECONDS = 0.1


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


class Away(Screen):
    """Any key or click brings the list back, and does nothing else."""

    def compose(self) -> ComposeResult:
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
