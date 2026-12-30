"""The main screen: sessions on the left, the selected one live on the right."""
import argparse
import asyncio
import os
import shutil
import signal
import subprocess
import sys
import time
from datetime import datetime
from functools import partial
from importlib.metadata import version
from itertools import zip_longest
from pathlib import Path
from threading import Lock

from rich.style import Style
from rich.table import Table
from rich.text import Text
from textual import events, on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.timer import Timer
from textual.widgets import ContentSwitcher, Input, OptionList, Static
from textual.widgets.option_list import Option

from . import answering, asking, claude, clips, effects, film, notify, pulls, zodiac
from .answering import Answering, Pending
from .arranging import Arranging
from .away import Away
from .claude import ClaudeError, Session, Status
from .complete import Catalog
from .config import Config, ConfigError, State, load_config
from .copying import Selectable, copy_with_command
from .errors import write_error
from .folders import short_path
from .groups import ARCHIVED, PINNED, Group, Grouping, Labels, Order, Section, make_sections, matches, sort_key
from .i18n import Texts
from .keys import fix_key_names
from .lookup import Lookup
from .managing import Managing
from .parts import ON_CLICK, styled
from .pulls import OVER, Pull
from .rows import Rows
from .session_list import LIST_WIDTH, SPINNER_SECONDS, STATUS_ICON, SessionList
from .stage import ANSWERED, Stage
from .terminal import Terminal
from .theme import PALETTES, UNKNOWN, Message, Palette, PlainCode, markdown_theme, parse_background
from .tickets import Ticket
from .windows import Choice, Dialog, Picker

REFRESH_SECONDS = 3
# Moving quickly through the list should not attach to every session on the way
ATTACH_DELAY = 0.25
# Views kept open, so going back to a session is instant and a draft in its input survives
MAX_TERMINALS = 4
# How long an answer about a pull request or a ticket is good for
PULL_SECONDS = 180
TICKET_SECONDS = 600
# The oldest Claude Code this was tried with
TESTED_VERSION = (2, 1, 200)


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
    "help.other": [("o", "key.official"), ("e", "key.effect"), ("p", "key.animal"), ("l", "key.leave"),
                   ("?", "key.help"), ("q", "key.quit")],
}
# What stands left and right in the help window
HELP_COLUMNS = (("help.move", "help.waiting", "help.other"), ("help.arrange", "help.manage"))

# As shown at the bottom, and as Textual calls them
KEY_NAMES = {"→": "right", "←": "left", "Ctrl+Z": "ctrl+z", "Ctrl+X": "ctrl+x", "Ctrl+R": "ctrl+r", "Ctrl+T": "ctrl+t", "Esc": "escape",
             "Ctrl+\\": "ctrl+backslash", "Tab": "tab", "Space": "space", "/": "slash", "?": "question_mark"}



FILTER = "filter"
PREVIEW = "preview"


class SelectableText(Selectable, Static):
    pass


