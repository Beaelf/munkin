"""The film shown while away, in the real program. A small one made here stands in for it."""
import fcntl
import os
import re
import signal
import struct
import sys
import termios
import time

import pytest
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

    def __init__(self, home, path, answers: bool | None = True, env: dict[str, str] | None = None) -> None:
        self.answers, self.orders, self.left = answers, [], b""
        code = f"import pathlib; from munkin import app, film; film.FILM = pathlib.Path({str(path)!r}); app.main()"
        super().__init__(home, command=[sys.executable, "-c", code], env=env)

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


def test_the_film_keeps_its_speed(cinema):
    one = cinema()
    one.press(b"l")
    one.until(one.shown, 5)
    before = len(one.shown())
    one.look(2)
    assert 36 <= len(one.shown()) - before <= 50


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


@pytest.mark.parametrize("more", [{"answers": False}, {"answers": None}, {"env": {"TMUX": "x"}}, {"path": "/no/such.film"}])
def test_without_pictures_the_cat_and_the_mouse_are_there(cinema, more):
    began = time.monotonic()
    one = cinema(**more)
    assert time.monotonic() - began < 6
    one.press(b"l")
    one.until(lambda: not lists(one), 3)
    one.look(0.5)
    assert not one.shown()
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
    import zlib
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
