"""The animal and its effects at the top left."""
from datetime import date

from . import effects, zodiac
from .claude import Session, Status
from .windows import EffectPicker

# In a lower window the list needs the rows more than the animal does
ANIMAL_MIN_HEIGHT = 32
# The effects are wider than the animal alone; the counts stand beside them
EFFECT_MIN_WIDTH = 100
# From here on the messenger comes instead of the animal
LONG_WAIT_SECONDS = 3600
# What a session looks like after its question was answered
ANSWERED = (Status.WORKING, Status.DONE, Status.FAILED)


class Stage:
    """Part of the app: the effect that follows the sessions."""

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
