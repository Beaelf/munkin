"""The little animal at the top left. It shows at a glance whether something is waiting."""
from collections import Counter
from datetime import date
from enum import Enum, auto
from functools import cache

from rich.style import Style
from rich.text import Text

# One character shows 2 x 2 pixels. Lines of 10 are the left half, lines of 20 the whole picture.
# "#" is the body, "e" an eye: a hole that closes when it blinks
ART = {
    "rat": ({"#": "#8a97a3", "a": "#e39aa8"},
            ".####..... ##aa##.... ##aa###### .######### "
            "...##ee### ...####### ...######a ....######"),
    "ox": ({"#": "#a06a45", "a": "#dfb98a"},
            ".aa....... ..aa###### ########## ...##ee### "
            "...####### ...aaaaaaa ...aaa.aaa ...aaaaaaa"),
    "tiger": ({"#": "#e8893c", "a": "#5a3b22"},
            "..####.... .######.aa ..######aa ..######## "
            "..aa#ee### ..######## ..aa####aa ...#######"),
    "rabbit": ({"#": "#d98fa5", "a": "#f5cdd7"},
            "...####... ...#aa#... ...#aa#... ...####### "
            "..###ee### ..######## ..#######a ...#######"),
    "dragon": ({"#": "#2f9d6c", "a": "#dba63f"},
            ".aa.aa.... ..aaaa.... ...aa##### .######### "
            "...##ee### .######### aa.####.## ..aa######"),
    "snake": ({"#": "#7fa23c", "a": "#cf4b3f", "b": "#56752a"},
            "...#########........ ..####ee#####....... aa###########....... .....########....... "
            ".......#####......## ..###bb###bb####.### .####bb###bb###bb### ..###############..."),
    "horse": ({"#": "#b87542", "a": "#5f3b24"},
            ".........##aa....... .......######aa..... .....####ee##aaa.... ...###########aaa... "
            ".#############aaa... .######..######aaa.. ........########aa.. .......##########..."),
    "goat": ({"#": "#cbb79c", "a": "#6d584a"},
            "....###### .######### aa.##aaaaa aaaa#aeeaa "
            "aa..#aaaaa ..###aaaaa ..####aaaa ...#######"),
    "monkey": ({"#": "#94633f", "a": "#e3bb90"},
            "....###### ...####### ...##aaa## .###aaaaaa "
            "aa##aaeeaa .###aaaaaa ...#aaa... ...#######"),
    "rooster": ({"#": "#e3a93f", "a": "#d24a3e", "b": "#8a5426"},
            "....aa.aa........... ....aaaaaa.......... ....#######......... ...###ee###......##. "
            ".bb########.....###. ...aa##############. ......##########.... ........bb..bb......"),
    "dog": ({"#": "#d6a263", "a": "#7b5036", "b": "#e07a8a"},
            "....###### .aaa###### aaaa###### aaaa#ee### "
            "aaaa###### .aa#####aa ...####### ........bb"),
    "pig": ({"#": "#e895a5", "a": "#c2607a"},
            ".###...... .#####.... .######### .###ee#### "
            ".######### .####aaaaa .####aa.aa ..###aaaaa"),
}
NAMES = list(ART)
PICTURE_WIDTH = 20
# Upper left 1, upper right 2, lower left 4, lower right 8
QUADRANTS = " ▘▝▀▖▌▞▛▗▚▐▜▄▙▟█"
# Rows it is off the ground: two hops, then a rest
HOPS = (0, 1, 1, 0, 0, 1, 1, *[0] * 21)
# Characters it is moved to the right while running
STEPS = (0, 1, 2, 1)
BLINK_EVERY, BLINK_FRAMES = 28, 2
# The picture with room for a hop, a run and the "!"
WIDTH, HEIGHT = PICTURE_WIDTH // 2 + 4, 5

Cell = tuple[str, str, str]


class Mood(Enum):
    RESTING = auto()
    WORKING = auto()
    WAITING = auto()


def animal_of(day: date) -> str:
    """The animal of the calendar year."""
    return NAMES[(day.year - 4) % len(NAMES)]


def two_colours(four: list[str]) -> Cell:
    """Character, its colour, and the colour behind it. With an empty pixel only one colour is possible: the main one."""
    filled = Counter(c for c in four if c)
    if not filled:
        return " ", "", ""
    main = filled.most_common(1)[0][0]
    if "" in four or len(filled) == 1:
        return QUADRANTS[sum(1 << i for i, c in enumerate(four) if c)], main, ""
    return QUADRANTS[sum(1 << i for i, c in enumerate(four) if c == main)], main, filled.most_common(2)[1][0]


def without_gaps(four: list[str], above: list[str], below: list[str], background: str) -> Cell:
    """Many terminals leave a gap between the characters of two rows, but fill it with the colour behind them.

    So a full cell is drawn as background only, and any other cell the way round that looks best where it meets its neighbours.
    """
    if len(set(four)) == 1:
        return " ", "", four[0]
    glyph, front, back = two_colours(four)
    options = [(glyph, front, back)]
    if back or background:
        options.append((QUADRANTS[15 - QUADRANTS.index(glyph)], back or background, front))

    def cost(cell: Cell) -> int:
        total = 0
        for own, beside in ((four[0], above[0]), (four[1], above[1]), (four[2], below[0]), (four[3], below[1])):
            if cell[2] not in (own, beside):
                # A line outside the body is easier to see than one missing inside
                total += 3 if own == beside == "" else 2
        return total
    return min(options, key=cost)


@cache
def cells(name: str, is_blinking: bool, background: str) -> list[list[Cell]]:
    colours, drawn = ART[name]
    rows = [row if len(row) == PICTURE_WIDTH else row + row[::-1] for row in drawn.split()]
    pixels = [[colours.get("#" if p == "e" and is_blinking else p, "") for p in row] for row in rows]
    empty = [""] * PICTURE_WIDTH
    found = []
    for y in range(0, len(pixels), 2):
        above, below = pixels[y - 1] if y else empty, pixels[y + 2] if y + 2 < len(pixels) else empty
        found.append([without_gaps(pixels[y][x:x + 2] + pixels[y + 1][x:x + 2], above[x:x + 2], below[x:x + 2], background)
                      for x in range(0, PICTURE_WIDTH, 2)])
    return found


def draw(name: str, mood: Mood, frame: int, background: str, urgent: str) -> Text:
    is_blinking = mood == Mood.RESTING and frame % BLINK_EVERY < BLINK_FRAMES
    right = STEPS[frame % len(STEPS)] if mood == Mood.WORKING else 0
    hop = HOPS[frame % len(HOPS)] if mood == Mood.WAITING else 0
    lines = [Text(" " * right).append_text(Text.assemble(
        *((glyph, Style(color=front or None, bgcolor=back or None)) for glyph, front, back in row)))
        for row in cells(name, is_blinking, background)]
    if mood == Mood.WAITING:
        lines[0].append(" !", style=Style(color=urgent, bold=True))
    lines.insert(len(lines) if hop else 0, Text())
    return Text("\n", no_wrap=True).join(lines)
