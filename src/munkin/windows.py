"""The small windows at the bottom: questions, choices, keys."""
from collections.abc import Callable
from dataclasses import dataclass

from rich.style import Style
from rich.text import Text
from textual import events, on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Input, OptionList, Static

from . import clips, effects, zodiac
from .parts import MARKER, ON_CLICK, styled
from .progress import Leftover

# Rows drawn of a long list of choices
MAX_CHOICES = 50


class Dialog(ModalScreen[bool]):
    BINDINGS = [Binding("escape,question_mark,q", "close(False)"), Binding("enter", "close(True)")]

    def __init__(self, title: str, body: object, hint: str) -> None:
        super().__init__()
        self.title_text, self.body, self.hint = title, body, hint

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Static(styled(self.title_text, "bold"))
            yield Static(self.body, id="dialog-body")
            hint = Text()
            parts = self.hint.split("    ")
            for index, part in enumerate(parts):
                # "Enter confirm    Esc cancel", or only a way to close
                click = f"screen.close({index == 0 and len(parts) > 1})"
                hint.append(part, style=Style(color=self.app.palette.muted, meta={ON_CLICK: click})).append("    ")
            yield Static(hint)

    def on_click(self, event: events.Click) -> None:
        if event.widget is self:
            # Outside the box
            self.dismiss(False)

    def action_close(self, confirmed: bool) -> None:
        self.dismiss(confirmed)


@dataclass(frozen=True)
class Choice:
    label: str
    # What it stands for, such as the group to put the sessions into; empty takes them out
    name: str = ""
    hint: str = ""


