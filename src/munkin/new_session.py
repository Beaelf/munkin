"""The window for a new session: what to do, and where and how to run it."""
from collections.abc import Callable
from dataclasses import dataclass, replace

from rich.cells import set_cell_size
from rich.style import Style
from rich.text import Text
from textual import events, on, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.screen import ModalScreen
from textual.widgets import Input, OptionList, Static, TextArea

from . import claude, complete
from .claude import ClaudeError
from .complete import Catalog, Kind, Suggestion, Token, token_at
from .folders import cut_path, full_path, short_path
from .folders import suggest as suggest_folders
from .parts import MARKER, styled

# Marks which choice was clicked
CHOICE = "choice"
# As many as fit; the rest is reached by scrolling or typing
MAX_VISIBLE = 8
# More than this do not fit into one line
MAX_IN_LINE = 9
# The first is what Claude Code uses without being told
MODELS = ("", "fable", "opus", "sonnet", "haiku")
# Skipping all permission checks is left out on purpose: nobody should get there with an arrow key
PERMISSIONS = ("", "plan", "acceptEdits", "auto", "manual", "dontAsk")
FIELDS = ("#new-prompt", "#new-folder", "#new-model", "#new-permission", "#new-agent")


@dataclass
class Draft:
    """Everything that was entered. Kept when the window is closed or the start fails."""
    prompt: str = ""
    folder: str = ""
    model: str = ""
    permission: str = ""
    agent: str = ""
    # The name of the group it starts with, written there by munkin
    prefix: str = ""

    @property
    def command(self) -> str | None:
        """What stands after a "!" at the beginning: a shell command. None if it is something for Claude."""
        text = self.prompt.strip().removeprefix(self.prefix.strip()).strip()
        return text[1:].strip() if text.startswith("!") else None


class InOrder:
    """Runs the bindings of a field as the keys come in. Textual handles letters first and Backspace or arrows a moment later,
    which mixes them up when they arrive together."""

    def is_for_another(self, event: events.Key) -> bool:
        """The focus has moved on. What was typed before a click still belongs here."""
        return self.screen.focused not in (self, None) and event.time >= self.screen.clicked_at

    async def run_binding(self, event: events.Key) -> bool:
        """Whether the key is dealt with."""
        if self.is_for_another(event):
            # Sent here before an earlier key moved on to another field
            event.stop()
            event.prevent_default()
            self.screen.focused.post_message(events.Key(event.key, event.character))
            return True
        for binding in self._bindings.key_to_bindings.get(event.key, []):
            event.stop()
            event.prevent_default()
            await self.app.run_action(binding.action, self)
            return True
        return False


class Prompt(InOrder, TextArea):
    """Enter starts, as in Claude Code; Option+Enter, Shift+Enter, Ctrl+J or a backslash before Enter make a new line."""

    class Submitted(Message):
        pass

    async def _on_key(self, event: events.Key) -> None:
        screen, key = self.screen, event.key
        if self.is_for_another(event):
            await self.run_binding(event)
            return
        if screen.menu_open and key in ("up", "down"):
            screen.choose_suggestion(-1 if key == "up" else 1)
        elif screen.menu_open and key in ("enter", "tab") and screen.take_suggestion(is_enter=key == "enter"):
            pass
        elif key == "down" and self.navigator.is_last_wrapped_line(self.cursor_location):
            screen.move_field(1)
        elif key == "enter":
            row, column = self.cursor_location
            if column and self.document.get_line(row)[column - 1] == "\\":
                self.replace("\n", (row, column - 1), (row, column))
            else:
                self.post_message(self.Submitted())
        elif key in ("alt+enter", "shift+enter", "ctrl+j"):
            self.insert("\n")
        elif await self.run_binding(event):
            return
        else:
            await super()._on_key(event)
            return
        event.stop()
        event.prevent_default()


