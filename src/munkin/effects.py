"""The little stage at the top left. What plays there follows the sessions."""
import math
import random
from dataclasses import dataclass, field
from functools import cache

from rich.cells import cell_len
from rich.style import Style
from rich.text import Text

from . import zodiac
from .theme import Palette, is_light

# In characters. One character shows 2 x 2 pixels
WIDTH, HEIGHT = 48, zodiac.HEIGHT
PIXELS_WIDE, PIXELS_HIGH = WIDTH * 2, HEIGHT * 2
FRAME_SECONDS = 0.12

COLOURS = {
    "h": "#4a372b", "s": "#e9c09a", "k": "#3f3a36", "t": "#4f7fa0", "n": "#5d6873", "d": "#9a7450", "g": "#5f9e45", "p": "#7d9fd6",
    "b": "#8a5a3a", "r": "#b8433a", "y": "#d9a92f", "w": "#c9cdd1", "l": "#f0dfb2", "c": "#bcd3e2", "o": "#8f2f27",
}
# Hair, hats and trousers of the people, who stand right on the background
HAIR = "hk"
CODER = """...hhhhhhh....................... ..hhhhhhhhh...................... ..hhhssssss..........nnnnnnnnnnnn
..hhssskss...........n..........n ...sssssss...........n..........n ...tttttt............nnnnnnnnnnnn
..ttttttttt...............nn..... ..tttttttt...............nnnn.... ..tttttt....ddddddddddddddddddddd
..nnnnnn....d...................d""".split()
LINE_LENGTHS = (7, 4, 9, 5, 8, 3)

# The horse is drawn from the side, so it lies down to sleep. One letter is one character wide
SLEEPING_HORSE = """......#a................ .....##aa............... ...#####aa.............. ..#######aa.............
.###ee###aa..######..... #########aa###########.. #n#####.##############a. .##.....##############aa
........##############.a ......######..#######..a""".split()
NUDGE = (2, 0, 0, 2, 2, 0, 0, 2, 2, 2, 2, 2, 2, 2)

HORSE = "..............bb.... .............bbbbbb. b.bbbbbbbbbbbbb..bb. .bbbbbbbbbbbbb......".split()
LEGS = ("..bb..b...bb..b..... ..b...bb..b...bb....".split(), "...bb.b....bbb...... ...b..b....b.b......".split())
RIDER = "kkkkk. .ssss. rrrrr. rrrrrr".split()
KNEELING = "..kkkkk... ...ssss... ..rrrrr... ..rrrrrss. ..rrrkkkk.".split()
# That is you, on the throne
EMPEROR = """..kkkkkkkkkk.... ..y.y..kkk...yy. ....sssssk...yy. ....sssss....yy. ...yyyyyyyy.oyy.
..yyyyryyyyyooy. .ssyyyyyyyyyooy. ..yyyyyyyyyooooo oooooooooooooooo .oo..........oo.""".split()
# In the order it is written: the short stroke, then the long one down to the left
ANSWER = ["11...22", "11...22", ".11.22.", "..122..", "..22...", "222...."]
STROKES = sorted((ANSWER[y][x], y, -x) for y in range(6) for x in range(7) if ANSWER[y][x] != ".")
# The messenger waits in the snow for as long as it takes; the answer sends him home
SNOWED_IN, ANSWERED, GONE_HOME = (140, 160), 168, 268

LETTER_COLOURS = ("#2b7a8c", "#c4573a", "#c98a1b", "#6d8f35", "#8a63b8")
MAX_NAMES, NAME_WIDTH = len(LETTER_COLOURS), 24
SAMPLE_NAMES = ("fix login bug", "update readme", "retry test 4", "refactor cart", "split worker")
SAMPLE_NEW = "fix alerts"
PILE_ROWS = 3


def between(step: float, start: float, end: float) -> float:
    return min(1.0, max(0.0, (step - start) / (end - start)))


def ease(step: float, start: float, end: float) -> float:
    way = between(step, start, end)
    return way * way * (3 - 2 * way)


def flip(rows: list[str]) -> list[str]:
    return [row[::-1] for row in rows]


@cache
def visible(colour: str, background: str) -> str:
    """Dark hair and hats would disappear on a dark terminal."""
    def parts(c: str) -> list[int]:
        return [int(c[i:i + 2], 16) for i in (1, 3, 5)]
    if not background or is_light(*(p / 255 for p in parts(background))) or sum(parts(colour)) > 200:
        return colour
    return "#" + "".join(f"{round(p * 0.62 + 235 * 0.38):02x}" for p in parts(colour))


