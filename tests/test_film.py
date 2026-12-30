"""The film shown while away, in the real program. A small one made here stands in for it."""
import base64
import fcntl
import json
import os
import re
import signal
import struct
import sys
import termios
import time
import unicodedata
import zlib

import pytest
from rich.cells import cell_len
from test_screen import COLUMNS, FOCUSED, LINES, Program

from munkin import asking, film

WIDE, HIGH, COUNT = 32, 18, 60
PAPER = (250, 247, 240)
PICTURE = re.compile(rb"\x1b_G([^;\x1b]*)(?:;([^\x1b]*))?\x1b\\")


def frame(number: int) -> bytes:
    """One dot that moves on paper."""
    return bytes(1 if at == number + 1 else 0 for at in range(WIDE * HIGH))


@pytest.fixture
def small(tmp_path):
    path = tmp_path / "small.film"
    film.save(path, WIDE, HIGH, 24, bytes((*PAPER, 40, 40, 40)), [frame(n) for n in range(COUNT)])
    return path


class Cinema(Program):
    """A terminal that shows pictures, or says that it does not. Keeps what it is told about them."""

    def __init__(self, home, path, answers: bool | None = True, env: dict[str, str] | None = None,
                 lines: int = LINES, pictures: bool = True) -> None:
        self.answers, self.orders, self.left = answers, [], b""
        code = f"import pathlib; from munkin import app, film; film.FILM = pathlib.Path({str(path)!r}); app.main()"
        # Blocks are what is shown unless pictures were chosen
        state = home / "munkin" / "state.json"
        state.parent.mkdir(exist_ok=True)
        self.state = state
        state.write_text(json.dumps({"pictures": True} if pictures else {}))
        super().__init__(home, command=[sys.executable, "-c", code], env=env, lines=lines)

    def close(self) -> None:
        self.process.kill()
        self.process.wait()
        os.close(self.master)

    def look(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            if not self.can_read(left):
                continue
            try:
                self.left += os.read(self.master, 1 << 20)
            except OSError:
                return
            if b"\x1b[c" in self.left and self.answers is not None:
                yes = b"\x1b_Gi=31;OK\x1b\\\x1b[6;20;10t" if self.answers and b"\x1b_Gi=31" in self.left else b""
                os.write(self.master, b"\x1b]11;rgb:f7f7/f8f8/f8f8\x1b\\" + yes + b"\x1b[?62c")
            self.orders += [(m[1].decode(), m[2]) for m in PICTURE.finditer(self.left)]
            rest = PICTURE.sub(b"", self.left)
            cut = rest.find(b"\x1b_G")
            self.left, rest = (rest[cut:], rest[:cut]) if cut >= 0 else (b"", rest)
            self.stream.feed(rest)

    def shown(self) -> list[str]:
        return [keys for keys, _ in self.orders if "a=T" in keys]

    def visible(self) -> set[str]:
        """Numbers of the pictures that were put up and not taken away."""
        found: set[str] = set()
        for keys, _ in self.orders:
            values = dict(part.split("=") for part in keys.split(",") if "=" in part)
            if values.get("a") == "T":
                found.add(values["i"])
            elif values.get("a") == "d":
                found.discard(values.get("i", ""))
        return found


def lists(program: Program) -> bool:
    return any("deploy" in row for row in program.screen.display)


@pytest.fixture
def cinema(fake, small):
    opened = []

    def start(answers: bool | None = True, **more) -> Cinema:
        opened.append(Cinema(fake.home, more.pop("path", small), answers, **more))
        opened[-1].until(lambda: lists(opened[-1]))
        return opened[-1]
    yield start
    for one in opened:
        one.close()


def test_the_film_covers_everything_and_goes_without_a_trace(cinema):
    one = cinema()
    assert not one.shown()
    one.press(b"l")
    one.until(lambda: len(one.shown()) > 12, 5)
    # 100 x 40 cells of 10 x 20 pixels, or whatever the size: in the middle and as large as fits
    keys = dict(part.split("=") for part in one.shown()[-1].split(","))
    assert int(keys["c"]) <= COLUMNS and int(keys["r"]) <= LINES and (int(keys["c"]) == COLUMNS or int(keys["r"]) >= LINES - 1)
    assert not "".join(one.screen.display).strip()
    assert {one.screen.buffer[y][x].bg for y in range(LINES) for x in range(COLUMNS)} == {"faf7f0"}
    assert len(one.visible()) == 1
    one.press(b"q")
    one.until(lambda: one.shows(FOCUSED, "deploy"), 3)
    one.look(0.3)
    assert not one.visible() and one.process.poll() is None


def number_shown(one: Cinema) -> int:
    """Which frame of the small film the last picture is."""
    png = base64.b64decode([data for keys, data in one.orders if "a=T" in keys][-1])
    at = png.index(b"IDAT")
    rows = zlib.decompress(png[at + 4:at + 4 + int.from_bytes(png[at - 4:at], "big")])
    return b"".join(rows[y * (WIDE + 1) + 1:(y + 1) * (WIDE + 1)] for y in range(HIGH)).index(1) - 1


def test_the_film_keeps_its_speed(cinema):
    """A slow computer leaves frames out, but the film goes on by the clock."""
    one = cinema()
    one.press(b"l")
    one.until(one.shown, 5)
    began, first, before = time.monotonic(), number_shown(one), len(one.shown())
    one.look(2)
    due = (time.monotonic() - began) * 24
    assert abs(number_shown(one) - first - due) < 10
    assert 10 < len(one.shown()) - before <= due + 3


def test_another_window_size_moves_the_film(cinema):
    one = cinema()
    one.press(b"l")
    one.until(lambda: len(one.shown()) > 3, 5)
    one.screen.resize(30, 80)
    fcntl.ioctl(one.master, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 80, 0, 0))
    os.kill(one.process.pid, signal.SIGWINCH)
    one.until(lambda: "c=80" in one.shown()[-1], 3)
    one.look(0.3)
    assert len(one.visible()) == 1