class FolderLine(InOrder, Input):
    """The arrow keys change the field, until something is typed: then they choose from the list below."""
    BINDINGS = [Binding("up", "vertical(-1)"), Binding("down", "vertical(1)"), Binding("tab", "leave"),
                Binding("left", "horizontal(-1)"), Binding("right", "horizontal(1)"), Binding("enter", "enter")]

    async def _on_key(self, event: events.Key) -> None:
        if not await self.run_binding(event):
            await super()._on_key(event)

    def action_enter(self) -> None:
        self.screen.folder_entered()

    def action_vertical(self, step: int) -> None:
        self.screen.list_folders()
        if self.screen.folders_open:
            self.screen.choose_folder(step)
        else:
            self.screen.move_field(step)

    def action_leave(self) -> None:
        if self.screen.take_folder():
            self.screen.focus_next()
        else:
            self.screen.warn("new.no_folder")

    def action_horizontal(self, step: int) -> None:
        self.screen.list_folders()
        if not self.screen.folders_open:
            self.screen.next_known_folder(step)
        elif step < 0:
            self.action_cursor_left()
        elif self.cursor_position < len(self.value):
            self.action_cursor_right()
        else:
            self.screen.go_into_folder()


class OneOf(InOrder, Static, can_focus=True):
    """All choices in one line; the arrow keys or a click choose."""
    BINDINGS = [Binding("left", "move(-1)"), Binding("right,space", "move(1)"), Binding("enter", "screen.start"),
                Binding("up", "screen.move_field(-1)"), Binding("down", "screen.move_field(1)")]

    def __init__(self, values: tuple[str, ...], names: Callable[[str], str], value: str, **kwargs) -> None:
        super().__init__(**kwargs)
        self.values, self.names = values, names
        self.value = value if value in values else values[0]

    def on_mount(self) -> None:
        self.draw()

    async def _on_key(self, event: events.Key) -> None:
        await self.run_binding(event)

    def watch_has_focus(self, has_focus: bool) -> None:
        super().watch_has_focus(has_focus)
        self.draw()

    def offer(self, values: tuple[str, ...]) -> None:
        self.values = values if self.value in values else (*values, self.value)
        self.draw()

    def draw(self) -> None:
        palette, line = self.app.palette, Text()
        for index, value in enumerate(self.values):
            is_chosen = value == self.value
            if len(self.values) > MAX_IN_LINE and not is_chosen:
                continue
            line.append(MARKER if is_chosen and self.has_focus else " ", style=palette.accent)
            style = Style(color=palette.accent if is_chosen else palette.muted, bold=is_chosen, meta={CHOICE: index})
            line.append(self.names(value), style=style).append("  ")
        if len(self.values) > MAX_IN_LINE:
            line.append(f"{self.values.index(self.value) + 1}/{len(self.values)}", style=palette.muted)
        self.update(line)

    def on_click(self, event: events.Click) -> None:
        if (index := event.style.meta.get(CHOICE)) is not None:
            self.pick(index)

    def pick(self, index: int) -> None:
        self.value = self.values[index]
        self.draw()

    def action_move(self, step: int) -> None:
        self.pick((self.values.index(self.value) + step) % len(self.values))