class Munkin(Rows, Stage, Arranging, Answering, Managing, App):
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
    #effects {{ height: 11; margin-top: 1; }}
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
        Binding("o", "official"), Binding("e", "choose_effect"), Binding("p", "choose_animal"), Binding("l", "leave"),
        Binding("question_mark", "help"), Binding("escape", "cancel"), Binding("q", "quit"),
    ]

    def __init__(self, config: Config, palette: Palette, pictures: asking.Pictures | None = None) -> None:
        # The style sheet is built in the constructor and already needs the colours
        self.palette = palette
        # None if the terminal shows no pictures
        self.pictures = pictures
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
        self.player = effects.Player(self.state.effect if self.state.effect in effects.CHOICES else "", greets=True)
        self.stage_shown, self.stage_time, self.stage_covered = Text(), time.monotonic(), False
        # The frame that is up as a picture, and where
        self.picture_shown: tuple[tuple[str, int], tuple[int, int, int, int]] | None = None
        self.picture_turn = 0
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
                "desk-urgent": self.palette.urgent, "desk-selected": self.palette.selected or self.palette.line}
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
        # Ends as with "q", which leaves the terminal as it was
        asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, self.exit)
        self.list_box.focus()
        self.refresh_sessions()
        self.set_interval(REFRESH_SECONDS, self.refresh_sessions)
        self.check_version()
        self.set_interval(SPINNER_SECONDS, self.list_box.spin)
        self.set_interval(1 / clips.FPS, self.play)

    def on_resize(self, event: events.Resize) -> None:
        # The terminal may have dropped it
        self.clear_picture()
        self.place_stage()

    # ---- the stage at the top left ----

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

    # ---- news ----

    def tell_news(self, before: list[Session]) -> None:
        """Tells the system about sessions that now need me, are done or failed, unless I am looking at them."""
        old = {s.id: s.status for s in before}
        told = (Status.WAITING, Status.MAYBE, Status.DONE, Status.FAILED)
        news = [s for s in self.sessions if s.status in told and old.get(s.id) != s.status and s.session_id not in self.restored]
        self.restored -= {s.session_id for s in self.sessions}
        looked_at = self.current_session() if self.app_focus else None
        # Marked by hand as no question
        news = [s for s in news if not (looked_at and s.id == looked_at.id) and (old.get(s.id), s.status) != (Status.MAYBE, Status.DONE)]
        # Names and questions are not for those who pass by
        if not news or not self.config.notifications or self.is_away:
            return
        if len(news) == 1:
            title = f"{news[0].name} · {self.text(f'status.{news[0].status}')}"
            body = news[0].detail or next(iter(news[0].message.text.strip().splitlines()[-1:]), "")
        else:
            title = self.text("news.title", n=len(news))
            count = {status: sum(s.status == status for s in news) for status in told}
            body = " · ".join(self.text(f"news.{status}", n=n) for status, n in count.items() if n)
        self.tell_system(title, body)

    @property
    def is_away(self) -> bool:
        return isinstance(self.screen, Away)

    def action_leave(self) -> None:
        self.push_screen(Away(self.pictures if self.state.pictures else None))

    def notify(self, *args, **more) -> None:
        if not self.is_away:
            super().notify(*args, **more)

    def tell_system(self, title: str, body: str) -> None:
        if (sequence := notify.terminal_sequence(title, body)) and self._driver:
            self.write_to_terminal(sequence)
        else:
            self.run_worker(partial(notify.show_with_system, title, body), thread=True)

    def write_to_terminal(self, orders: str) -> None:
        """In line with what Textual writes, so that neither ends up inside the other."""
        if self._driver:
            self._driver.write(orders)
            self._driver.flush()

    @work(thread=True)
    def check_version(self) -> None:
        try:
            found = claude.read_version()
        except (ClaudeError, OSError):
            return
        if found and tuple(int(part) for part in found.split(".")) < TESTED_VERSION:
            tested = ".".join(map(str, TESTED_VERSION))
            self.call_from_thread(self.notify, self.text("version.old", found=found, tested=tested), severity="warning", timeout=10)

    # ---- list ----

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
            if session.is_shell:
                grid.add_row(Text(f"$ {session.prompt}", style="bold"))
                if session.detail:
                    grid.add_row(Text(session.detail))
            elif session.message.text:
                grid.add_row(Message(session.message.text, code_theme=PlainCode()))
            else:
                grid.add_row(Text(self.text("preview.none"), style=self.palette.muted))
            if not session.live:
                idle = self.text("preview.shell" if session.is_shell else "preview.idle")
                grid.add_row(Text(idle, style=Style(color=self.palette.accent, meta={ON_CLICK: "app.enter_session"})))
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
        # Only an answer makes it move again; stopping it or marking it as no question does not count
        moved = {s.id for s in active if s.status in ANSWERED}
        self.player.follow(mood, frozenset(s.id for s in active if s.needs_me), moved)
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
        self.part("#title").update(self.title_line(session, header))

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
            line = Text(self.text("pending", n=self.pending.number, name=self.pending.session.name, seconds=answering.UNDO_SECONDS) + "   ")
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
        self.clear_picture()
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
    reply = asking.ask()
    desk = Munkin(config, PALETTES.get(config.theme) or parse_background(reply) or UNKNOWN, asking.read(reply))
    try:
        desk.run()
    finally:
        if desk.pictures:
            # Also after a crash, when the page had no chance to
            print(film.clear() + film.clear(film.STAGE_NUMBERS), end="", flush=True)
    if desk.error_file:
        sys.exit(desk.text("error.crash", path=desk.error_file))


if __name__ == "__main__":
    main()
