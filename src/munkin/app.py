"""The main screen: sessions on the left, the selected one live on the right."""
import argparse
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from functools import partial
from importlib.metadata import version
from itertools import zip_longest
from pathlib import Path
from threading import Lock

from rich.cells import cell_len
from rich.segment import Segment
from rich.style import Style
from rich.table import Table
from rich.text import Text
from textual import events, on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.strip import Strip
from textual.timer import Timer
from textual.widgets import ContentSwitcher, Input, OptionList, Static
from textual.widgets.option_list import Option

from . import claude, effects, history, notify, progress, pulls, tickets, zodiac
from .claude import ClaudeError, Session, Status, find_project
from .complete import Catalog
from .config import Config, ConfigError, State, load_config
from .copying import Selectable, copy_with_command
from .errors import write_error
from .folders import cut_path, short_path
from .groups import ARCHIVED, PINNED, Group, Grouping, Label, Labels, Order, Section, make_sections, matches, move, sort_key
from .i18n import RESTATE_PROMPT, Texts
from .keys import fix_key_names
from .lookup import Lookup
from .new_session import Draft, NewSession
from .parts import MARKER, ON_CLICK, styled
from .progress import FINISHED, Progress
from .pulls import MARKS, OVER, Pull, PullState
from .terminal import Terminal
from .theme import PALETTES, Message, Palette, PlainCode, detect_palette, markdown_theme
from .tickets import Ticket, TicketError
from .windows import Choice, ClearPicker, Dialog, EffectPicker, Picker

REFRESH_SECONDS = 3
# Time to change your mind after pressing a number
UNDO_SECONDS = 4
# A second Ctrl+X within this time deletes, as in Claude's own view
DELETE_SECONDS = 2
# Names listed before a whole group is deleted
MAX_NAMES = 10
# Folders offered for a new session
MAX_FOLDERS = 8
# Moving quickly through the list should not attach to every session on the way
ATTACH_DELAY = 0.25
# Views kept open, so going back to a session is instant and a draft in its input survives
MAX_TERMINALS = 4
LIST_WIDTH = 56
# How long an answer about a pull request or a ticket is good for
PULL_SECONDS = 180
TICKET_SECONDS = 600
# A new name takes a moment to arrive in the list
RENAME_SECONDS = 20
# The oldest Claude Code this was used with
TESTED_VERSION = (2, 1, 358)
# In a lower window the list needs the rows more than the animal does
ANIMAL_MIN_HEIGHT = 32
# The effects are wider than the animal alone; the counts stand beside them
EFFECT_MIN_WIDTH = 100
# From here on the messenger comes instead of the animal
LONG_WAIT_SECONDS = 3600
# What a session looks like after its question was answered
ANSWERED = (Status.WORKING, Status.DONE, Status.FAILED)
# Without padding, scrollbar and a gap before it
ROW_WIDTH = LIST_WIDTH - 4

STATUS_ICON = {Status.WAITING: "●", Status.MAYBE: "○", Status.WORKING: "✽", Status.FAILED: "✗",
               Status.DONE: "✓", Status.STOPPED: "∙"}

# In the same groups and order as docs/keys.md
HELP_KEYS = {
    "help.move": [("↑ ↓", "key.move"), ("→ / Enter", "key.open"), ("←", "key.back"), ("Ctrl+Z", "key.back_any"), ("f", "key.full"),
                  ("Ctrl+\\", "key.full_typing")],
    "help.waiting": [("Tab", "key.next"), ("1-9", "key.answer"), ("u", "key.undo"), ("m", "key.restate"), ("d", "key.dismiss")],
    "help.arrange": [("/", "key.filter"), ("g / Ctrl+S", "key.group_by"), ("t", "key.sort_by"), ("Space", "key.fold"),
                     ("z", "key.fold_all"), ("v", "key.move_to_group"), ("a", "key.archive"), ("Ctrl+T", "key.pin"),
                     ("Shift+↑ ↓", "key.place")],
    "help.manage": [("n", "key.new"), ("Ctrl+R", "key.rename"), ("w", "key.pull"), ("h", "key.history"), ("c", "key.clear"),
                    ("Ctrl+X", "key.stop_delete"), ("s", "key.stop"), ("x", "key.remove")],
    "help.other": [("o", "key.official"), ("e", "key.effect"), ("p", "key.animal"), ("?", "key.help"), ("q", "key.quit")],
}
# What stands left and right in the help window
HELP_COLUMNS = (("help.move", "help.waiting", "help.other"), ("help.arrange", "help.manage"))

# As shown at the bottom, and as Textual calls them
KEY_NAMES = {"→": "right", "←": "left", "Ctrl+Z": "ctrl+z", "Ctrl+X": "ctrl+x", "Ctrl+R": "ctrl+r", "Ctrl+T": "ctrl+t", "Esc": "escape",
             "Ctrl+\\": "ctrl+backslash", "Tab": "tab", "Space": "space", "/": "slash", "?": "question_mark"}

# Marks the icon of a session that is working
SPINNER = "spinner"
SPINNER_FRAMES = "·✢✶✻✽✻✶✢"
SPINNER_SECONDS = 0.15


FILTER = "filter"
PREVIEW = "preview"


def spread(left: Text, right: Text) -> Text:
    """One line with `right` against the right edge; `left` is cut if there is no room."""
    left.truncate(ROW_WIDTH - cell_len(right.plain) - 1, overflow="ellipsis", pad=True)
    return Text.assemble(left, " ", right)


class SelectableText(Selectable, Static):
    pass


@dataclass
class Pending:
    """A number that was pressed but not sent yet."""
    session: Session
    number: int
    timer: Timer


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