class NewSession(ModalScreen[bool]):
    """Fills in the draft it is given; the result says whether to start it."""
    BINDINGS = [Binding("escape", "close")]

    def __init__(self, draft: Draft, known: list[str], group_in: Callable[[str], str]) -> None:
        super().__init__()
        self.draft, self.known, self.group_in = draft, known, group_in
        self.clicked_at = 0.0
        self.folders: list[str] = []
        self.folder_index = 0
        self.folders_open = False
        # What the list of folders was made for
        self.listed = ""
        self.token: Token | None = None
        # A list closed with Esc stays closed until another word starts
        self.closed_at: tuple[int, int] | None = None
        self.suggestions: list[Suggestion] = []
        self.suggestion_index = 0
        self.is_reading = False
        # Why it did not start, shown until something is changed
        self.warning = ""

    @property
    def menu_open(self) -> bool:
        return self.token is not None

    def compose(self) -> ComposeResult:
        text = self.app.text
        with Vertical(id="dialog"):
            prompt = Prompt(self.draft.prompt, id="new-prompt", theme="css", highlight_cursor_line=False, soft_wrap=True,
                            placeholder=text("new.placeholder"))
            prompt.move_cursor(prompt.document.end)
            yield prompt
            yield OptionList(id="new-menu")
            with Horizontal(classes="new-row"):
                yield Static(text("new.folder"), classes="new-label")
                yield FolderLine(short_path(self.draft.folder), id="new-folder", compact=True)
            yield OptionList(id="new-folders")
            yield Static(id="new-more")
            with Horizontal(classes="new-row"):
                yield Static(text("new.model"), classes="new-label")
                yield OneOf(MODELS, lambda m: m or text("new.default"), self.draft.model, id="new-model")
            with Horizontal(classes="new-row"):
                yield Static(text("new.permission"), classes="new-label")
                yield OneOf(PERMISSIONS, lambda p: text(f"permission.{p or 'default'}"), self.draft.permission, id="new-permission")
            with Horizontal(classes="new-row"):
                yield Static(text("new.agent"), classes="new-label")
                yield OneOf(("",), lambda a: a or text("new.default"), self.draft.agent, id="new-agent")
            yield Static(id="new-keys")

    def on_mount(self) -> None:
        for name in ("#new-menu", "#new-folders"):
            self.query_one(name).can_focus = False
            self.query_one(name).display = False
        self.query_one("#new-more").display = False
        self.folder_changed()
        self.set_focus(self.query_one("#new-prompt"))

    def _forward_event(self, event: events.Event) -> None:
        if isinstance(event, events.MouseDown):
            self.clicked_at = event.time
        super()._forward_event(event)

    def on_click(self, event: events.Click) -> None:
        if event.widget is self:
            self.close_window()

    # ---- fields ----

    def move_field(self, step: int) -> None:
        index = next((i for i, name in enumerate(FIELDS) if self.focused is self.query_one(name)), 0) + step
        self.warning = ""
        self.draw_keys()
        if 0 <= index < len(FIELDS):
            self.set_focus(self.query_one(FIELDS[index]))

    def action_move_field(self, step: int) -> None:
        self.move_field(step)

    @property
    def is_drawn(self) -> bool:
        """False while the window opens or closes. News from its fields may still come in then."""
        return all(self.query(name) for name in ("#new-prompt", "#new-menu", "#new-folder", "#new-folders", "#new-agent", "#new-keys"))

    def on_descendant_focus(self) -> None:
        if not self.is_drawn:
            return
        if self.focused is not self.query_one("#new-folder") and self.folders_open:
            # Left with the mouse: what is shown is what will be used
            self.set_folder(self.draft.folder)
        if self.focused is not self.query_one("#new-prompt"):
            self.close_menu()
        self.draw_keys()

    def draw_keys(self) -> None:
        if self.warning:
            self.query_one("#new-keys").update(styled(self.app.text(self.warning), self.app.palette.wait))
            return
        if self.menu_open:
            key = "menu"
        elif replace(self.draft, prompt=self.query_one("#new-prompt").text).command is not None:
            key = "shell"
        elif self.focused is self.query_one("#new-prompt"):
            key = "prompt"
        elif self.focused is self.query_one("#new-folder"):
            key = "folders" if self.folders_open else "folder"
        else:
            key = "choice"
        self.query_one("#new-keys").update(styled(self.app.text(f"new.keys_{key}"), self.app.palette.muted))

    def warn(self, key: str) -> None:
        """Where the keys are: a message in the corner would cover the fields."""
        self.warning = key
        self.draw_keys()

    def draw_list(self, box: OptionList, lines: list[tuple[str, str]], chosen: int) -> None:
        palette, width = self.app.palette, max(20, self.size.width - 8)
        box.clear_options()
        for index, (label, about) in enumerate(lines):
            is_chosen = index == chosen
            line = styled(MARKER if is_chosen else " ", palette.accent).append(f" {label}", style="bold" if is_chosen else "")
            if about:
                line.append(f"   {about}", style=palette.muted)
            if line.cell_len > width:
                line.truncate(width, overflow="ellipsis")
            line.no_wrap = True
            box.add_option(line)
        if lines:
            box.highlighted = chosen

    # ---- folder ----

    def folder_changed(self) -> None:
        """Another folder has other skills and maybe other groups."""
        title = self.group_in(self.draft.folder) + self.app.text("new.title")
        self.query_one("#dialog").border_title = Text(title)
        self.show_agents()
        self.is_reading = True
        self.read_catalog(self.draft.folder)

    def set_folder(self, folder: str) -> None:
        line, is_new = self.query_one("#new-folder"), folder != self.draft.folder
        self.draft.folder = folder
        line.value = self.listed = short_path(folder)
        line.cursor_position = len(line.value)
        self.show_folders(False)
        if self.focused is line:
            # Typing replaces it
            line.select_all()
        if is_new:
            self.folder_changed()

    def next_known_folder(self, step: int) -> None:
        if self.known:
            index = self.known.index(self.draft.folder) + step if self.draft.folder in self.known else 0
            self.set_folder(self.known[index % len(self.known)])

    @on(Input.Changed, "#new-folder")
    def list_folders(self) -> None:
        """Also called before a folder is taken: keys can be faster than the message about the change."""
        value = self.query_one("#new-folder").value
        if value == self.listed or value == short_path(self.draft.folder) and not self.folders_open:
            return
        self.listed, self.warning = value, ""
        self.folders, self.folder_index = suggest_folders(value, self.known), 0
        self.show_folders(True)
        self.draw_folders()

    def show_folders(self, is_open: bool) -> None:
        self.folders_open = is_open
        self.query_one("#new-folders").display = is_open
        more = self.query_one("#new-more")
        more.display = is_open and len(self.folders) > MAX_VISIBLE
        more.update(styled(self.app.text("new.more", n=len(self.folders)), self.app.palette.muted))
        self.draw_keys()

    def draw_folders(self) -> None:
        box = self.query_one("#new-folders")
        self.draw_list(box, [(cut_path(short_path(folder), self.size.width - 24), "") for folder in self.folders], self.folder_index)
        if not self.folders:
            box.add_option(styled(f"  {self.app.text('new.no_folder')}", self.app.palette.wait))

    def choose_folder(self, step: int) -> None:
        self.list_folders()
        if self.folders:
            self.folder_index = (self.folder_index + step) % len(self.folders)
            self.draw_folders()

    def take_folder(self) -> bool:
        """Whether there is a folder now; nothing to do unless something was typed."""
        self.list_folders()
        if self.folders_open and self.folders:
            self.set_folder(self.folders[self.folder_index])
        return not self.folders_open

    def go_into_folder(self) -> None:
        self.list_folders()
        if self.folders:
            line = self.query_one("#new-folder")
            line.value = short_path(self.folders[self.folder_index]).rstrip("/") + "/"
            line.cursor_position = len(line.value)

    @on(OptionList.OptionSelected, "#new-folders")
    def folder_clicked(self, event: OptionList.OptionSelected) -> None:
        if self.folders:
            self.folder_index = event.option_index
            self.take_folder()

    def folder_entered(self) -> None:
        self.list_folders()
        if self.folders_open:
            self.take_folder()
        else:
            self.action_start()

    # ---- / and @ ----

    @work(thread=True, exclusive=True, group="catalog")
    def read_catalog(self, folder: str) -> None:
        try:
            found = claude.read_catalog(folder)
        except ClaudeError:
            # Starting works without it
            found = None
        self.app.call_from_thread(self.catalog_read, folder, found)

    def catalog_read(self, folder: str, found: Catalog | None) -> None:
        if found:
            self.app.catalogs[folder] = found
        # Read after the window was closed
        if folder != self.draft.folder or not self.is_drawn:
            return
        self.is_reading = False
        self.show_agents()
        self.list_suggestions(keep=True)

    @property
    def catalog(self) -> Catalog:
        return self.app.catalogs.get(self.draft.folder, Catalog())

    def show_agents(self) -> None:
        self.query_one("#new-agent").offer(("", *(a.name for a in self.catalog.agents)))

    @on(TextArea.Changed, "#new-prompt")
    def text_changed(self) -> None:
        if not self.is_drawn:
            return
        self.warning = ""
        self.draw_keys()
        self.list_suggestions()

    @on(TextArea.SelectionChanged, "#new-prompt")
    def cursor_moved(self) -> None:
        if self.is_drawn:
            self.list_suggestions()

    def list_suggestions(self, keep: bool = False) -> None:
        """Always for the text as it is now, whatever message led here."""
        prompt = self.query_one("#new-prompt")
        row, column = prompt.cursor_location
        token = token_at(prompt.document.get_line(row), column) if self.focused is prompt and prompt.selection.is_empty else None
        if token and replace(self.draft, prompt=prompt.text).command is not None:
            # A path in a command, not a skill
            token = None
        if token and self.closed_at == (row, token.start):
            token = None
        elif not token:
            self.closed_at = None
        if token == self.token and not keep:
            return
        found = complete.suggest(token, self.catalog, self.draft.folder, self.known) if token else []
        is_waiting = self.is_reading and not self.catalog.commands
        if token and not found and not is_waiting and len(token.text) > 1:
            # A path or a time such as "/2", not a command
            token = None
        self.token, self.suggestions = token, found
        self.suggestion_index = 0
        self.draw_menu()

    def draw_menu(self) -> None:
        box, text = self.query_one("#new-menu"), self.app.text
        box.display = self.menu_open
        if self.menu_open:
            # Names in one column, so that the descriptions can be compared
            wide = min(40, max((Text(s.label).cell_len for s in self.suggestions), default=0))
            lines = [(set_cell_size(s.label, wide) if Text(s.label).cell_len <= wide else s.label,
                      text("new.runs_here", path=s.about) if s.kind == Kind.FOLDER else s.about) for s in self.suggestions]
            self.draw_list(box, lines, self.suggestion_index)
            if not lines:
                box.add_option(styled(f"  {text('new.reading' if self.is_reading else 'new.no_match')}", self.app.palette.muted))
        self.draw_keys()

    def close_menu(self) -> None:
        self.token, self.suggestions = None, []
        self.draw_menu()

    def choose_suggestion(self, step: int) -> None:
        self.list_suggestions()
        if self.suggestions:
            self.suggestion_index = (self.suggestion_index + step) % len(self.suggestions)
            self.draw_menu()

    def take_suggestion(self, is_enter: bool = False) -> bool:
        """False leaves the key to the prompt."""
        self.list_suggestions()
        if not self.token or not self.suggestions:
            return False
        prompt, chosen = self.query_one("#new-prompt"), self.suggestions[self.suggestion_index]
        row, column = prompt.cursor_location
        start = (row, self.token.start)
        if is_enter and self.token.text == chosen.label and (chosen.kind == Kind.COMMAND and start == (0, 0) or chosen.kind == Kind.FILE):
            # Typed in full already
            return False
        if chosen.kind == Kind.COMMAND:
            # Claude Code only runs a command at the very beginning
            prompt.replace("", start, (row, column))
            rest = prompt.text.lstrip()
            prompt.text = f"{chosen.label} {rest}"
            prompt.move_cursor(prompt.document.end)
        elif chosen.kind == Kind.FILE:
            is_folder = chosen.value.endswith("/")
            prompt.replace(chosen.label + ("" if is_folder else " "), start, (row, column))
            prompt.move_cursor((row, start[1] + len(chosen.label) + (not is_folder)))
        else:
            prompt.replace("", start, (row, column))
            prompt.move_cursor(start)
            if chosen.kind == Kind.FOLDER:
                self.set_folder(chosen.value)
            else:
                agents = self.query_one("#new-agent")
                agents.pick(agents.values.index(chosen.value))
        self.token = None
        self.list_suggestions(keep=True)
        return True

    @on(OptionList.OptionSelected, "#new-menu")
    def suggestion_clicked(self, event: OptionList.OptionSelected) -> None:
        if self.suggestions:
            self.suggestion_index = event.option_index
            self.take_suggestion()

    # ---- the end ----

    def read(self) -> None:
        self.draft.prompt = self.query_one("#new-prompt").text
        self.draft.model = self.query_one("#new-model").value
        self.draft.permission = self.query_one("#new-permission").value
        self.draft.agent = self.query_one("#new-agent").value

    @on(Prompt.Submitted)
    def action_start(self) -> None:
        self.read()
        if not self.take_folder() or not full_path(short_path(self.draft.folder)):
            self.set_focus(self.query_one("#new-folder"))
            self.warn("new.no_folder")
        elif not self.draft.prompt.strip() or self.draft.command == "":
            self.set_focus(self.query_one("#new-prompt"))
            self.warn("new.empty")
        else:
            self.dismiss(True)

    def action_close(self) -> None:
        """Closes a list first, then the window."""
        if self.menu_open:
            row, _ = self.query_one("#new-prompt").cursor_location
            self.closed_at = (row, self.token.start)
            self.close_menu()
        elif self.folders_open:
            self.set_folder(self.draft.folder)
        else:
            self.close_window()

    def close_window(self) -> None:
        self.read()
        self.dismiss(False)
