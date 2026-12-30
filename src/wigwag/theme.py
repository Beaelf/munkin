"""One small palette for the whole app, in a light and a dark version.

Text and background stay the terminal's own. Colour is kept for meaning: amber needs you, red failed,
and a single accent marks what is running or can be pressed. The only filled area is the selected row.
"""
import os
import re
import select
import sys
import termios
import time
import tty
from dataclasses import dataclass, replace

from rich.console import Console, ConsoleOptions, RenderResult
from rich.default_styles import DEFAULT_STYLES
from rich.markdown import Markdown, TableElement
from rich.style import Style
from rich.syntax import SyntaxTheme
from rich.theme import Theme

REPLY_SECONDS = 0.5


@dataclass(frozen=True)
class Palette:
    wait: str
    urgent: str
    accent: str
    muted: str
    line: str
    # Behind the selected row while the keys go to the list, and while they go to the session.
    # Empty when the background is unknown: the row then only gets a marker
    selected: str
    selected_elsewhere: str
    # Of the terminal itself, empty when it did not say
    background: str = ""


LIGHT = Palette(wait="#8a5a00", urgent="#b3261e", accent="#2b6777", muted="#58646b", line="#cfd8dc",
                selected="#d9e8ec", selected_elsewhere="#e8edef")
DARK = Palette(wait="#d8a657", urgent="#ee8078", accent="#86b9c6", muted="#9aa5ad", line="#434c52",
               selected="#22373f", selected_elsewhere="#2f3539")
# Readable on either background
UNKNOWN = Palette(wait="#a87516", urgent="#d0453b", accent="#3f8799", muted="#7b858c", line="#7b858c", selected="", selected_elsewhere="")

PALETTES = {"light": LIGHT, "dark": DARK}


def is_light(red: float, green: float, blue: float) -> bool:
    return 0.299 * red + 0.587 * green + 0.114 * blue > 0.5


def parse_background(reply: str) -> Palette | None:
    found = re.search(r"\]11;rgba?:([0-9a-fA-F]+)/([0-9a-fA-F]+)/([0-9a-fA-F]+)", reply)
    if not found:
        return None
    parts = [int(part, 16) / (16 ** len(part) - 1) for part in found.groups()]
    return replace(LIGHT if is_light(*parts) else DARK, background="#" + "".join(f"{round(part * 255):02x}" for part in parts))


def detect_palette() -> Palette:
    """Asks the terminal for its background colour. Must run before the app takes over the keyboard."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return UNKNOWN
    keyboard = sys.stdin.fileno()
    saved = termios.tcgetattr(keyboard)
    reply = ""
    try:
        tty.setcbreak(keyboard)
        # Every terminal answers the second question, so one that ignores the first does not cost the full wait
        os.write(sys.stdout.fileno(), b"\x1b]11;?\x1b\\\x1b[c")
        end = time.monotonic() + REPLY_SECONDS
        while not re.search(r"\x1b\[\?[\d;]*c", reply) and (left := end - time.monotonic()) > 0:
            if select.select([keyboard], [], [], left)[0]:
                reply += os.read(keyboard, 1024).decode(errors="ignore")
    finally:
        termios.tcsetattr(keyboard, termios.TCSAFLUSH, saved)
    return parse_background(reply) or UNKNOWN


class PlainCode(SyntaxTheme):
    """Code blocks without colours or a filled background."""

    def get_style_for_token(self, token_type) -> Style:
        return Style()

    def get_background_style(self) -> Style:
        return Style()


class WholeTable(TableElement):
    """Rich cuts a cell that has no spaces to wrap at, as Chinese has not."""

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        for table in super().__rich_console__(console, options):
            for column in table.columns:
                column.overflow = "fold"
            yield table


class Message(Markdown):
    elements = Markdown.elements | {"table_open": WholeTable}


def markdown_theme(palette: Palette) -> Theme:
    """Rich gives Markdown its own colours; drop all of them, then add back only ours."""
    def without_colour(style: Style) -> Style:
        return Style(bold=style.bold, italic=style.italic, underline=style.underline, strike=style.strike)

    styles = {name: without_colour(style) for name, style in DEFAULT_STYLES.items() if name.startswith("markdown.")}
    accent, muted = Style(color=palette.accent), Style(color=palette.muted)
    styles |= {"markdown.code": accent, "markdown.link": accent, "markdown.link_url": accent, "markdown.block_quote": muted,
               "markdown.item.bullet": muted, "markdown.item.number": muted, "markdown.hr": Style(color=palette.line),
               "markdown.table.border": Style(color=palette.line), "markdown.table.header": Style(bold=True)}
    return Theme(styles)
