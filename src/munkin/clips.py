"""The four effects that were drawn beforehand, frame by frame, and which part of them fits what the sessions do. No interface.

`footage` holds their frames as coloured characters and, for two of them, also as pictures for terminals that show them.
"""
import gzip
import json
import zipfile
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from rich.text import Text

FOOTAGE = Path(__file__).with_name("footage")
FPS = 24
NAMES = ("logo", "bobber", "domino", "door")
# Columns of those that are pictures as well
PICTURES = {"logo": 30, "domino": 36}


@cache
def load(clip: str) -> dict:
    return json.loads(gzip.decompress((FOOTAGE / f"{clip}.json.gz").read_bytes()))


@cache
def drawn(clip: str, frame: int, theme: str, lines: int) -> Text:
    """Filled up with empty lines at the bottom."""
    found = load(clip)
    rows = [Text.from_ansi(row) for row in found[theme][frame]]
    return Text("\n").join([*rows, *[Text(" " * found["columns"])] * (lines - len(rows))])


@cache
def pictures(clip: str, theme: str) -> zipfile.ZipFile:
    return zipfile.ZipFile(FOOTAGE / f"{clip}-{theme}.zip")


def png(clip: str, frame: int, theme: str) -> bytes:
    return pictures(clip, theme).read(f"{frame:04}.png")


@dataclass(frozen=True)
class Part:
    clip: str
    first: int = 0
    # The one after the last; None for all of them
    end: int | None = None
    # Seconds that the first frame stays once all were shown
    rest: float = 0
    # Shows only every so many frames. What plays all day should not keep the computer busy
    every: int = 1

    @property
    def count(self) -> int:
        return (self.end or len(load(self.clip)["light"])) - self.first

    @property
    def length(self) -> int:
        """In frames."""
        return self.count + round(self.rest * FPS)

    def frame(self, at: int) -> int:
        at %= self.length
        return self.first + (at - at % self.every if at < self.count else 0)


CALM, BUSY = Part("bobber-rest", every=2), Part("bobber-work", every=2)
KNOCK, ARRIVE, OPEN = Part("door-knock", rest=2), Part("door-arrive"), Part("door-open")
# Up to where the tick has been seen
FALL = Part("domino", end=112)
LOGO = Part("logo")


class Story:
    """What plays: all of `choice`, over and over, or the part that fits what happens if it is empty."""

    def __init__(self, choice: str = "", greets: bool = False) -> None:
        self.choice = choice
        self.waits, self.works = False, False
        # Shown once, one after the other
        self.queue: list[Part] = []
        self.part, self.began, self.now = LOGO if greets and not choice else self.lasting, 0.0, 0.0

    @property
    def lasting(self) -> Part:
        """What goes on until something happens."""
        if self.choice:
            return Part(self.choice)
        return KNOCK if self.waits else BUSY if self.works else CALM

    def follow(self, waits: bool, works: bool, answered: bool) -> None:
        """`answered`: just now you answered something. `waits`: something still needs you."""
        self.waits, self.works = waits, works
        if answered and not self.choice:
            # Several answers in a row open the door once
            self.queue += [part for part in ([OPEN] if waits else [OPEN, FALL]) if part not in self.queue]

    def tick(self, seconds: float) -> bool:
        """Whether there is something else to see."""
        before = self.shown
        self.now += seconds
        if self.part in (CALM, BUSY, KNOCK) or self.at >= self.part.length:
            if self.queue:
                self.start(self.queue.pop(0))
            elif self.part != self.lasting:
                # They walk up to the door before they knock
                self.start(ARRIVE if self.lasting == KNOCK and self.part != ARRIVE else self.lasting)
        return self.shown != before

    def start(self, part: Part) -> None:
        self.part, self.began = part, self.now

    @property
    def at(self) -> int:
        # The sum of many small steps falls a little short
        return int((self.now - self.began) * FPS + 1e-6)

    @property
    def shown(self) -> tuple[str, int]:
        return self.part.clip, self.part.frame(self.at)

    @property
    def columns(self) -> int:
        return load(self.part.clip)["columns"]
