"""The animal and its effects at the top left."""
import time
from datetime import date

from rich.text import Text

from . import clips, effects, film, zodiac
from .claude import Status
from .windows import EffectPicker

# In a lower window the list needs the rows more than the animal does
ANIMAL_MIN_HEIGHT = 32
# The effects are wider than the animal alone; the counts stand beside them
EFFECT_MIN_WIDTH = 100
# Of those that were drawn beforehand
CLIP_LINES = 4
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
            if self.draw_picture():
                # The characters would shine through
                width = clips.PICTURES[self.player.story.shown[0]]
                picture = Text("\n".join([" " * width] * effects.HEIGHT))
        else:
            width = zodiac.WIDTH
            step = int(time.monotonic() / effects.FRAME_SECONDS)
            picture = zodiac.draw(self.animal, self.player.mood, step, self.palette.background, self.palette.wait)
            self.clear_picture()
        # Many steps look like the one before
        if picture != self.stage_shown:
            self.stage_shown = picture
            self.part("#animal").update(picture)
            self.part("#animal").styles.width = width + 1

    def draw_picture(self) -> bool:
        """Puts the frame up as a picture. False if this one is not, or a window lies over it: a picture would cover that."""
        shown = self.player.story.shown if self.player.story else ("", 0)
        if not (self.pictures and self.state.pictures) or shown[0] not in clips.PICTURES or len(self.screen_stack) > 1:
            self.clear_picture()
            return False
        place = (1, 0, clips.PICTURES[shown[0]], CLIP_LINES)
        if (shown, place) != self.picture_shown:
            is_moved = not self.picture_shown or self.picture_shown[1] != place
            png = clips.png(*shown, self.palette.footage)
            self.picture_turn += 1
            self.write_to_terminal(film.show(png, self.picture_turn, place, is_moved, film.STAGE_NUMBERS))
            self.picture_shown = shown, place
        return True

    def clear_picture(self) -> None:
        if self.picture_shown:
            self.picture_shown = None
            self.write_to_terminal(film.clear(film.STAGE_NUMBERS))

    def play(self) -> None:
        now = time.monotonic()
        passed, self.stage_time = now - self.stage_time, now
        head = self.screen_stack[0].query("#head")
        if not (head and head.first().display and head.first().has_class("animal")):
            self.clear_picture()
            return
        # After a pause, such as a visit to another program, it goes on where it was
        changed = self.player.tick(min(passed, 0.5))
        covered = len(self.screen_stack) > 1
        if changed or covered != self.stage_covered or not self.has_stage:
            self.stage_covered = covered
            self.draw_stage()

    def action_choose_effect(self) -> None:
        if not self.config.animal:
            self.notify(self.text("animal.off"))
        elif not self.has_stage:
            self.notify(self.text("effect.no_room", n=ANIMAL_MIN_HEIGHT, columns=EFFECT_MIN_WIDTH))
        else:
            self.push_screen(EffectPicker(self.player.choice, self.animal, self.state.pictures), self.effect_chosen)

    def effect_chosen(self, chosen: tuple[str, str, bool] | None) -> None:
        if chosen:
            effect, animal, self.state.pictures = chosen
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
            choice = self.player.choice if self.player.choice in effects.WITH_ANIMAL else "off"
            self.push_screen(EffectPicker(choice, self.animal, self.state.pictures), self.effect_chosen)
        elif self.screen_stack[0].query_one("#head").has_class("animal"):
            self.state.animal = zodiac.NAMES[(zodiac.NAMES.index(self.animal) + 1) % len(zodiac.NAMES)]
            self.state.save()
            self.draw_stage()
        elif self.config.animal:
            self.notify(self.text("animal.no_room", n=ANIMAL_MIN_HEIGHT))
        else:
            self.notify(self.text("animal.off"))
