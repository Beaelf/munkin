"""The list on the left as a widget: which row is marked, what a click does, and the moving icon."""

from rich.cells import cell_len
from rich.segment import Segment
from rich.style import Style
from rich.text import Text
from textual import events
from textual.binding import Binding
from textual.strip import Strip
from textual.widgets import OptionList

from .claude import Status
from .parts import MARKER, ON_CLICK

LIST_WIDTH = 56
# Without padding, scrollbar and a gap before it
ROW_WIDTH = LIST_WIDTH - 4
STATUS_ICON = {Status.WAITING: "●", Status.MAYBE: "○", Status.WORKING: "✽", Status.FAILED: "✗",
               Status.DONE: "✓", Status.STOPPED: "∙"}
# Marks the icon of a session that is working
SPINNER = "spinner"
SPINNER_FRAMES = "·✢✶✻✽✻✶✢"
SPINNER_SECONDS = 0.15


def spread(left: Text, right: Text) -> Text:
    """One line with `right` against the right edge; `left` is cut if there is no room."""
    left.truncate(ROW_WIDTH - cell_len(right.plain) - 1, overflow="ellipsis", pad=True)
    return Text.assemble(left, " ", right)


class SessionList(OptionList):
    # Bound here because OptionList scrolls sideways on the arrow, and the screen moves focus on Tab, before the app sees them
    BINDINGS = [Binding("right", "app.enter_session"), Binding("space", "app.fold"), Binding("tab", "app.next_waiting"),
                Binding("ctrl+x", "app.stop_or_delete"), Binding("shift+up", "app.place(-1)"), Binding("shift+down", "app.place(1)")]

    frame = 0

    def spin(self) -> None:
        self.frame += 1
        first = self.scroll_offset.y
        for y in range(first, min(first + self.size.height, self.option_count)):
            prompt = self.get_option_at_index(y).prompt
            if isinstance(prompt, Text) and any(isinstance(s.style, Style) and s.style.meta.get(SPINNER) for s in prompt.spans):
                self.refresh_line(y)

    def on_click(self, event: events.Click) -> None:
        """One click looks at a session, two open it. OptionList would open, and so start, it on the first."""
        event.prevent_default()
        index = event.style.meta.get("option")
        if index is None or self.get_option_at_index(index).disabled:
            return
        self.highlighted = index
        if event.style.meta.get(ON_CLICK):
            # The app does what the text says, but only once
            if event.chain > 1:
                event.stop()
        elif event.chain == 2 or self.app.current_header():
            self.action_select()

    def render_line(self, y: int) -> Strip:
        """Marks the selected row. With terminal colours, Textual drops the highlight set in CSS."""
        strip = super().render_line(y)
        if any(part.style and part.style.meta.get(SPINNER) for part in strip):
            icon = SPINNER_FRAMES[self.frame % len(SPINNER_FRAMES)]
            strip = Strip([Segment(icon, p.style) if p.style and p.style.meta.get(SPINNER) else p for p in strip], strip.cell_length)
        # Every option is exactly one line high
        if self.highlighted is None or y + self.scroll_offset.y != self.highlighted:
            return strip
        palette = self.app.palette
        background = palette.selected if self.has_focus else palette.selected_elsewhere
        style = Style(bgcolor=background or None, bold=self.has_focus or None)
        marker = Segment(MARKER, Style(color=palette.accent) + style)
        parts = [Segment(part.text, (part.style or Style()) + style) for part in strip.crop(1)]
        return Strip([marker, *parts], strip.cell_length)

    def on_focus(self) -> None:
        self.refresh()

    def on_blur(self) -> None:
        self.refresh()