class Picker(ModalScreen[Choice | None]):
    """One line to type into, and what can be done with it below."""
    BINDINGS = [Binding("escape", "close"), Binding("up", "move(-1)", priority=True), Binding("down", "move(1)", priority=True)]

    def __init__(self, title: str, value: str, choices: Callable[[str], list[Choice]], placeholder: str = "") -> None:
        super().__init__()
        self.title_text, self.value, self.choices, self.placeholder = title, value, choices, placeholder
        self.shown: list[Choice] = []

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Static(styled(self.title_text, "bold"))
            hint = self.placeholder or self.app.text("group.placeholder")
            yield Input(self.value, id="picker-line", select_on_focus=False, placeholder=hint)
            yield OptionList(id="picker-list")
            yield Static(styled(self.app.text("group.keys"), self.app.palette.muted))

    def on_mount(self) -> None:
        self.query_one("#picker-list").can_focus = False
        self.show_choices(self.value)

    def on_click(self, event: events.Click) -> None:
        if event.widget is self:
            self.dismiss(None)

    @on(Input.Changed)
    def typed(self, event: Input.Changed) -> None:
        self.show_choices(event.value)

    def show_choices(self, typed: str) -> None:
        self.shown = self.choices(" ".join(typed.split()))[:MAX_CHOICES]
        self.query_one(OptionList).clear_options()
        self.draw_choices(0)

    def draw_choices(self, chosen: int) -> None:
        # Drawn here, because the library's highlight does not follow our colours
        palette, box = self.app.palette, self.query_one(OptionList)
        box.clear_options()
        for index, choice in enumerate(self.shown):
            is_chosen = index == chosen
            line = styled(MARKER if is_chosen else " ", palette.accent).append(f" {choice.label}", style="bold" if is_chosen else "")
            box.add_option(line.append(f"   {choice.hint}", style=palette.muted))
        if self.shown:
            box.highlighted = chosen

    def action_move(self, step: int) -> None:
        if self.shown:
            self.draw_choices(((self.query_one(OptionList).highlighted or 0) + step) % len(self.shown))

    @on(Input.Submitted)
    def submitted(self) -> None:
        if self.shown:
            self.dismiss(self.shown[self.query_one(OptionList).highlighted or 0])

    @on(OptionList.OptionSelected)
    def clicked(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(self.shown[event.option_index])

    def action_close(self) -> None:
        self.dismiss(None)


class EffectPicker(ModalScreen[tuple[str, str, bool] | None]):
    """Every effect and animal, playing while you look for the one you want. Gives back both, and whether to use pictures."""
    BINDINGS = [
        Binding("escape,q", "close(False)"), Binding("enter", "close(True)"),
        Binding("up", "move(-1)"), Binding("down,e", "move(1)"), Binding("left", "move_animal(-1)"), Binding("right,p", "move_animal(1)"),
        Binding("v", "switch_pictures"),
    ]

    def __init__(self, choice: str, animal: str, pictures: bool) -> None:
        super().__init__()
        self.choice, self.animal, self.pictures = choice, animal, pictures
        self.player = effects.Player(choice)
        self.had_animal = False

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Static(styled(self.app.text("effect.title"), "bold"))
            with Horizontal(id="effects"):
                yield Static(id="effect-list")
                with Vertical():
                    yield Static(id="effect-preview")
                    yield Static(id="effect-when")
            yield Static(id="effect-animals")
            yield Static(id="effect-keys")

    def on_mount(self) -> None:
        self.draw_choices()
        self.play()
        self.set_interval(1 / clips.FPS, lambda: self.play(1 / clips.FPS))

    def on_click(self, event: events.Click) -> None:
        if event.widget is self:
            self.dismiss(None)

    def play(self, seconds: float = 0) -> None:
        # What follows the sessions does so here too
        self.player.follow(self.app.player.mood, self.app.player.waiting, set())
        self.player.tick(seconds)
        palette = self.app.palette
        self.query_one("#effect-preview", Static).update(self.player.draw(self.animal, self.app.nudge_words, palette))
        if self.has_animal != self.had_animal:
            # Following the sessions, it may come and go
            self.draw_choices()

    @property
    def has_animal(self) -> bool:
        return self.player.choice in effects.WITH_ANIMAL

    def draw_choices(self) -> None:
        palette, text, lines, names, hint = self.app.palette, self.app.text, [], Text(), Text()
        self.had_animal = self.has_animal
        for index, choice in enumerate(effects.CHOICES):
            is_chosen, name = choice == self.choice, text(f"effect.{choice or 'auto'}")
            line = styled(MARKER if is_chosen else " ", palette.accent)
            lines.append(line.append(f" {name}", style=Style(bold=is_chosen, meta={ON_CLICK: f"screen.pick({index})"})))
        self.query_one("#effect-list", Static).update(Text("\n").join(lines))
        self.query_one("#effect-when", Static).update(styled(text(f"effect.{self.choice or 'auto'}.when"), palette.muted))
        # Only where there is an animal to choose. The line stays, so that nothing moves
        for index, animal in enumerate(zodiac.NAMES if self.has_animal else ()):
            style = Style(color=palette.accent, bold=True, underline=True) if animal == self.animal else Style(color=palette.muted)
            names.append(text(f"animal.{animal}"), style=style + Style(meta={ON_CLICK: f"screen.pick_animal({index})"})).append("  ")
        self.query_one("#effect-animals", Static).update(names)
        look = "effect.pictures" if self.pictures else "effect.blocks"
        clicks = {"effect.keys": "", "effect.animal_keys": "", look: "screen.switch_pictures",
                  "effect.enter": "screen.close(True)", "effect.escape": "screen.close(False)"}
        for key, click in clicks.items():
            # Only a terminal that shows pictures has a choice
            if self.has_animal if key == "effect.animal_keys" else self.app.pictures or key != look:
                hint.append(text(key), style=Style(color=palette.muted, meta={ON_CLICK: click} if click else None)).append("    ")
        self.query_one("#effect-keys", Static).update(hint)

    def action_switch_pictures(self) -> None:
        self.pictures = not self.pictures
        self.draw_choices()

    def action_pick(self, index: int) -> None:
        if effects.CHOICES[index] != self.choice:
            self.choice = effects.CHOICES[index]
            self.player.choose(self.choice)
            self.draw_choices()
            self.play()

    def action_pick_animal(self, index: int) -> None:
        self.animal = zodiac.NAMES[index]
        self.draw_choices()
        self.play()

    def action_move(self, step: int) -> None:
        self.action_pick((effects.CHOICES.index(self.choice) + step) % len(effects.CHOICES))

    def action_move_animal(self, step: int) -> None:
        if self.has_animal:
            self.action_pick_animal((zodiac.NAMES.index(self.animal) + step) % len(zodiac.NAMES))

    def action_close(self, confirmed: bool) -> None:
        self.dismiss((self.choice, self.animal, self.pictures) if confirmed else None)


class ClearPicker(ModalScreen[list[str] | None]):
    """Sessions that may be cleared away, each with the reason. Gives back the ids of the ticked ones."""
    BINDINGS = [Binding("escape,c,q", "close(False)"), Binding("enter", "close(True)"), Binding("space", "tick"),
                Binding("up", "move(-1)"), Binding("down", "move(1)")]

    def __init__(self, found: list[Leftover]) -> None:
        super().__init__()
        self.found, self.at = found, 0
        self.ticked = {one.session.id for one in found if one.is_sure}

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Static(styled(self.app.text("clear.title", n=len(self.found)), "bold"))
            yield Static(styled(self.app.text("clear.kept"), self.app.palette.muted))
            with VerticalScroll(id="clear-scroll"):
                yield Static(id="clear-list")
            yield Static(id="clear-keys")

    def on_mount(self) -> None:
        self.query_one("#clear-scroll").can_focus = False
        self.draw_rows()

    def on_click(self, event: events.Click) -> None:
        if event.widget is self:
            self.dismiss(None)

    def draw_rows(self) -> None:
        palette, text, lines = self.app.palette, self.app.text, []
        for index, one in enumerate(self.found):
            is_ticked = one.session.id in self.ticked
            click = Style(meta={ON_CLICK: f"screen.tick({index})"})
            line = styled(MARKER if index == self.at else " ", palette.accent)
            line.append(" [x] " if is_ticked else " [ ] ", style=Style(color=palette.accent if is_ticked else palette.muted) + click)
            line.append(one.session.name, style=Style(bold=index == self.at) + click)
            line.append(f"   {text(one.reason, **one.values)}", style=Style(color=palette.muted) + click)
            line.no_wrap, line.overflow = True, "ellipsis"
            lines.append(line)
        # One line each, so that the row to scroll to is known
        self.query_one("#clear-list", Static).update(Text("\n", no_wrap=True, overflow="ellipsis").join(lines))
        hint = Text()
        for key, click in (("clear.move", ""), ("clear.tick", "screen.tick(-1)"), ("clear.enter", "screen.close(True)"),
                           ("clear.escape", "screen.close(False)")):
            hint.append(text(key, n=len(self.ticked)), style=Style(color=palette.muted, meta={ON_CLICK: click} if click else None))
            hint.append("    ")
        self.query_one("#clear-keys", Static).update(hint)

    def action_move(self, step: int) -> None:
        self.at = (self.at + step) % len(self.found)
        self.draw_rows()
        view = self.query_one("#clear-scroll", VerticalScroll)
        top, height = view.scroll_offset.y, view.size.height
        if not top <= self.at < top + height:
            view.scroll_to(y=self.at if self.at < top else self.at - height + 1, animate=False)

    def action_tick(self, index: int = -1) -> None:
        self.at = index if index >= 0 else self.at
        self.ticked ^= {self.found[self.at].session.id}
        self.draw_rows()

    def action_close(self, confirmed: bool) -> None:
        self.dismiss([one.session.id for one in self.found if one.session.id in self.ticked] if confirmed else None)