class Munkin(App):
    CSS = f"""
    Screen, #list, #line {{ background: ansi_default; color: ansi_default; }}
    #head {{ height: 2; }}
    #top {{ width: 1fr; height: 2; padding: 0 1; }}
    #animal {{ display: none; width: {zodiac.WIDTH + 1}; height: {zodiac.HEIGHT}; padding: 0 0 0 1; }}
    #head.animal {{ height: {zodiac.HEIGHT + 1}; }}
    #head.animal #animal {{ display: block; }}
    #head.animal #top {{ height: {zodiac.HEIGHT}; padding: 2 1 0 2; }}
    #list {{ width: {LIST_WIDTH}; height: 1fr; padding: 0 1; border: none; }}
    #list, #preview {{ scrollbar-size-vertical: 0; }}
    #list > .option-list--option-highlighted, #list > .option-list--option-hover {{
        color: ansi_default; background: ansi_default; text-style: none; }}
    #list > .option-list--option {{ background: ansi_default; color: ansi_default; }}
    #right {{ width: 1fr; padding: 0 0 0 1; border-left: solid $desk-line; }}
    #right.full, #right.full:focus-within {{ border-left: none; padding: 0 1; }}
    #right:focus-within {{ border-left: solid $desk-accent; }}
    #right:focus-within #title {{ color: $desk-accent; }}
    #title {{ height: 2; }}
    #views {{ height: 1fr; }}
    Terminal {{ width: 1fr; height: 1fr; }}
    #line {{ display: none; border: round $desk-line; }}
    #picker-line {{ border: round $desk-line; margin: 1 0 0 0; background: ansi_default; color: ansi_default; }}
    #picker-list {{ height: auto; max-height: 12; border: none; margin: 1 0; background: ansi_default; color: ansi_default; }}
    #picker-list > .option-list--option-highlighted {{ background: ansi_default; color: ansi_default; text-style: none; }}
    #new-prompt {{ height: auto; min-height: 3; max-height: 12; margin: 0 0 1 0; padding: 0; border: none;
        background: ansi_default; color: ansi_default; scrollbar-size-vertical: 0; }}
    #new-prompt:focus {{ border: none; }}
    Input > .input--selection, #new-prompt .text-area--selection {{ background: $desk-selected; color: ansi_default; }}
    Input > .input--cursor, #new-prompt .text-area--cursor {{ background: ansi_default; color: ansi_default; text-style: reverse; }}
    .new-row {{ height: auto; }}
    .new-label {{ width: 14; }}
    #new-folder {{ width: 1fr; background: ansi_default; color: ansi_default; }}
    #new-menu, #new-folders {{ height: auto; max-height: 8; border: none; padding: 0; background: ansi_default; color: ansi_default; }}
    #new-folders {{ margin: 0 0 0 12; }}
    #new-menu {{ margin: 0 0 1 0; }}
    #new-menu > .option-list--option-highlighted, #new-folders > .option-list--option-highlighted {{ background: ansi_default; color: ansi_default; text-style: none; }}
    #new-menu, #new-folders, #picker-list {{ scrollbar-size-vertical: 0; }}
    #new-more {{ margin: 0 0 0 14; }}
    #new-model, #new-permission, #new-agent {{ width: 1fr; }}
    #new-keys {{ margin: 1 0 0 0; }}
    #line.open {{ display: block; }}
    #keys {{ height: 2; padding: 0 1; border-top: solid $desk-line; }}
    /* See-through, so the list stays in view above */
    #clear-scroll {{ height: auto; max-height: 14; margin: 1 0; scrollbar-size-vertical: 0; }}
    #effects {{ height: 8; margin-top: 1; }}
    #effect-list {{ width: 27; }}
    #effect-preview {{ height: 6; }}
    #effect-animals {{ height: 1; margin-bottom: 1; }}
    Dialog, Picker, NewSession, EffectPicker, ClearPicker {{ align: center bottom; background: transparent; }}
    #dialog {{ width: 100%; height: auto; max-height: 100%; border: round $desk-line; padding: 1 2; background: ansi_default; }}
    NewSession #dialog {{ padding: 0 2; border-title-color: ansi_default; border-title-style: bold; }}
    #dialog-body {{ padding: 1 0; }}
    Toast {{ width: auto; max-width: 60; padding: 0 1; background: ansi_default; color: ansi_default; border: round $desk-accent; }}
    Toast.-warning {{ border: round $desk-wait; }}
    Toast.-error {{ border: round $desk-urgent; }}
    """  # noqa: E501
    ENABLE_COMMAND_PALETTE = False
    BINDINGS = [
        *[Binding(str(n), f"answer({n})", show=False) for n in range(1, 10)],
        Binding("u", "undo"), Binding("m", "restate"), Binding("d", "dismiss"),
        Binding("n", "new"), Binding("slash", "filter"), Binding("s", "stop"), Binding("x", "remove"),
        Binding("z", "fold_all"), Binding("g,ctrl+s", "group_by"), Binding("t", "sort_by"), Binding("a", "archive"), Binding("f", "full"),
        Binding("v", "move_to_group"), Binding("w", "open_pull"), Binding("h", "history"), Binding("c", "clear"),
        Binding("ctrl+r", "rename"), Binding("ctrl+t", "pin"),
        Binding("o", "official"), Binding("e", "choose_effect"), Binding("p", "choose_animal"),
        Binding("question_mark", "help"), Binding("escape", "cancel"), Binding("q", "quit"),
    ]

    def __init__(self, config: Config, palette: Palette) -> None:
        # The style sheet is built in the constructor and already needs the colours
        self.palette = palette
        super().__init__(ansi_color=True)
        self.console.push_theme(markdown_theme(palette))
        self.status_style = {
            Status.WAITING: palette.wait, Status.MAYBE: palette.wait, Status.WORKING: palette.accent, Status.FAILED: palette.urgent,
            Status.DONE: palette.muted, Status.STOPPED: palette.muted,
        }
        self.config = config
        self.text = Texts(config.language)
        self.state = State()
        self.labels = Labels(config.ticket_pattern, self.state.groups)
        self.transcripts = claude.Transcripts()
        self.sessions: list[Session] = []
        self.loaded = False
        self.list_error = ""
        self.grouping = Grouping(self.state.grouping) if self.state.grouping in list(Grouping) else Grouping.PROJECT
        self.order = Order(self.state.order) if self.state.order in list(Order) else Order.NAME
        self.pulls: Lookup[Pull] = Lookup(pulls.fetch, PULL_SECONDS, lambda p: p.state in OVER)
        self.tickets: Lookup[Ticket] = Lookup(self.fetch_ticket, TICKET_SECONDS)
        self.ticket_error = ""
        # Session id -> its old name, its new one, and when it was renamed
        self.renamed: dict[str, tuple[str, str, datetime]] = {}
        # Just put back into the list, so that it waits is no news
        self.restored: set[str] = set()
        # To select as soon as it is in the list
        self.wanted = ""
        self.last_archived: list[str] = []
        # The session a second Ctrl+X deletes
        self.armed: Session | None = None
        self.armed_timer: Timer | None = None
        # Stopping has to finish before deleting starts
        self.command_lock = Lock()
        self.player = effects.Player()
        self.player.choice = self.state.effect if self.state.effect in effects.CHOICES else ""
        self.player.gone = [*self.state.gone]
        self.stage_shown = Text()
        # Where the details are after a crash
        self.error_file: Path | None = None
        self.query_text = ""
        self.input_mode = ""
        # Folder -> its skills and agents, kept so that they are there at once the next time
        self.catalogs: dict[str, Catalog] = {}
        # What was typed for a new session that did not start
        self.unsent = ""
        self.pending: Pending | None = None
        self.attach_timer: Timer | None = None
        # Oldest first
        self.terminals: dict[str, Terminal] = {}

    def get_css_variables(self) -> dict[str, str]:
        ours = {"desk-line": self.palette.line, "desk-accent": self.palette.accent, "desk-wait": self.palette.wait,
                "desk-urgent": self.palette.urgent, "desk-selected": self.palette.selected}
        return super().get_css_variables() | ours

    def compose(self) -> ComposeResult:
        with Horizontal(id="head"):
            yield Static(id="animal")
            yield SelectableText(id="top")
        with Horizontal():
            yield SessionList(id="list")
            with Vertical(id="right"):
                yield SelectableText(id="title")
                with ContentSwitcher(id="views", initial=PREVIEW):
                    with VerticalScroll(id=PREVIEW, can_focus=False):
                        yield SelectableText(id="preview-body")
        yield Input(id="line", select_on_focus=False)
        yield Static(id="keys")

    def on_mount(self) -> None:
        self.theme = "ansi-dark"
        self.list_box.focus()
        self.refresh_sessions()
        self.set_interval(REFRESH_SECONDS, self.refresh_sessions)
        self.check_version()
        self.set_interval(SPINNER_SECONDS, self.list_box.spin)
        self.set_interval(effects.FRAME_SECONDS, self.play)

    def on_resize(self, event: events.Resize) -> None:
        self.place_stage()

    # ---- the stage at the top left ----

    @property
    def has_stage(self) -> bool:
        """There is room for the effects, not only for the animal."""
        return self.config.animal and self.size.height >= ANIMAL_MIN_HEIGHT and self.size.width >= EFFECT_MIN_WIDTH

    def place_stage(self) -> None:
        head = self.screen_stack[0].query_one("#head")
        head.set_class(self.config.animal and self.size.height >= ANIMAL_MIN_HEIGHT, "animal")
        self.draw_stage()

    @property
    def animal(self) -> str:
        return self.state.animal if self.state.animal in zodiac.NAMES else zodiac.animal_of(date.today())

    @property
    def nudge_words(self) -> tuple[str, str]:
        waiting = sum(s.needs_me and not self.is_archived(s) for s in self.sessions)
        return self.text("nudge.count", n=waiting), self.text("nudge.call")

    def draw_stage(self) -> None:
        if self.has_stage:
            words = self.nudge_words
            picture, width = self.player.draw(self.animal, words, self.palette), self.player.width(self.animal, words)
        else:
            width = zodiac.WIDTH
            picture = zodiac.draw(self.animal, self.player.mood, self.player.clock, self.palette.background, self.palette.wait)
        # Many steps look like the one before
        if picture != self.stage_shown:
            self.stage_shown = picture
            self.part("#animal").update(picture)
            self.part("#animal").styles.width = width + 1

    def play(self) -> None:
        head = self.screen_stack[0].query("#head")
        if head and head.first().display and head.first().has_class("animal"):
            self.player.tick()
            self.draw_stage()

    def follow_sessions(self, before: list[Session]) -> None:
        """Tells the stage what came, went, and waits. `before` is empty the first time, when nothing is new."""
        known, old = {s.id for s in self.sessions}, {s.id for s in before}
        for session in before:
            if session.id not in known:
                self.player.deleted(session.name)
        for session in self.sessions if before else ():
            if session.id not in old:
                self.player.created(session.name)
        if self.player.gone != self.state.gone:
            self.state.gone = [*self.player.gone]
            self.state.save()

    def action_choose_effect(self) -> None:
        if not self.config.animal:
            self.notify(self.text("animal.off"))
        elif not self.has_stage:
            self.notify(self.text("effect.no_room", n=ANIMAL_MIN_HEIGHT, columns=EFFECT_MIN_WIDTH))
        else:
            self.push_screen(EffectPicker(self.player.choice, self.animal), self.effect_chosen)

    def effect_chosen(self, chosen: tuple[str, str] | None) -> None:
        if chosen:
            effect, animal = chosen
            if effect != self.player.choice:
                self.player.choose(effect)
            if animal != self.animal:
                self.state.animal = animal
            self.state.effect = effect
            self.state.save()
            self.place_stage()

    def action_choose_animal(self) -> None:
        if self.has_stage:
            # Straight to where there is one
            choice = self.player.choice if self.player.showing in effects.WITH_ANIMAL else "off"
            self.push_screen(EffectPicker(choice, self.animal), self.effect_chosen)
        elif self.screen_stack[0].query_one("#head").has_class("animal"):
            self.state.animal = zodiac.NAMES[(zodiac.NAMES.index(self.animal) + 1) % len(zodiac.NAMES)]
            self.state.save()
            self.draw_stage()
        elif self.config.animal:
            self.notify(self.text("animal.no_room", n=ANIMAL_MIN_HEIGHT))
        else:
            self.notify(self.text("animal.off"))

    @on(events.Click, "#animal")
    def stage_clicked(self) -> None:
        if self.has_stage:
            self.action_choose_effect()
        else:
            self.action_choose_animal()

    # ---- data ----

    @property
    def list_box(self) -> SessionList:
        return self.screen_stack[0].query_one("#list", SessionList)

    def part(self, selector: str) -> Static:
        # A dialog may be on top while the list keeps refreshing below it
        return self.screen_stack[0].query_one(selector, Static)

    @work(thread=True, exclusive=True, group="list")
    def refresh_sessions(self) -> None:
        try:
            sessions, error = claude.list_sessions(self.transcripts, dict(self.state.dismissed)), ""
        except (ClaudeError, ValueError) as failure:
            sessions, error = None, str(failure)
        self.call_from_thread(self.show_sessions, sessions, error)

    @property
    def is_drawn(self) -> bool:
        """False while the app is closing. Answers and timers may still come in then."""
        return bool(self.screen_stack) and all(self.screen_stack[0].query(name) for name in ("#list", "#top", "#title", "#keys"))

    def show_sessions(self, sessions: list[Session] | None, error: str) -> None:
        if not self.is_drawn:
            return
        self.list_error = error
        if sessions is not None:
            for session in sessions:
                # Marked while the list was being read
                if session.status == Status.MAYBE and self.state.dismissed.get(session.id) == session.message.id:
                    session.status = Status.DONE
            self.keep_new_names(sessions)
            before, self.sessions = self.sessions, sessions
            self.follow_sessions(before)
            if self.loaded:
                self.tell_news(before)
            self.look_up([url for s in sessions for url in s.pulls], [t for s in sessions if (t := self.ticket_name(s))])
            known = {s.id for s in sessions}
            for gone in [i for i in self.terminals if i not in known]:
                self.drop_terminal(gone)
        first, self.loaded = not self.loaded, True
        self.reload()
        if found := next((s for s in self.sessions if s.id == self.wanted), None):
            self.wanted = ""
            self.show_session(found)
            self.reload()
            self.select(found.id)
        if first and not self.go_next_waiting():
            # A session, not the header above it
            if shown := next((s for section in self.sections() if not self.is_folded(section) for s in section.sessions), None):
                self.select(shown.id)

    def look(self, session: Session) -> str:
        return f"{session.message.id}|{session.waiting_for}"

    def is_archived(self, session: Session) -> bool:
        """Stays out of sight while it works, and comes back once it has something new to say."""
        look = self.state.archived.get(session.id)
        return look is not None and (session.status == Status.WORKING or look == self.look(session))

    def sections(self) -> list[Section]:
        names = {status: self.text(f"status.{status}") for status in Status}
        found = [s for s in self.sessions if matches(s, self.query_text, names, self.labels.of(s).name)]
        places = {session_id: place for place, session_id in enumerate(self.state.places)}
        found.sort(key=lambda s: sort_key(s, self.order, places))
        shown = [s for s in found if not self.is_archived(s)]
        pinned = [s for s in shown if s.id in self.state.pinned]
        rest = [s for s in shown if s.id not in self.state.pinned]
        sections = make_sections(rest, self.grouping, self.labels, self.order, places, lambda s: self.progress_of(s).is_urgent)
        if pinned:
            sections.insert(0, Section(PINNED, "", [Group(s.project, "", [s]) for s in pinned]))
        if archived := [s for s in found if self.is_archived(s)]:
            sections.append(Section(ARCHIVED, "", [Group(s.project, "", [s]) for s in archived]))
        return sections

    def is_folded(self, header: Section | Group) -> bool:
        # A filter always shows what it found
        if self.query_text:
            return False
        # The archive is the only one that starts folded
        return (header.id in self.state.folded) != (header.id == f"{ARCHIVED}:")

    def set_folded(self, header: Section | Group, folded: bool) -> None:
        if self.is_folded(header) != folded:
            self.state.folded ^= {header.id}

    def header_title(self, header: Section | Group) -> str:
        if isinstance(header, Group):
            return header.name
        if header.kind == Grouping.PROJECT:
            return short_path(header.key)
        if header.kind == Grouping.STATUS:
            return self.text(f"section.{header.key}")
        if header.kind == ARCHIVED:
            return self.text("section.archived")
        if header.kind == PINNED:
            return self.text("section.pinned")
        return f"{header.name} · {Path(header.project).name}" if header.project else header.name or self.text("section.no_group")

    def selected_id(self) -> str:
        box = self.list_box
        return box.get_option_at_index(box.highlighted).id or "" if box.highlighted is not None else ""

    def current_session(self) -> Session | None:
        selected = self.selected_id()
        return next((s for s in self.sessions if s.id == selected), None)

    def current_header(self) -> Section | Group | None:
        selected = self.selected_id()
        for section in self.sections():
            for header in (section, *section.groups):
                if header.id == selected:
                    return header
        return None

    # ---- list ----

    def age(self, since: datetime | None) -> str:
        if not since:
            return ""
        minutes = int((datetime.now().astimezone() - since).total_seconds() // 60)
        if minutes < 1:
            return self.text("age.now")
        if minutes < 60:
            return self.text("age.minutes", n=minutes)
        return self.text("age.hours", n=minutes // 60) if minutes < 24 * 60 else self.text("age.days", n=minutes // 1440)

    def session_line(self, session: Session, indent: int, group: str = "") -> Text:
        # The header already shows what groups it, if that is in the name
        found = self.labels.found_in_name(session)
        is_shown = group and found.key == group.upper()
        name = re.sub(re.escape(found.name), "", session.name, count=1, flags=re.I).strip(" -:：·") if is_shown else ""
        name = name or session.name
        style = self.status_style[session.status]
        left = Text(" " * indent)
        left.append(STATUS_ICON[session.status], style=Style(color=style, meta={SPINNER: session.status == Status.WORKING})).append(" ")
        left.append(name, style="" if session.needs_me or session.status == Status.WORKING else self.palette.muted)
        # Inside a group its header says how the work stands
        how = self.progress_of([session])
        right = self.facts(how, 1) if not is_shown else self.pull_fact(how)
        if right:
            right.append("  ")
        if how.still and not is_shown:
            style = self.palette.urgent
        return spread(left, right.append(f"{self.text(f'status.{session.status}')} {self.age(session.since)}".strip(), style=style))

    # ---- how the work stands ----

    def ticket_name(self, session: Session) -> str:
        name = self.labels.of(session).name
        return name if self.config.ticket_command and not name.startswith("-") and self.config.ticket_pattern.fullmatch(name) else ""

    def ticket_of(self, session: Session) -> Ticket | None:
        return self.tickets.get(self.ticket_name(session))

    def progress_of(self, sessions: list[Session]) -> Progress:
        shown = [s for s in sessions if not self.is_archived(s)]
        return progress.measure(shown, self.ticket_of(shown[0]) if shown else None, self.pulls.get, datetime.now().astimezone())

    def pull_fact(self, how: Progress) -> Text:
        fact, state = Text(), how.pull_state
        if state is None:
            return fact
        if len(how.links) == 1:
            words = pulls.number(how.links[0]) + (MARKS[state] if state in MARKS else f" {self.text(f'pull.{state}')}")
        else:
            words = self.text("pull.all_merged") if state == PullState.MERGED else self.text("pull.count", n=len(how.links))
        colour = {PullState.FAILED: self.palette.urgent, PullState.READY: self.palette.accent}.get(state, self.palette.muted)
        return fact.append(words, style=Style(color=colour, meta={ON_CLICK: "app.open_pull"}))

    def facts(self, how: Progress, room: int = 100) -> Text:
        """How a piece of work stands. What does not fit goes, the least important first. `room` 1 is for a row of its own."""
        found = []
        if how.due_in is not None:
            days = how.due_in
            key = "due.over" if days < 0 else f"due.{days}" if days < 2 else "due.days"
            found.append(styled(self.text(key, n=abs(days)), self.palette.urgent))
        if how.still and room > 1:
            found.append(styled(self.text("still", n=how.still), self.palette.urgent))
        if pull := self.pull_fact(how):
            found.append(pull)
        if room > 1 and how.ticket and how.ticket.status:
            style = self.palette.muted if how.ticket.closed else self.palette.accent
            # What matters first when there is no room, but read first
            if sum(cell_len(f.plain) + 2 for f in found) + cell_len(how.ticket.status) <= room:
                found.insert(0, styled(how.ticket.status, style))
        while room > 1 and found and sum(cell_len(f.plain) + 2 for f in found) - 2 > room:
            found.pop()
        return Text("  ").join(found)

    @work(thread=True)
    def look_up(self, links: list[str], names: list[str]) -> None:
        # The list is there long before the first answer
        changed = [self.pulls.refresh(links), self.tickets.refresh(names)]
        if any(changed):
            self.call_from_thread(self.looked_up)

    def looked_up(self) -> None:
        if self.is_drawn:
            self.reload()

    def fetch_ticket(self, name: str) -> Ticket | None:
        try:
            return tickets.fetch(self.config.ticket_command, name)
        except TicketError as error:
            if not self.ticket_error:
                # Once is enough to know that the command does not work
                self.ticket_error = str(error)
                self.call_from_thread(self.notify, self.text("ticket.failed", name=name, reason=str(error)), severity="warning",
                                      timeout=15, markup=False)
            return None

    # ---- news ----

    def tell_news(self, before: list[Session]) -> None:
        """Tells the system about sessions that now need me, are done or failed, unless I am looking at them."""
        old = {s.id: s.status for s in before}
        told = (Status.WAITING, Status.MAYBE, Status.DONE, Status.FAILED)
        news = [s for s in self.sessions if s.status in told and old.get(s.id) != s.status and s.id not in self.restored]
        self.restored &= {s.id for s in self.sessions if s.id not in old}
        looked_at = self.current_session() if self.app_focus else None
        # Marked by hand as no question
        news = [s for s in news if not (looked_at and s.id == looked_at.id) and (old.get(s.id), s.status) != (Status.MAYBE, Status.DONE)]
        if not news or not self.config.notifications:
            return
        if len(news) == 1:
            title = f"{news[0].name} · {self.text(f'status.{news[0].status}')}"
            body = news[0].detail or next(iter(news[0].message.text.strip().splitlines()[-1:]), "")
        else:
            title = self.text("news.title", n=len(news))
            count = {status: sum(s.status == status for s in news) for status in told}
            body = " · ".join(self.text(f"news.{status}", n=n) for status, n in count.items() if n)
        self.tell_system(title, body)

    def tell_system(self, title: str, body: str) -> None:
        if (sequence := notify.terminal_sequence(title, body)) and self._driver:
            self._driver.write(sequence)
            self._driver.flush()
        else:
            self.run_worker(partial(notify.show_with_system, title, body), thread=True)

    @work(thread=True)
    def check_version(self) -> None:
        try:
            found = claude.read_version()
        except (ClaudeError, OSError):
            return
        if found and tuple(int(part) for part in found.split(".")) < TESTED_VERSION:
            tested = ".".join(map(str, TESTED_VERSION))
            self.call_from_thread(self.notify, self.text("version.old", found=found, tested=tested), severity="warning", timeout=10)

    def header_line(self, header: Section | Group) -> Text:
        waiting = sum(s.needs_me for s in header.sessions)
        working = sum(s.status is Status.WORKING for s in header.sessions)
        is_section, folded = isinstance(header, Section), self.is_folded(header)
        # A status names itself, and the rows of an open section show who is waiting
        shows_state = header.kind in (Grouping.PROJECT, Grouping.GROUP, PINNED) and folded if is_section else True
        if waiting and shows_state:
            right = Text(self.text("group.waiting", n=waiting), style=self.palette.wait)
        elif working and shows_state:
            # Why a group is above finished sessions, also when it is folded
            right = Text(self.text("top.working", n=working), style=self.palette.accent)
        elif is_section and header.kind in (Grouping.PROJECT, PINNED) and not folded:
            right = Text()
        else:
            right = Text(self.text("group.count", n=len(header.sessions)), style=self.palette.muted)
        arrow = "▸ " if folded else "▾ "
        title = self.header_title(header)
        if is_section:
            title = cut_path(title, ROW_WIDTH - 4 - cell_len(right.plain))
            left = styled(f" {arrow}", self.palette.muted).append(title, style="bold")
            if header.kind in (Grouping.PROJECT, ARCHIVED):
                left.stylize(self.palette.muted)
        else:
            left = styled(f"   {arrow}", self.palette.muted).append(title, style="bold")
        if header.name:
            room = ROW_WIDTH - cell_len(left.plain) - cell_len(right.plain) - 4
            if room > 1 and (facts := self.facts(self.progress_of(header.sessions), room)):
                left.append("  ").append(facts)
        return spread(left, right)

    def options(self) -> list[Option]:
        options: list[Option] = []
        for section in self.sections():
            if options:
                options.append(Option("", disabled=True))
            options.append(Option(self.header_line(section), id=section.id))
            if self.is_folded(section):
                continue
            for group in section.groups:
                if group.name:
                    options.append(Option(self.header_line(group), id=group.id))
                    if self.is_folded(group):
                        continue
                name = group.name or section.name
                options += [Option(self.session_line(s, 5 if group.name else 3, name), id=s.id) for s in group.sessions]
        return options

    def reload(self) -> None:
        box = self.list_box
        old_id, old_index = self.selected_id(), box.highlighted or 0
        if self.armed:
            # Stopping can move it into a folded section
            for section in self.sections():
                if self.armed.id in [s.id for s in section.sessions]:
                    self.set_folded(section, False)
        options = self.options()
        scroll = box.scroll_y
        with self.prevent(OptionList.OptionHighlighted):
            box.clear_options()
            box.add_options(options)
            ids = [option.id for option in options]
            selectable = [i for i, option in enumerate(options) if not option.disabled]
            if self.query_text and old_id not in ids:
                # Enter then opens a match, not a header
                known = {s.id for s in self.sessions}
                selectable = [i for i in selectable if ids[i] in known] or selectable
            if selectable:
                wanted = ids.index(old_id) if old_id in ids else old_index
                box.highlighted = min(selectable, key=lambda i: abs(i - wanted))
        box.scroll_to(y=scroll, animate=False)
        if self.selected_id() != old_id:
            self.selection_changed()
        else:
            self.draw()

    def select(self, option_id: str) -> None:
        box = self.list_box
        for index in range(box.option_count):
            if box.get_option_at_index(index).id == option_id:
                box.highlighted = index
                return

    # ---- right side ----

    @on(OptionList.OptionHighlighted, "#list")
    def row_moved(self) -> None:
        # Only sent for a move of the user, not when the list is rebuilt
        if self.armed and self.selected_id() != self.armed.id:
            self.disarm()
        self.selection_changed()

    def selection_changed(self) -> None:
        # The end of a message is where the question is; the list under a header starts at its top
        view = self.screen_stack[0].query_one("#preview", VerticalScroll)
        # Not anchor(): it pushes a text shorter than the view to the bottom
        scroll = view.scroll_end if self.current_session() else view.scroll_home
        view.call_after_refresh(scroll, animate=False, immediate=True)
        self.screen_stack[0].query_one("#preview-body", SelectableText).unpick()
        if self.attach_timer:
            self.attach_timer.stop()
        self.attach_timer = self.set_timer(ATTACH_DELAY, self.attach_if_live)
        self.draw()

    def attach_if_live(self) -> None:
        if not self.is_drawn:
            return
        session = self.current_session()
        if session and session.live and session.id not in self.terminals:
            self.open_terminal(session)

    def open_terminal(self, session: Session) -> Terminal:
        terminal = self.terminals.pop(session.id, None)
        if not terminal:
            terminal = Terminal(session.id)
            terminal.id = f"terminal-{session.id}"
            self.screen_stack[0].query_one("#views").mount(terminal)
        self.terminals[session.id] = terminal
        keep = {session.id, self.pending.session.id if self.pending else ""}
        for old in [i for i in self.terminals if i not in keep][:max(0, len(self.terminals) - MAX_TERMINALS)]:
            self.drop_terminal(old)
        self.draw()
        return terminal

    def drop_terminal(self, session_id: str) -> None:
        if terminal := self.terminals.pop(session_id, None):
            if terminal.has_focus:
                self.focus_list()
            views = self.screen_stack[0].query_one("#views", ContentSwitcher)
            if views.current == terminal.id:
                views.current = PREVIEW
            terminal.remove()

    @on(Terminal.Ended)
    def terminal_ended(self, event: Terminal.Ended) -> None:
        if self.terminals.get(event.terminal.session_id) is event.terminal:
            self.drop_terminal(event.terminal.session_id)
            self.refresh_sessions()

    @on(Selectable.Copied)
    def copied(self, event: Selectable.Copied) -> None:
        self.copy_to_clipboard(event.text)
        self.notify(self.text("copied"), timeout=2)

    def copy_to_clipboard(self, text: str) -> None:
        if not copy_with_command(text):
            # Asks the terminal to do it; not every terminal does
            super().copy_to_clipboard(text)

    @on(Terminal.ToggleFull)
    def terminal_full(self) -> None:
        self.action_full()
        self.draw_keys()

    @on(Terminal.Left)
    def terminal_left(self) -> None:
        self.focus_list()

    def on_descendant_focus(self) -> None:
        if self.loaded:
            self.draw_keys()

    def preview(self) -> object:
        if session := self.current_session():
            grid = Table.grid(padding=(0, 0, 1, 0), expand=True)
            # Chinese has no spaces to wrap at, and would be cut with an ellipsis
            grid.add_column(overflow="fold")
            if session.status == Status.WAITING and session.detail:
                grid.add_row(Text(session.detail, style="bold"))
            if session.message.text:
                grid.add_row(Message(session.message.text, code_theme=PlainCode()))
            else:
                grid.add_row(Text(self.text("preview.none"), style=self.palette.muted))
            if not session.live:
                grid.add_row(Text(self.text("preview.idle"), style=Style(color=self.palette.accent, meta={ON_CLICK: "app.enter_session"})))
            return grid
        if group := self.current_header():
            grid = Table.grid(padding=(0, 1, 1, 0), expand=True)
            grid.add_column(width=1)
            grid.add_column(ratio=1, overflow="fold")
            for s in group.sessions:
                body = Text(s.name, style="bold").append(f"\n{s.detail}" if s.detail else "", style="not bold")
                grid.add_row(Text(STATUS_ICON[s.status], style=self.status_style[s.status]), body)
            return grid
        if self.list_error:
            return styled(self.text("error.list", error=self.list_error), self.palette.urgent)
        if not self.loaded:
            return ""
        return styled(self.text("list.no_match" if self.query_text else "list.empty"), self.palette.muted)

    def draw(self) -> None:
        active = [s for s in self.sessions if not self.is_archived(s)]
        count = {status: sum(s.status == status for s in active) for status in Status}
        waiting = count[Status.WAITING] + count[Status.MAYBE]
        mood = zodiac.Mood.WAITING if waiting else zodiac.Mood.WORKING if count[Status.WORKING] else zodiac.Mood.RESTING
        now = datetime.now().astimezone()
        old = {s.id for s in active if s.since and (now - s.since).total_seconds() >= LONG_WAIT_SECONDS}
        # Only an answer makes it move again; stopping it or marking it as no question does not count
        moved = {s.id for s in active if s.id not in old and s.status in ANSWERED}
        self.player.follow(mood, frozenset(s.id for s in active if s.needs_me and s.id in old), moved)
        top = styled(self.text("top.waiting", n=waiting), self.palette.wait if waiting else self.palette.muted)
        rest = [self.text("top.working", n=count[Status.WORKING]), self.text("top.total", n=len(active))]
        top.append("".join(f" · {part}" for part in rest), style=self.palette.muted)
        for label, action in ((f"grouping.{self.grouping}", "app.group_by"), (f"order.{self.order}", "app.sort_by")):
            top.append(f" · {self.text(label)}", style=Style(color=self.palette.muted, meta={ON_CLICK: action}))
        if self.query_text:
            top.append(f"   {self.text('top.filter', query=self.query_text)}", style=self.palette.accent)
        if self.list_error:
            top.append(f"   {self.text('error.list', error=self.list_error.splitlines()[0])}", style=self.palette.urgent)
        self.part("#top").update(top)

        session, header = self.current_session(), self.current_header()
        name = session.name if session else self.header_title(header) if header else ""
        title = Text(name, style="bold", no_wrap=True, overflow="ellipsis")
        if session:
            title.append(f"   {self.text(f'status.{session.status}')}", style=self.status_style[session.status])
        self.part("#title").update(title)

        terminal = self.terminals.get(session.id) if session else None
        self.screen_stack[0].query_one("#views", ContentSwitcher).current = terminal.id if terminal else PREVIEW
        if not terminal:
            self.part("#preview-body").update(self.preview())
        self.draw_keys()

    def draw_keys(self) -> None:
        def keys(*pairs: tuple[str, str]) -> Text:
            line = Text(no_wrap=True, overflow="ellipsis")
            for key, label in pairs:
                click = Style(meta={ON_CLICK: f"app.press_key('{KEY_NAMES.get(key, key)}')"}) if key != "1-9" else Style()
                line.append(key, style=Style(color=self.palette.accent, bold=True) + click)
                line.append(f" {self.text(label)}", style=Style(color=self.palette.muted) + click).append("   ")
            return line

        session = self.current_session()
        if isinstance(self.focused, Terminal):
            line = keys(("←", "key.back"), ("Ctrl+Z", "key.back_any"), ("Ctrl+\\", "key.full" if self.list_box.display else "key.split"))
        elif self.armed:
            line = Text(self.text("armed", name=self.armed.name) + "   ", style=self.palette.urgent)
            line.append(keys(("Esc", "key.keep")))
        elif self.pending:
            line = Text(self.text("pending", n=self.pending.number, name=self.pending.session.name, seconds=UNDO_SECONDS) + "   ")
            line.append(keys(("u", "key.undo"), ("Tab", "key.next")))
        elif session and session.needs_me:
            pairs = [("→", "key.open"), ("Tab", "key.next"), ("m", "key.restate")]
            if session.waiting_for == claude.QUESTION_DIALOG:
                pairs.insert(0, ("1-9", "key.answer"))
            if session.status == Status.MAYBE:
                pairs.insert(1, ("d", "key.dismiss"))
            line = keys(*pairs, ("f", "key.full"), ("Ctrl+X", "key.stop_delete"), ("?", "key.help"))
        elif session:
            pull = [("w", "key.pull")] if session.pulls else []
            line = keys(("→", "key.open"), ("f", "key.full"), ("Tab", "key.next"), *pull, ("v", "key.move_to_group"),
                        ("g", "key.group_by"), ("t", "key.sort_by"), ("Ctrl+X", "key.stop_delete"), ("?", "key.help"))
        else:
            line = keys(("Space", "key.fold"), ("z", "key.fold_all"), ("g", "key.group_by"), ("t", "key.sort_by"), ("Tab", "key.next"),
                        ("Ctrl+X", "key.stop_delete"), ("?", "key.help"))
        self.part("#keys").update(line)

    async def on_click(self, event: events.Click) -> None:
        if action := event.style.meta.get(ON_CLICK):
            await self.run_action(action, self.screen)

    def action_press_key(self, key: str) -> None:
        """A click on a key hint."""
        self.simulate_key(key)

    # ---- moving around ----

    def action_next_waiting(self) -> None:
        if not self.go_next_waiting():
            self.notify(self.text("none_waiting"))

    def go_next_waiting(self) -> bool:
        """Selects the next session below the current one that needs me, starting over at the end."""
        skip = self.pending.session.id if self.pending else ""
        sections = [section for section in self.sections() if section.kind != ARCHIVED]
        found = {s.id for section in sections for s in section.sessions if s.needs_me and s.id != skip}
        for section in sections:
            for header in (section, *section.groups):
                if any(s.id in found for s in header.sessions):
                    self.set_folded(header, False)
        self.reload()
        box = self.list_box
        spots = [i for i in range(box.option_count) if box.get_option_at_index(i).id in found]
        if not spots:
            return False
        here = box.highlighted if box.highlighted is not None else -1
        box.highlighted = next((i for i in spots if i > here), spots[0])
        return True

    @on(OptionList.OptionSelected, "#list")
    def row_chosen(self) -> None:
        if self.current_header():
            self.action_fold()
        else:
            self.action_enter_session()

    def action_enter_session(self) -> None:
        if session := self.current_session():
            self.open_terminal(session).focus()

    def focus_list(self) -> None:
        self.set_full(False)
        self.list_box.focus()

    def set_full(self, full: bool) -> None:
        """Gives the whole window to the session. Going back to the list always ends it."""
        for selector in ("#list", "#head"):
            self.screen_stack[0].query_one(selector).display = not full
        self.screen_stack[0].query_one("#right").set_class(full, "full")

    def action_full(self) -> None:
        full = self.list_box.display
        if isinstance(self.focused, Terminal):
            self.set_full(full)
        elif self.current_session():
            self.action_enter_session()
            self.set_full(True)

    # ---- folding and grouping ----

    def action_fold(self) -> None:
        if header := self.current_header():
            self.set_folded(header, not self.is_folded(header))
            self.state.save()
            self.reload()

    def action_fold_all(self) -> None:
        """First folds the groups, then everything, then opens it all again."""
        sections = [section for section in self.sections() if section.kind != ARCHIVED]
        groups = [g for s in sections for g in s.groups if g.name]
        # Folded away with its row, the selection would jump; its header takes over
        session, header = self.current_session(), None
        if any(not self.is_folded(g) and not self.is_folded(s) for s in sections for g in s.groups if g.name):
            header = next((g for g in groups if session in g.sessions), None)
            for group in groups:
                self.set_folded(group, True)
        elif any(not self.is_folded(s) for s in sections):
            header = next((s for s in sections if session in s.sessions or self.selected_id() in [g.id for g in s.groups]), None)
            for section in sections:
                self.set_folded(section, True)
        else:
            for one in (*sections, *groups):
                self.set_folded(one, False)
        self.state.save()
        self.reload()
        if header:
            self.select(header.id)

    def action_sort_by(self) -> None:
        self.order = self.order.next
        if self.order == Order.MANUAL and not self.state.places:
            # Nothing was moved yet
            self.order = self.order.next
        self.state.order = str(self.order)
        self.state.save()
        self.reload()

    def action_group_by(self) -> None:
        self.grouping = self.grouping.next
        self.state.grouping = str(self.grouping)
        self.state.save()
        selected = self.current_session()
        if selected:
            # Stay on the same session
            self.show_session(selected)
        self.reload()

    def action_move_to_group(self) -> None:
        """Puts the selected session into a group, or renames the group whose header is selected."""
        if session := self.current_session():
            title = self.text("group.title", name=session.name)
            self.push_screen(Picker(title, "", partial(self.group_choices, session)), partial(self.group_chosen, [session]))
            return
        header = self.current_header()
        is_group = isinstance(header, Group) or header is not None and header.kind == Grouping.GROUP and bool(header.name)
        if not is_group:
            self.notify(self.text("group.select"), severity="warning")
            return
        if not all(self.labels.of(s).manual for s in header.sessions):
            self.notify(self.text("group.automatic"), severity="warning")
            return
        # Also those a filter or the archive hides
        project = header.project
        members = [s for s in self.sessions if project in ("", s.project) and self.labels.of(s).key == header.name.upper()]
        self.push_screen(Picker(self.text("group.rename_title", name=header.name), header.name, partial(self.rename_choices, header.name)),
                         partial(self.group_chosen, members))

    def group_choices(self, session: Session, typed: str) -> list[Choice]:
        now, members = self.labels.of(session), {}
        for other in self.sessions:
            if other.project == session.project and (key := self.labels.of(other).key) and key != now.key:
                members.setdefault(key, []).append(other)
        names = {key: min(self.labels.of(s).name for s in found) for key, found in members.items()}
        choices = [Choice(names[key], names[key], self.text("group.count", n=len(members[key])))
                   for key in sorted(members) if typed.upper() in key]
        # The one that was typed in full comes first
        choices.sort(key=lambda c: c.name.upper() != typed.upper())
        if typed and typed.upper() not in {*members, now.key}:
            choices.append(Choice(self.text("group.new", name=typed), typed))
        if now.manual and not typed:
            choices.append(Choice(self.text("group.take_out", name=now.name)))
        return choices

    def rename_choices(self, old: str, typed: str) -> list[Choice]:
        if typed and typed != old:
            return [Choice(self.text("group.rename", old=old, new=typed), typed)]
        # Not the first, so that Enter alone changes nothing
        return [Choice(self.text("group.keep"), old), Choice(self.text("group.dissolve"), hint=self.text("group.dissolve_hint"))]

    def group_chosen(self, sessions: list[Session], choice: Choice | None) -> None:
        if not choice:
            return
        for session in sessions:
            self.labels.put(session, choice.name)
        self.state.save()
        kept = self.current_session()
        self.show_session(sessions[0])
        self.reload()
        if not kept:
            # The header has a new name
            header = next((h for section in self.sections() for h in (*section.groups, section)
                           if sessions[0] in h.sessions and h.name), None)
            self.select(header.id if header else sessions[0].id)

    def show_session(self, session: Session) -> None:
        """Unfolds what is around it."""
        for section in self.sections():
            for header in (section, *section.groups):
                if session in header.sessions:
                    self.set_folded(header, False)

    def action_place(self, step: int) -> None:
        """Moves the selected session or group up or down."""
        if self.query_text:
            self.notify(self.text("place.filter"), severity="warning")
            return
        selected = self.selected_id()
        if isinstance(self.current_header(), Section):
            self.notify(self.text("place.section"), severity="warning")
        elif places := move(self.sections(), selected, step):
            if self.order != Order.MANUAL:
                self.notify(self.text("place.done"), timeout=4)
            self.order, self.state.places = Order.MANUAL, places
            self.state.order = str(self.order)
            self.state.save()
            self.reload()
            self.select(selected)

    def action_pin(self) -> None:
        session = self.current_session()
        if not session:
            self.notify(self.text("pin.select"), severity="warning")
            return
        known = {s.id for s in self.sessions}
        pinned = [i for i in self.state.pinned if i in known]
        self.state.pinned = [i for i in pinned if i != session.id] if session.id in pinned else [session.id, *pinned]
        # One out of sight is not at the top
        self.state.archived.pop(session.id, None)
        self.state.save()
        self.show_session(session)
        self.reload()

    # ---- pull requests ----

    def action_open_pull(self) -> None:
        session, header = self.current_session(), self.current_header()
        links = list(dict.fromkeys(url for s in ([session] if session else header.sessions if header else []) for url in s.pulls))
        if not links:
            self.notify(self.text("pull.none"), severity="warning")
        elif len(links) == 1:
            self.open_url(links[0])
        else:
            def choices(typed: str) -> list[Choice]:
                found = []
                for url in links:
                    pull = self.pulls.get(url) or Pull()
                    label = f"{pulls.number(url)} {pull.title}".strip()
                    if typed.lower() in label.lower():
                        found.append(Choice(label, url, self.text(f"pull.{pull.state}")))
                return found
            self.push_screen(Picker(self.text("pull.which"), "", choices, self.text("pull.search")), self.pull_chosen)

    def pull_chosen(self, choice: Choice | None) -> None:
        if choice:
            self.open_url(choice.name)

    # ---- answering ----

    def action_answer(self, number: int) -> None:
        session = self.current_session()
        if not session or session.status != Status.WAITING:
            return
        if session.waiting_for != claude.QUESTION_DIALOG:
            # A number typed into a permission prompt could approve it by accident
            is_permission = bool(session.waiting_for)
            self.notify(self.text("answer.permission" if is_permission else "answer.not_menu"), severity="warning")
            return
        self.finish_pending()
        self.open_terminal(session)
        self.pending = Pending(session, number, self.set_timer(UNDO_SECONDS, self.finish_pending))
        self.go_next_waiting()
        self.draw()

    def finish_pending(self) -> None:
        if not self.pending:
            return
        pending, self.pending = self.pending, None
        pending.timer.stop()
        self.deliver(pending)
        self.draw()

    @work
    async def deliver(self, pending: Pending) -> None:
        """Sends the number only if the session still waits on a question, not on an approval that came up since."""
        transcripts, dismissed = self.transcripts, dict(self.state.dismissed)
        try:
            latest = await self.run_worker(lambda: claude.list_sessions(transcripts, dismissed), thread=True).wait()
        except Exception as error:
            self.notify(str(error), severity="error")
            return
        now = next((s for s in latest if s.id == pending.session.id), None)
        terminal = self.terminals.get(pending.session.id)
        same = now and now.waiting_for == claude.QUESTION_DIALOG and now.message.id == pending.session.message.id
        if not same or not terminal:
            self.notify(self.text("pending.changed", name=pending.session.name), severity="warning")
            return
        terminal.write(str(pending.number))
        self.refresh_sessions()

    def action_undo(self) -> None:
        if self.pending:
            pending, self.pending = self.pending, None
            pending.timer.stop()
            self.select(pending.session.id)
            self.draw()
            self.notify(self.text("pending.cancelled"))
        elif self.last_archived:
            for session_id in self.last_archived:
                self.state.archived.pop(session_id, None)
            self.state.save()
            self.reload()
            self.select(self.last_archived[0])
            self.last_archived = []

    def action_restate(self) -> None:
        session = self.current_session()
        if not session:
            return
        if session.waiting_for:
            self.notify(self.text("restate.dialog"), severity="warning")
        elif session.status == Status.WORKING:
            self.notify(self.text("restate.busy"), severity="warning")
        else:
            self.send(session, self.config.restate_prompt or RESTATE_PROMPT[self.text.language])

    @work
    async def send(self, session: Session, message: str) -> None:
        await self.deliver_text(session, message)

    async def deliver_text(self, session: Session, message: str) -> bool:
        sent = await self.open_terminal(session).send_message(message)
        if not sent:
            self.notify(self.text("send.draft"), severity="warning")
        return sent

    def action_dismiss(self) -> None:
        session = self.current_session()
        if session and session.status == Status.MAYBE:
            self.state.dismissed[session.id] = session.message.id
            self.state.save()
            session.status = Status.DONE
            self.reload()

    # ---- managing ----

    def action_rename(self) -> None:
        session = self.current_session()
        if not session:
            # The name of a group is changed where it was given
            self.action_move_to_group()
        elif session.waiting_for:
            self.notify(self.text("rename.dialog"), severity="warning")
        else:
            def choices(typed: str) -> list[Choice]:
                if not typed or typed == session.name:
                    return [Choice(self.text("group.keep"))]
                return [Choice(self.text("group.rename", old=session.name, new=typed), typed)]
            self.push_screen(Picker(self.text("rename.title"), session.name, choices, self.text("rename.placeholder")),
                             partial(self.rename_chosen, session))

    @work
    async def rename_chosen(self, session: Session, choice: Choice | None) -> None:
        if not choice or not choice.name:
            return
        if await self.deliver_text(session, f"/rename {choice.name}"):
            self.renamed[session.id] = session.name, choice.name, datetime.now()
            self.keep_new_names(self.sessions)
            self.reload()

    def keep_new_names(self, sessions: list[Session]) -> None:
        for session in sessions:
            old, new, since = self.renamed.get(session.id, ("", "", datetime.now()))
            if session.name == old and (datetime.now() - since).total_seconds() < RENAME_SECONDS:
                session.name = new
            elif session.name != new:
                self.renamed.pop(session.id, None)

    @work(thread=True, exclusive=True, group="history")
    def action_history(self) -> None:
        try:
            found = history.list_past()
        except (ClaudeError, OSError, ValueError) as error:
            self.call_from_thread(self.notify, str(error), severity="error", markup=False)
            return
        self.call_from_thread(self.show_history, found)

    def show_history(self, found: list[history.Past]) -> None:
        if len(self.screen_stack) > 1:
            # Another window was opened while the files were read
            return
        if not found:
            self.notify(self.text("history.none"))
            return
        by_id = {past.session_id: past for past in found}

        def choices(typed: str) -> list[Choice]:
            words = typed.lower().split()
            fitting = [p for p in found if all(w in f"{p.name} {self.group_of_past(p)} {p.project}".lower() for w in words)]
            return [Choice(p.name, p.session_id, f"{short_path(p.project)}   {self.text('history.ago', age=self.age(p.since))}")
                    for p in fitting]

        def chosen(choice: Choice | None) -> None:
            if choice:
                self.restore(by_id[choice.name])
        self.push_screen(Picker(self.text("history.title", n=len(found)), "", choices, self.text("history.search")), chosen)

    def group_of_past(self, past: history.Past) -> str:
        return self.state.groups.get(past.session_id, "")

    @work(thread=True)
    def restore(self, past: history.Past) -> None:
        # The folder may be gone, as a worktree is once its session was deleted
        folder = next((place for place in (past.cwd, past.project) if os.path.isdir(place)), "")
        try:
            if not folder:
                raise ClaudeError(self.text("history.no_folder", path=past.cwd))
            with self.command_lock:
                new_id = claude.resume(past.session_id, folder)
        except (ClaudeError, OSError) as error:
            self.call_from_thread(self.notify, self.text("history.failed", reason=str(error)), severity="error", timeout=15, markup=False)
            return
        self.call_from_thread(self.came_back, new_id, past)

    def came_back(self, new_id: str, past: history.Past) -> None:
        self.restored.add(new_id)
        self.wanted = new_id
        self.notify(self.text("history.done", name=past.name), timeout=5, markup=False)
        self.refresh_sessions()

    def action_clear(self) -> None:
        found = progress.leftovers(self.sessions, self.ticket_of, self.pulls.get, datetime.now().astimezone(), set(self.state.pinned))
        if not found:
            self.notify(self.text("clear.none"))
            return

        def chosen(ids: list[str] | None) -> None:
            # Some may have started again while the window was open
            self.delete([s for s in self.sessions if s.id in (ids or ()) and s.status in FINISHED])
        self.push_screen(ClearPicker(found), chosen)

    @work(thread=True)
    def run_command(self, command: Callable[..., None], *args: str) -> None:
        try:
            with self.command_lock:
                command(*args)
        except (ClaudeError, OSError) as error:
            # Claude Code explains why it refused, for example unpushed work
            self.call_from_thread(self.notify, str(error), severity="error", timeout=15, markup=False)
        self.call_from_thread(self.refresh_sessions)

    def action_stop(self) -> None:
        if session := self.current_session():
            self.drop_terminal(session.id)
            self.run_command(claude.stop, session.id)

    def action_archive(self) -> None:
        """Puts sessions out of sight without stopping or deleting them, or takes one out again."""
        session, header = self.current_session(), self.current_header()
        if session and self.is_archived(session):
            del self.state.archived[session.id]
            self.state.save()
            self.notify(self.text("archive.back", name=session.name), timeout=3, markup=False)
            self.reload()
            return
        if header and header.id == f"{ARCHIVED}:":
            return
        # A group only loses what is finished; one session is the user's own call
        chosen = [session] if session else [s for s in header.sessions if s.status in FINISHED] if header else []
        if not chosen:
            self.notify(self.text("archive.none"), severity="warning")
            return
        kept = len(header.sessions) - len(chosen) if header else 0
        known = {s.id for s in self.sessions}
        before = {i: look for i, look in self.state.archived.items() if i in known}
        self.state.archived = before | {s.id: self.look(s) for s in chosen}
        self.last_archived = [s.id for s in chosen]
        self.state.save()
        self.notify(self.text("archive.done", n=len(chosen)) + (self.text("archive.kept", n=kept) if kept else ""), timeout=5)
        self.reload()

    def action_stop_or_delete(self) -> None:
        """Ctrl+X as in Claude's own view: stop, and delete when pressed again. On a header: delete all of it."""
        if armed := self.armed:
            self.disarm()
            self.delete([armed])
        elif session := self.current_session():
            self.armed = session
            self.armed_timer = self.set_timer(DELETE_SECONDS, self.disarm)
            if session.live:
                self.action_stop()
            self.draw_keys()
        else:
            self.action_remove()

    def disarm(self) -> None:
        if self.armed:
            self.armed = None
            self.armed_timer.stop()
            self.draw_keys()

    def delete(self, sessions: list[Session]) -> None:
        for session in sessions:
            self.drop_terminal(session.id)
            self.run_command(claude.remove, session.id)
        if sessions:
            self.notify(self.text("remove.done", n=len(sessions)), timeout=5)

    def action_remove(self) -> None:
        self.disarm()
        session, header = self.current_session(), self.current_header()
        if session:
            sessions, title, body = [session], self.text("remove.title", name=session.name), Text()
        elif header:
            sessions = header.sessions
            title = self.text("remove.group", name=self.header_title(header), n=len(sessions))
            body = Text("\n".join(f"{STATUS_ICON[s.status]} {s.name}" for s in sessions[:MAX_NAMES]) + "\n")
            if len(sessions) > MAX_NAMES:
                body.append(self.text("remove.more", n=len(sessions) - MAX_NAMES) + "\n")
            if active := sum(s.needs_me or s.status == Status.WORKING for s in sessions):
                body.append(self.text("remove.active", n=active) + "\n", style=self.palette.urgent)
            body.append("\n")
        else:
            return

        def done(confirmed: bool | None) -> None:
            if confirmed:
                self.delete(sessions)
        self.push_screen(Dialog(title, body.append(self.text("remove.body")), self.text("confirm")), done)

    def action_new(self) -> None:
        header = self.current_header()
        session = self.current_session() or (header.sessions[0] if header else None)
        # Above several groups, only the header of one says which is meant
        is_section = isinstance(header, Section) and header.kind != Grouping.GROUP
        group = self.labels.of(session) if session and not is_section else Label()
        places = [session.project, session.cwd] if is_section and session else [session.cwd, session.project] if session else []
        # A worktree may be gone
        folder = next((place for place in places if os.path.isdir(place)), os.getcwd())
        home = find_project(folder)

        def group_in(where: str) -> Label:
            """Another project has its own groups; only a list by group shows them as one."""
            is_shared = self.grouping == Grouping.GROUP and not group.is_local
            return group if is_shared or find_project(where) == home else Label()

        def title(where: str) -> str:
            found = group_in(where)
            return self.text("new.group", name=found.name) if found.manual else ""

        # A name found in names is written into the new one too, so that others see it
        prefix = f"{group.name} " if group.name and not group.manual else ""
        draft = Draft(self.unsent or prefix, folder)

        def closed(is_start: bool | None) -> None:
            if is_start:
                self.unsent = ""
                self.start_session(draft, group_in(draft.folder))
            else:
                self.unsent = draft.prompt if draft.prompt.strip() != prefix.strip() else ""
        self.push_screen(NewSession(draft, self.known_folders(folder), title), closed)

    def known_folders(self, first: str) -> list[str]:
        """Where sessions run or were started before, the latest first."""
        latest = sorted(self.sessions, key=lambda s: s.since.timestamp() if s.since else 0, reverse=True)
        found = [first, *self.state.folders, *(place for s in latest for place in (s.project, s.cwd))]
        return [place for place in dict.fromkeys(found) if os.path.isdir(place)][:MAX_FOLDERS]

    @work(thread=True)
    def start_session(self, draft: Draft, group: Label) -> None:
        try:
            new_id = claude.start(draft.prompt.strip(), draft.folder, draft.model, draft.permission, draft.agent)
        except (ClaudeError, OSError) as error:
            self.call_from_thread(self.start_failed, draft, str(error))
            return
        self.call_from_thread(self.started, new_id, draft, group.name)
        self.call_from_thread(self.refresh_sessions)

    def start_failed(self, draft: Draft, reason: str) -> None:
        # Pressing the key again brings the text back
        self.unsent = self.unsent or draft.prompt
        self.notify(self.text("new.failed", reason=reason), severity="error", timeout=15, markup=False)

    def started(self, new_id: str, draft: Draft, group: str) -> None:
        self.state.folders = [draft.folder, *(f for f in self.state.folders if f != draft.folder)][:MAX_FOLDERS]
        if new_id and group:
            self.labels.put(Session(new_id, "", claude.name_of(draft.prompt.strip()), "", Status.WORKING), group)
        self.state.save()

    def action_filter(self) -> None:
        self.open_input(FILTER, self.text("input.filter"), self.query_text)

    def open_input(self, mode: str, title: str, value: str) -> None:
        line = self.query_one("#line", Input)
        self.input_mode, line.border_title, line.value = mode, Text(title), value
        line.cursor_position = len(value)
        line.add_class("open")
        line.focus()

    def close_input(self) -> None:
        self.input_mode = ""
        self.query_one("#line").remove_class("open")
        self.list_box.focus()

    @on(Input.Changed, "#line")
    def line_changed(self, event: Input.Changed) -> None:
        if self.input_mode == FILTER:
            self.query_text = event.value
            self.reload()

    @on(Input.Submitted, "#line")
    def line_submitted(self) -> None:
        self.close_input()

    def action_cancel(self) -> None:
        if self.armed:
            self.disarm()
            return
        if self.input_mode in ("", FILTER):
            self.query_text = ""
        self.close_input()
        self.reload()

    def action_official(self) -> None:
        with self.suspend():
            subprocess.run(["claude", "agents"], check=False)
        self.refresh_sessions()

    def action_help(self) -> None:
        # Two columns, so it fits a low window
        columns = []
        for titles in HELP_COLUMNS:
            rows = []
            for title in titles:
                rows += [("", "")] if rows else []
                rows.append((styled(self.text(title), "bold"), ""))
                rows += [(Text(key, style=self.palette.accent), self.text(label)) for key, label in HELP_KEYS[title]]
            columns.append(rows)
        columns[1] += [("", ""), (Text(self.text("key.mouse"), style=self.palette.accent), self.text("key.copy"))]
        grid = Table.grid(padding=(0, 2))
        for left, right in zip_longest(*columns, fillvalue=("", "")):
            grid.add_row(*left, *right)
        self.push_screen(Dialog(self.text("help.title"), grid, self.text("close")))


    def _handle_exception(self, error: Exception) -> None:
        # Textual shows it on the screen, which is gone with the window
        self.error_file = write_error(error, version("munkin"))
        super()._handle_exception(error)


def main() -> None:
    parser = argparse.ArgumentParser(prog="munkin", description="A terminal workspace for Claude Code background sessions.")
    parser.add_argument("--version", action="version", version=version("munkin"))
    parser.parse_args()
    try:
        config = load_config()
        fix_key_names()
    except ConfigError as error:
        sys.exit(f"munkin: {error}")
    if not shutil.which("claude"):
        sys.exit(Texts(config.language)("error.no_claude"))
    # Some shells and tools export a fixed size. It would win over the real one, here and in the sessions we show
    for name in ("COLUMNS", "LINES"):
        os.environ.pop(name, None)
    desk = Munkin(config, PALETTES.get(config.theme) or detect_palette())
    desk.run()
    if desk.error_file:
        sys.exit(desk.text("error.crash", path=desk.error_file))


if __name__ == "__main__":
    main()