@pytest.mark.parametrize("more", [{"answers": False}, {"answers": None}, {"env": {"TMUX": "x"}}, {"path": "/no/such.film"},
                                  {"pictures": False}, {"pictures": False, "env": {"TERM_PROGRAM": "ghostty"}}])
def test_without_pictures_the_film_is_in_blocks(cinema, more):
    began = time.monotonic()
    one = cinema(**more)
    assert time.monotonic() - began < 6
    one.press(b"l")
    one.until(lambda: not lists(one), 3)
    colours = lambda: {cell.bg for row in one.screen.buffer.values() for cell in row.values()}  # noqa: E731
    one.until(lambda: {"faf7f0", "84a3be"} <= colours(), 3)
    before = one.screen.display[:], [[c.fg for c in one.screen.buffer[y].values()] for y in range(LINES)]
    one.until(lambda: before[1] != [[c.fg for c in one.screen.buffer[y].values()] for y in range(LINES)], 3)
    assert not one.shown() and not any(char.isalnum() for char in "".join(one.screen.display))
    one.press(b"x")
    one.until(lambda: lists(one), 3)


def test_no_picture_is_left_when_the_program_ends(cinema):
    one = cinema()
    one.press(b"l")
    one.until(lambda: len(one.shown()) > 3, 5)
    os.kill(one.process.pid, signal.SIGTERM)
    one.look(1)
    assert not one.visible()


def test_frames_come_back_as_they_were(small):
    found = film.Film(small)
    assert (found.width, found.height, found.fps, found.count, found.paper) == (WIDE, HIGH, 24, COUNT, "#faf7f0")
    for number in (0, 23, 24, 59, 3):
        png = found.png(number)
        assert png.startswith(b"\x89PNG")
        at = png.index(b"IDAT")
        length = int.from_bytes(png[at - 4:at], "big")
        rows = zlib.decompress(png[at + 4:at + 4 + length])
        assert b"".join(rows[y * (WIDE + 1) + 1:(y + 1) * (WIDE + 1)] for y in range(HIGH)) == frame(number)
    found.close()


@pytest.mark.parametrize("size, cell, place", [
    ((160, 50), (10, 20), (0, 2, 160, 45)), ((80, 50), (10, 20), (0, 14, 80, 22)), ((200, 30), (10, 20), (47, 0, 106, 30)),
])
def test_place_in_the_middle(size, cell, place):
    assert film.place(*size, cell, 1600, 900) == place


def test_answer_of_the_terminal():
    assert asking.read("\x1b_Gi=31;OK\x1b\\\x1b[6;34;16t\x1b[?62c") == asking.Pictures((16, 34))
    assert asking.read("\x1b_Gi=31;OK\x1b\\\x1b[?62c") == asking.Pictures(None)
    assert asking.read("\x1b_Gi=31;ENOTSUPPORTED\x1b\\\x1b[6;34;16t") is None
    assert asking.read("") is None