class Stage:
    def __init__(self, background: str) -> None:
        self.background = background
        self.pixels = [[""] * PIXELS_WIDE for _ in range(PIXELS_HIGH)]
        self.words: dict[tuple[int, int], tuple[str, Style]] = {}

    def dot(self, x: int, y: int, colour: str) -> None:
        if 0 <= x < PIXELS_WIDE and 0 <= y < PIXELS_HIGH:
            self.pixels[y][x] = colour

    def paint(self, rows: list[str], x: int, y: int, colours: dict[str, str] = COLOURS) -> None:
        for down, row in enumerate(rows):
            for right, pixel in enumerate(row):
                if pixel in colours:
                    self.dot(x + right, y + down, visible(colours[pixel], self.background) if pixel in HAIR else colours[pixel])

    def write(self, words: str, column: int, row: int, colour: str, bold: bool = False) -> None:
        for character in words:
            width = cell_len(character)
            if 0 <= row < HEIGHT and 0 <= column <= WIDTH - width:
                self.words[row, column] = character, Style(color=colour, bold=bold)
            column += width

    def draw(self, width: int = WIDTH) -> Text:
        lines, empty = [], [""] * PIXELS_WIDE
        for y in range(0, PIXELS_HIGH, 2):
            line, column = Text(), 0
            above, below = self.pixels[y - 1] if y else empty, self.pixels[y + 2] if y + 2 < PIXELS_HIGH else empty
            while column < width:
                x = column * 2
                if word := self.words.get((y // 2, column)):
                    behind = {self.pixels[y + down][x + right] for down in (0, 1) for right in (0, 1)}
                    line.append(word[0], word[1] + Style(bgcolor=behind.pop() or None if len(behind) == 1 else None))
                    column += cell_len(word[0])
                    continue
                four = self.pixels[y][x:x + 2] + self.pixels[y + 1][x:x + 2]
                glyph, front, back = zodiac.without_gaps(four, above[x:x + 2], below[x:x + 2], self.background)
                line.append(glyph, Style(color=front or None, bgcolor=back or None))
                column += 1
            lines.append(line)
        return Text("\n", no_wrap=True).join(lines)


def animal(stage: Stage, name: str, x: int, y: int, asleep: bool = False) -> None:
    colours, drawn = zodiac.ART[name]
    rows = [row if len(row) == zodiac.PICTURE_WIDTH else row + row[::-1] for row in drawn.split()]
    if asleep:
        colours = colours | {"e": "#3a2a22", "n": "#7d4c29"}
        if name == "horse":
            rows, y = ["".join(p * 2 for p in row) for row in SLEEPING_HORSE], 0
        else:
            rows = close_eyes(rows)
    stage.paint(rows, x, y, colours)


def close_eyes(rows: list[str]) -> list[str]:
    """A closed eye is a dark line, a little wider than the open one."""
    last = max(y for y, row in enumerate(rows) if "e" in row)
    line = list(rows[last])
    for x in [x for x, pixel in enumerate(line) if pixel == "e"]:
        side = x - 2 if x < zodiac.PICTURE_WIDTH // 2 else x + 2
        if line[side] != ".":
            line[side] = "e"
    return ["".join(line) if y == last else row.replace("e", "#") for y, row in enumerate(rows)]


# ---- a session works ----

def typing(stage: Stage, step: int) -> None:
    stage.paint(CODER, 2, 0)
    is_left = step % 4 < 2
    stage.paint(["ss.." if is_left else "..ss"], 13, 6)
    stage.paint(["tt" + ("..ss" if is_left else "ss..")], 11, 7)
    for line in range(2):
        length = LINE_LENGTHS[(step // 6 + line) % len(LINE_LENGTHS)]
        for right in range(min(length, step % 6 * 2) if line else length):
            stage.dot(24 + right, 3 + line, COLOURS["g" if right < 3 else "p"])


# ---- something waits for you ----

def nudge(stage: Stage, step: int, name: str, words: tuple[str, str], colour: str) -> None:
    animal(stage, name, 4, NUDGE[step % len(NUDGE)])
    said = words[step // len(NUDGE) % 2]
    line = "─" * (cell_len(said) + 2)
    stage.write(f"╭{line}╮", 14, 1, colour)
    stage.write(f"┤ {said} │", 14, 2, colour, True)
    stage.write(f"╰{line}╯", 14, 3, colour)


# ---- nothing to do ----

def nap(stage: Stage, step: int, name: str, colour: str) -> None:
    # The horse breathes out to the left
    is_horse = name == "horse"
    animal(stage, name, 18 if is_horse else 4, 2, asleep=True)
    for index, letter in enumerate("zzZ"):
        up = (step // 3 + index * 4) % 12
        if up < 9:
            drift = up // 2 + index
            stage.write(letter, 8 - drift if is_horse else 14 + drift, max(0, 3 - up // 3), colour, letter == "Z")


# ---- something has waited for long ----

def decree(stage: Stage, half: int, inked: int, sealed: bool) -> None:
    """The scroll opens from the middle over the whole stage."""
    middle = PIXELS_WIDE // 2
    for y in range(PIXELS_HIGH):
        for x in range(middle - half, middle + half):
            stage.dot(x, y, COLOURS["y" if y in (0, 9) else "l"])
        for side in (middle - half - 4, middle + half):
            for x in range(4):
                stage.dot(side + x, y, COLOURS["o" if y in (0, 1, 8, 9) else "y"])
    for _, y, x in STROKES[:max(0, inked)] if half >= 8 else ():
        stage.dot(middle - 6 - x * 2, 2 + y, COLOURS["k"])
        stage.dot(middle - 5 - x * 2, 2 + y, COLOURS["k"])
    if sealed and half >= 24:
        stage.paint(["rrrrrrrr"] * 4, middle + 16, 4, {"r": "#c0392b"})
        for row, letter in enumerate("准奏"):
            stage.write(letter, middle // 2 + 9, 2 + row, "#fdf3e0", True)


def audience(stage: Stage, step: int, clock: int, palette: Palette) -> None:
    """A messenger comes with a question, grows a beard, is snowed in, and gets his answer."""
    if step < 34:
        stage.paint(EMPEROR, 80, 0)
        stage.paint(HORSE + LEGS[step // 2 % 2], step * 2 - 22, 4)
        stage.paint(RIDER, step * 2 - 16, 2)
    elif step < ANSWERED:
        stage.paint(EMPEROR, 80, 0)
        is_sitting = step >= 62
        stage.paint(HORSE if is_sitting else HORSE + LEGS[0], 40, 6 if is_sitting else 4)
        stage.paint(KNEELING, 66, 5)
        if step >= 84:
            for down in range(1 + (step >= 96) + (step >= 110)):
                for right in range(3 - down // 2):
                    stage.dot(71 + right, 7 + down, COLOURS["w"] if step >= 100 else "#8b8580")
        if snow := between(step, 104, 138):
            for x in range(36, 80):
                for down in range(round(snow * (2.4 + math.sin(x / 5) * 0.8))):
                    stage.dot(x, 9 - down, COLOURS["c"])
            for index in range(9):
                stage.write("·*"[index % 2], (index * 11 + clock // 4) % 46, (index * 3 + clock // 3) % 5, "#8fb0c4")
            stage.paint(["ccccc"], 68, 4)
        stage.write("?", 35, 1 if clock % 16 < 13 else 0, palette.wait, True)
    elif step < 222:
        answered(stage, step, palette)
    else:
        x = 60 - round((step - 222) * 2.1)
        for back in range(4):
            for right in range(4 - back // 2):
                stage.dot(x + 22 + back * 6 + step % 3 + right, 9 - (step // 2 + back) % 2, palette.line)
        stage.paint(flip(HORSE + LEGS[step // 2 % 2]), x, 4)
        stage.paint(flip(RIDER), x + 8, 2)
        stage.paint(["www", "ww."], x + 8, 4)
        stage.paint(["yyyy", "yyyy"], x + 4, 2)


def answered(stage: Stage, step: int, palette: Palette) -> None:
    stage.paint(EMPEROR, 80, 0)
    is_up = step >= 171
    stage.paint(HORSE + LEGS[0] if is_up else HORSE, 40, 4 if is_up else 6)
    stage.paint(KNEELING, 66, 5)
    stage.paint(["www", "www", "ww."], 71, 7)
    fly = step - ANSWERED
    for index in range(26 if fly < 9 else 0):  # all the snow comes off at once
        angle, far = math.pi * (index + 0.5) / 26, fly * (1.6 + index * 7 % 5 / 3)
        x, y = round(58 + math.cos(angle) * far * 2.6), round(8 - math.sin(angle) * far + fly * fly / 7)
        stage.dot(x, y, COLOURS["c"])
        stage.dot(x + 1, y, COLOURS["c"])
    if step < 174:
        stage.write("!", 35, 1, palette.urgent, True)
    elif half := round(17 * (ease(step, 174, 182) - ease(step, 212, 219))) * 2:
        decree(stage, half, (step - 183) * 3, step >= 194)
    elif step >= 219:
        stage.paint(["llll", "llll"], 74, 6)


# ---- a session goes, another one comes ----

@dataclass
class Letter:
    sign: str
    colour: str
    # Of the name it came from
    name: int
    place: int
    column: int
    slot: int = 0


def shorten(name: str) -> str:
    """What fits on the stage, without signs that take no room."""
    found = ""
    for sign in " ".join(name.split()):
        if sign.isprintable() and cell_len(sign) and cell_len(found + sign) <= NAME_WIDTH:
            found += sign
    return found.strip()


def spell(name: str) -> list[tuple[str, int]]:
    """Every letter with its column, the whole name in the middle."""
    column, found = (WIDTH - cell_len(name)) // 2, []
    for sign in name:
        if sign != " ":
            found.append((sign, column))
        column += cell_len(sign)
    return found


@dataclass
class Letters:
    """Names of deleted sessions as a pile of letters; a new name takes what it needs from it."""
    names: list[tuple[str, int]]
    new: str = ""
    letters: list[Letter] = field(default_factory=list)

    def __post_init__(self) -> None:
        dice, heights = random.Random(5), [0] * WIDTH
        for index, (name, colour) in enumerate(self.names):
            for place, (sign, column) in enumerate(spell(name)):
                letter = Letter(sign, LETTER_COLOURS[colour % MAX_NAMES], index, place, column)
                # The lowest place nearby, a little higher in the middle
                near = range(max(1, column - 9), min(WIDTH - 2, column + 10))
                letter.slot = min(near, key=lambda c: heights[c] + abs(c - WIDTH / 2) / 12 + dice.random() * 0.9)
                self.land(letter, heights)
                self.letters.append(letter)
        # Which old letter each letter of the new name takes, from as many names as possible
        self.taken: dict[int, tuple[int, int]] = {}
        # Letters the pile does not have
        self.cast: list[tuple[str, int, int]] = []
        used: list[int] = []
        for turn, (sign, column) in enumerate(spell(self.new)):
            same = [i for i, item in enumerate(self.letters) if item.sign.lower() == sign.lower() and i not in self.taken]
            if same:
                best = min(same, key=lambda i: (used.count(self.letters[i].name), used[-1:] == [self.letters[i].name]))
                used.append(self.letters[best].name)
                self.letters[best].sign = sign
                self.taken[best] = (turn, column)
            else:
                self.cast.append((sign, turn, column))

    @staticmethod
    def land(letter: Letter, heights: list[int]) -> int:
        """Puts it on what is already there and returns its row."""
        columns = range(letter.slot, letter.slot + cell_len(letter.sign))
        height = max(heights[c] for c in columns)
        for c in columns:
            heights[c] = height + 1
        return HEIGHT - 1 - height

    def rows(self, taken: set[int]) -> dict[int, int]:
        """Rows of the letters still in the pile: what lay on a taken one has come down."""
        heights = [0] * WIDTH
        return {i: self.land(item, heights) for i, item in enumerate(self.letters) if i not in taken}

    def draw(self, stage: Stage, falling: int, picking: int, colour: str) -> None:
        """`falling`: steps since the first name appeared. `picking`: steps since the new one began, negative before."""
        taken = {i for i, (turn, _) in self.taken.items() if picking >= turn * 4}
        rows, all_rows = self.rows(taken), self.rows(set())
        for index, item in enumerate(self.letters):
            born = item.name * NAME_STEPS
            if falling < born:
                continue
            falls = born + 8 + item.place * 7 % 13
            way = between(falling, falls, falls + 5)
            column, row = round(item.column + (item.slot - item.column) * way), round(rows.get(index, 0) * way * way)
            bold = way < 1
            if index in taken:
                turn, target = self.taken[index]
                way, bold = ease(picking, turn * 4, turn * 4 + 7), True
                column, row = round(item.slot + (target - item.slot) * way), round(all_rows[index] * (1 - way))
            if row or bold:
                if way < 1 or index in taken or row >= HEIGHT - PILE_ROWS:
                    stage.write(item.sign, column, row, item.colour, bold)
        for sign, turn, column in self.cast:
            if picking >= turn * 4 + 7:
                stage.write(sign, column, 0, colour, True)

    @property
    def fallen(self) -> int:
        return len(self.names) * NAME_STEPS + 2

    @property
    def assembled(self) -> int:
        return len(spell(self.new)) * 4 + 7


# Steps from one falling name to the next
NAME_STEPS = 26
HOLD_STEPS = 30


# ---- what plays when ----

SCENES = ("typing", "nudge", "nap", "audience", "letters")
# In the order the key goes through them. Empty follows the sessions, "off" leaves only the animal
CHOICES = ("", *SCENES, "off")
WITH_ANIMAL = ("nudge", "nap", "off")


@dataclass
class Once:
    """Something that just happened and is shown one time."""
    scene: str
    start: int
    end: int
    letters: Letters | None = None


class Player:
    def __init__(self) -> None:
        self.choice = ""
        self.mood, self.long_waiting = zodiac.Mood.RESTING, frozenset()
        self.gone: list[tuple[str, int]] = []
        self.queue: list[Once] = []
        self.scene, self.step, self.clock = "", 0, 0
        self.sample: Letters | None = None

    def choose(self, choice: str) -> None:
        self.choice, self.step, self.sample = choice, 0, None
        self.queue.clear()

    def follow(self, mood: zodiac.Mood, long_waiting: frozenset[str], moved: set[str]) -> None:
        """`long_waiting`: sessions that have waited for long. `moved`: those where something happened lately."""
        if self.long_waiting & moved:
            self.add(Once("audience", ANSWERED, GONE_HOME))
        self.mood, self.long_waiting = mood, long_waiting

    def deleted(self, name: str) -> None:
        if name := shorten(name):
            colour = (self.gone[-1][1] + 1) % MAX_NAMES if self.gone else 0
            self.gone = [*self.gone, (name, colour)][-MAX_NAMES:]
            found = Letters(list(self.gone))
            self.add(Once("letters", (len(self.gone) - 1) * NAME_STEPS, found.fallen + HOLD_STEPS // 2, found))

    def created(self, name: str) -> None:
        # The first ones have no pile to take from
        if self.gone and (name := shorten(name)):
            found = Letters(list(self.gone), name)
            self.add(Once("letters", found.fallen, found.fallen + found.assembled + HOLD_STEPS, found))

    def add(self, once: Once) -> None:
        # Deleting a whole group shows the last few
        if not self.choice and len(self.queue) < MAX_NAMES:
            self.queue.append(once)

    @property
    def showing(self) -> str:
        if self.choice:
            return self.choice
        if self.queue:
            return self.queue[0].scene
        if self.long_waiting:
            return "audience"
        return {zodiac.Mood.WAITING: "nudge", zodiac.Mood.WORKING: "typing"}.get(self.mood, "nap")

    def tick(self) -> None:
        self.clock += 1
        self.step += 1
        if self.choice:
            return
        if self.queue and self.scene == "once":
            if self.step >= self.queue[0].end:
                self.queue.pop(0)
                self.scene = ""
        wanted = "once" if self.queue else self.showing
        if wanted != self.scene:
            self.scene, self.step = wanted, self.queue[0].start if self.queue else 0
        elif wanted == "audience" and self.step >= SNOWED_IN[1]:
            self.step = SNOWED_IN[0]

    def width(self, name: str, words: tuple[str, str]) -> int:
        """Columns that what is showing really uses, so that the text beside it is close. Stays the same while it plays."""
        nap_width = 33 if name == "horse" else 21
        return {"typing": 18, "nap": nap_width, "nudge": 18 + max(map(cell_len, words)), "off": zodiac.WIDTH}.get(self.showing, WIDTH)

    def draw(self, name: str, words: tuple[str, str], palette: Palette) -> Text:
        stage, showing = Stage(palette.background), self.showing
        if showing == "off":
            return zodiac.draw(name, self.mood, self.clock, palette.background, palette.wait)
        if showing == "typing":
            typing(stage, self.step)
        elif showing == "nudge":
            nudge(stage, self.step, name, words, palette.wait)
        elif showing == "nap":
            nap(stage, self.step, name, palette.accent)
        elif showing == "audience":
            audience(stage, self.step % GONE_HOME, self.clock, palette)
        else:
            self.draw_letters(stage, palette)
        return stage.draw(self.width(name, words))

    def draw_letters(self, stage: Stage, palette: Palette) -> None:
        if self.choice:
            # Chosen by hand: everything from the start, over and over
            if not self.sample:
                self.sample = Letters([(name, i) for i, name in enumerate(SAMPLE_NAMES)], SAMPLE_NEW)
            letters = self.sample
            step = self.step % (letters.fallen + letters.assembled + HOLD_STEPS)
        else:
            letters, step = self.queue[0].letters, max(self.step, self.queue[0].start)
        letters.draw(stage, step, step - letters.fallen, palette.accent)