def test_the_logo_is_a_picture_and_makes_room_for_windows(tmp_path, fake):
    one = Cinema(fake.home, tmp_path / "none.film", lines=40)
    try:
        up = lambda: one.visible() & {str(number) for number in film.STAGE_NUMBERS}  # noqa: E731
        one.until(up)
        # Where the picture is, no characters shine through
        assert "c=30,r=4" in one.shown()[-1] and not "".join(row[:31] for row in one.screen.display[:5]).strip()
        one.until(lambda: "need you" in one.screen.display[2][31:50])
        before = len(one.shown())
        one.look(1)
        assert len(one.shown()) > before + 5 and len(up()) == 1
        # It would cover a window
        one.press(b"?")
        one.until(lambda: not up())
        one.press(b"\x1b")
        one.until(up)
        # The door is not a picture
        one.until(lambda: not up(), 9)
        one.press(b"q")
        one.until(lambda: one.process.poll() is not None, 5)
        assert not up()
    finally:
        one.close()


def test_choose_between_blocks_and_pictures(tmp_path, fake):
    one = Cinema(fake.home, tmp_path / "none.film", lines=40, pictures=False)
    try:
        one.until(lambda: "need you" in one.screen.display[2][29:50] and "▄" in one.screen.display[1])
        assert not one.shown()
        seen = lambda: "\n".join(one.screen.display)  # noqa: E731
        for keys, there in ((b"v\x1b", False), (b"v\r", True), (b"v\r", False)):
            one.press(b"e")
            one.until(lambda: "Effects and animals" in seen())
            one.press(b"\x1b[B" if there else b"")
            one.press(keys[:1])
            one.press(keys[1:])
            one.until(lambda: "Effects and animals" not in seen())
            one.until(lambda there=there: bool(one.visible()) == there)
            assert json.loads(one.state.read_text())["pictures"] == there if one.state.exists() and keys[1:] == b"\r" else True
    finally:
        one.close()


@pytest.mark.parametrize("high", [2, 3])
def test_every_block_version_is_whole(high):
    widths = sorted(int(path.stem.split("x")[0]) for path in film.BLOCKS.glob(f"*x{high}.film"))
    assert len(widths) == 6
    for wide in widths:
        path = film.BLOCKS / f"{wide}x{high}.film"
        small = film.Film(path)
        assert (small.width, small.fps, small.count, small.paper) == (wide * 2, 12, 641, "#faf7f0") and small.height % high == 0
        rows = small.rows(640)
        assert [len(row) for row in rows] == [small.width] * small.height
        # No more than two colours in a character
        assert all(len({*b"".join(row[x:x + 2] for row in rows[y:y + high])}) <= 2
                   for y in range(0, small.height, high) for x in range(0, small.width, 2))
        # What is chosen for a window fits into it
        assert film.blocks(wide, small.height // high, high) == path
        small.close()
    assert film.blocks(79, 60, high) is None and film.blocks(300, 20, high) is None


def test_the_sign_for_some_blocks():
    assert film.sign(bytes([5, 5, 5, 5])) == (" ", 5, 5) and film.sign(bytes([0, 1, 0, 1])) == ("▐", 1, 0)
    assert film.sign(bytes([0, 0, 0, 0, 0, 1])) == ("\U0001fb1e", 1, 0) and film.sign(bytes([0, 1, 0, 1, 0, 1])) == ("▐", 1, 0)
    # All of them differ, and each takes one column
    signs = [film.sign(bytes([0, *(mask >> at & 1 for at in range(5))]))[0] for mask in range(32)]
    assert len(set(signs)) == 32 and {cell_len(char) for char in signs} == {1}
    assert all("SEXTANT" in unicodedata.name(char) for char in signs if char not in " ▐")


def test_a_tiny_window_has_the_cat_and_the_mouse(cinema):
    one = cinema(pictures=False)
    one.screen.resize(18, 70)
    fcntl.ioctl(one.master, termios.TIOCSWINSZ, struct.pack("HHHH", 18, 70, 0, 0))
    os.kill(one.process.pid, signal.SIGWINCH)
    one.look(0.5)
    one.press(b"l")
    one.until(lambda: len("".join(one.screen.display).strip()) > 5 and not any(c.isalnum() for c in "".join(one.screen.display)), 4)
