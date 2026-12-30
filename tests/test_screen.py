"""Runs the real program in a pseudo-terminal, presses real keys and checks what is on screen."""
import fcntl
import json
import os
import pty
import select
import struct
import subprocess
import sys
import termios
import time

import pyte
import pytest

from munkin.app import HELP_KEYS
from munkin.i18n import EN
from munkin.theme import DARK, LIGHT

COLUMNS, LINES, LIST = 140, 30, 56
UP, DOWN, RIGHT, LEFT = b"\x1b[A", b"\x1b[B", b"\x1b[C", b"\x1b[D"
FOCUSED, ELSEWHERE = LIGHT.selected[1:], LIGHT.selected_elsewhere[1:]


class Screen(pyte.Screen):
    @property
    def display(self) -> list[str]:
        """The rows as text. Unlike pyte's own, it can be read while half of a wide character is overwritten."""
        return ["".join(self.buffer[y][x].data for x in range(self.columns)) for y in range(self.lines)]


class Program:
    def __init__(self, home, background: bytes = b"f7f7/f8f8/f8f8", lines: int = LINES,
                 command: list[str] | None = None, env: dict[str, str] | None = None) -> None:
        self.background = background
        self.screen = Screen(COLUMNS, lines)
        self.stream = pyte.ByteStream(self.screen)
        self.master, child = pty.openpty()
        fcntl.ioctl(child, termios.TIOCSWINSZ, struct.pack("HHHH", lines, COLUMNS, 0, 0))
        env = os.environ | {"TERM": "xterm-256color", "COLORTERM": "truecolor", "LANG": "en_US.UTF-8", "LC_ALL": "en_US.UTF-8",
                            "CLAUDE_CONFIG_DIR": str(home), "XDG_CONFIG_HOME": str(home), "XDG_STATE_HOME": str(home),
                            # A size left in the environment must not win over that of the window
                            "COLUMNS": "80", "LINES": "24"} | (env or {})
        self.process = subprocess.Popen(command or [sys.executable, "-m", "munkin.app"], stdin=child, stdout=child, stderr=child,
                                        env=env, start_new_session=True)
        os.close(child)

    def can_read(self, seconds: float) -> bool:
        return bool(select.select([self.master], [], [], seconds)[0])

    def look(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            if select.select([self.master], [], [], left)[0]:
                data = os.read(self.master, 65536)
                if b"\x1b]11;?" in data:
                    os.write(self.master, b"\x1b]11;rgb:" + self.background + b"\x1b\\\x1b[?62c")
                self.stream.feed(data)

    def until(self, check, seconds: float = 8):
        end = time.monotonic() + seconds
        while not (found := check()):
            assert time.monotonic() < end, "\n".join(self.screen.display)
            self.look(0.05)
        return found

    def press(self, key: bytes) -> None:
        os.write(self.master, key)

    def bars(self) -> list[tuple[str, str]]:
        """Rows of the list drawn as a solid bar: (colour, text)."""
        found = []
        for y in range(LINES):
            colours = {self.screen.buffer[y][x].bg for x in range(1, LIST - 2)}
            if len(colours) == 1 and colours != {"default"}:
                found.append((colours.pop(), self.screen.display[y][:LIST].strip()))
        return found

    def shows(self, colour: str, text: str) -> bool:
        """Exactly one bar, on the row with this text, and the right side is about the same thing."""
        bars = self.bars()
        title = self.screen.display[2][LIST:]
        return len(bars) == 1 and bars[0][0] == colour and text in bars[0][1] and text in title


@pytest.fixture
def program(fake):
    found = Program(fake.home)
    yield found
    found.process.kill()
    found.process.wait()
    os.close(found.master)


ROWS = ["ABC-101", "deploy", "develop", "test", "ABC-102 develop", "/work/site", "write docs"]


def test_the_selected_row_is_visible_at_every_step(program):
    program.until(lambda: program.shows(FOCUSED, "deploy"))
    program.press(UP)
    program.until(lambda: program.shows(FOCUSED, ROWS[0]))
    for key, rows in ((DOWN, ROWS[1:]), (UP, ROWS[-2::-1])):
        for row in rows:
            program.press(key)
            program.until(lambda row=row: program.shows(FOCUSED, row), 1)
    # Still there after the list refreshed on its own
    program.look(4)
    assert program.shows(FOCUSED, ROWS[0])


def test_the_bar_stays_and_changes_colour_when_the_keys_go_right(program):
    program.until(lambda: program.shows(FOCUSED, "deploy") and "aaa3" in program.screen.display[4])
    program.press(RIGHT)
    program.until(lambda: program.shows(ELSEWHERE, "deploy"), 1)
    program.press(LEFT)
    program.until(lambda: program.shows(FOCUSED, "deploy"), 1)
    program.press(DOWN)
    program.until(lambda: program.shows(FOCUSED, "develop"), 1)


def test_the_bar_stays_in_view_in_a_long_list(program, fake):
    for n in range(40):
        fake.add(f"ddd{n:02}", f"job {n:02}", "done")
    program.until(lambda: program.shows(FOCUSED, "deploy") and "45 sessions" in program.screen.display[0])
    for _ in range(3):
        program.press(DOWN)
    for n in range(40):
        program.press(DOWN)
        program.until(lambda n=n: program.shows(FOCUSED, f"job {n:02}"), 1)


def test_selecting_a_row_does_not_move_its_text(program, fake):
    fake.add("eee1", "中文名字的任务", "done")
    program.until(lambda: program.shows(FOCUSED, "deploy") and "中" in "".join(program.screen.display))

    def row() -> str:
        # Up to the line between the sides; wide characters make the string shorter than the screen
        return next(left for left in (line.split("│")[0] for line in program.screen.display) if "中" in left)
    before = row()
    for _ in range(4):
        program.press(DOWN)
    program.until(lambda: any("中" in text for _, text in program.bars()))
    # Only the marker is new
    assert row().replace("▌", " ") == before


MARKDOWN = "# Title\n\nUse `21001028` and [link](https://example.com).\n\n1. one\n2. two\n\n- dot\n\n> quote\n\n" \
           "| a | b |\n|---|---|\n| 1 | 2 |\n\n```python\nx = 1\n```\n\n---\n\nShip it?"


@pytest.mark.parametrize(("background", "palette"), [(b"f7f7/f8f8/f8f8", LIGHT), (b"1e1e/1e1e/1e1e", DARK)])
def test_every_colour_on_screen_is_from_the_palette(fake, background, palette):
    fake.add("fff1", "zz markdown", "done", text=MARKDOWN)
    program = Program(fake.home, background)
    try:
        program.until(lambda: any("deploy" in text for _, text in program.bars()))
        for row in (*ROWS[2:5], "zz markdown"):
            program.press(DOWN)
            program.until(lambda row=row: any(row in text for _, text in program.bars()), 1)
        program.until(lambda: "Ship it?" in "".join(program.screen.display))
        program.look(0.3)
        cells = [program.screen.buffer[y][x] for y in range(LINES) for x in range(COLUMNS)]
        ours = {c[1:] for c in (palette.wait, palette.urgent, palette.accent, palette.muted, palette.line)}
        strange = [(c.data, c.fg) for c in cells if c.data.strip() and c.fg not in ours | {"default"}]
        assert not strange
        assert {c.bg for c in cells} == {"default", palette.selected[1:]}
        assert not any(c.reverse for c in cells)
    finally:
        program.process.kill()
        program.process.wait()
        os.close(program.master)


def drag(program, start: tuple[int, int], end: tuple[int, int]) -> None:
    """Presses, moves and releases the mouse, as a terminal reports it; positions are (column, row) from 0."""
    (x1, y1), (x2, y2) = start, end
    program.press(f"\x1b[<0;{x1 + 1};{y1 + 1}M".encode())
    program.look(0.05)
    program.press(f"\x1b[<32;{x2 + 1};{y2 + 1}M".encode())
    program.look(0.2)


def release(program, at: tuple[int, int]) -> None:
    program.press(f"\x1b[<0;{at[0] + 1};{at[1] + 1}m".encode())


def place(program, text: str) -> tuple[int, int]:
    """Column and row of a text on the right side. Wide characters take two columns on screen but one in the string."""
    for y in range(LINES):
        cells = [program.screen.buffer[y][x].data for x in range(COLUMNS)]
        for x in range(LIST, COLUMNS):
            if cells[x] and "".join(cells[x:]).startswith(text):
                return x, y
    raise AssertionError(f"{text!r} is not on screen")


def test_drag_copies_from_a_message(program, fake):
    fake.add("eee9", "ABC-103 refund", "done", text="退货 `4035360863242195207` 还没成功。\n\nSecond line here.")
    program.until(lambda: program.shows(FOCUSED, "deploy"))
    for row in (*ROWS[2:5], "ABC-103"):
        program.press(DOWN)
        program.until(lambda row=row: program.shows(FOCUSED, row), 2)
    program.until(lambda: "Second line" in "".join(program.screen.display))
    x, y = place(program, "货")
    end = place(program, "line here")
    # Starts on the right half of a wide character
    drag(program, (x + 1, y), (end[0] + 3, end[1]))
    assert program.screen.buffer[y][x].bg == FOCUSED and program.screen.buffer[y][x - 1].bg == "default"
    release(program, (end[0] + 3, end[1]))
    program.until(lambda: fake.clipboard() == "货 4035360863242195207 还没成功。\n\nSecond line")
    program.until(lambda: "Copied" in "".join(program.screen.display))
    # The keys still go to the list, and moving on clears the selection
    program.press(UP)
    program.until(lambda: program.shows(FOCUSED, "ABC-102"), 1)
    program.press(DOWN)
    program.until(lambda: program.shows(FOCUSED, "ABC-103"), 1)
    assert all(program.screen.buffer[row][x].bg == "default" for row in range(LINES) for x in range(LIST, COLUMNS))

    x, y = place(program, "4035360863242195207")
    for _ in range(2):
        program.press(f"\x1b[<0;{x + 6};{y + 1}M".encode())
        release(program, (x + 5, y))
    program.until(lambda: fake.clipboard() == "4035360863242195207")


def live(program) -> bool:
    return "你好 aaa3" in "".join(program.screen.buffer[4][x].data for x in range(COLUMNS))


def click(program, at: tuple[int, int]) -> None:
    program.press(f"\x1b[<0;{at[0] + 1};{at[1] + 1}M".encode())
    release(program, at)


def test_the_app_selects_when_the_session_does_not_take_the_mouse(program, fake):
    (fake.home / "nomouse").touch()
    program.until(lambda: program.shows(FOCUSED, "deploy") and live(program))
    x, y = place(program, "你")
    drag(program, (x + 8, y), (x, y))
    release(program, (x, y))
    program.until(lambda: fake.clipboard() == "你好 aaa3")
    assert program.shows(FOCUSED, "deploy") and fake.typed("aaa3") == ""


def test_the_mouse_goes_to_the_session(program, fake):
    (fake.home / "draft").write_text("hello world")
    program.until(lambda: program.shows(FOCUSED, "deploy") and live(program) and "hello world" in "".join(program.screen.display))
    x, y = place(program, "world")
    left = place(program, "❯ hello")[0]
    # One click both enters the session and places the cursor in the draft
    click(program, (x, y))
    at = f"{x - left + 1};{y - place(program, 'red')[1] + 1}"
    program.until(lambda: fake.typed("aaa3") == f"\x1b[<0;{at}M\x1b[<0;{at}m")
    program.until(lambda: program.shows(ELSEWHERE, "deploy"), 1)
    # Past the edge counts as the edge
    drag(program, (x, y), (LIST - 20, y))
    release(program, (LIST - 20, y))
    row = at.split(";")[1]
    program.until(lambda: fake.typed("aaa3").endswith(f"\x1b[<0;{at}M\x1b[<32;1;{row}M\x1b[<0;1;{row}m"))


def test_the_first_click_never_picks_an_option(program, fake):
    (fake.home / "dialog").touch()
    program.until(lambda: program.shows(FOCUSED, "deploy") and any("one" in line[LIST:] for line in program.screen.display))
    at = place(program, "one")
    click(program, at)
    program.until(lambda: program.shows(ELSEWHERE, "deploy"), 1)
    program.look(0.3)
    assert fake.typed("aaa3") == ""
    click(program, at)
    program.until(lambda: fake.typed("aaa3").count("\x1b[<0;") == 2)


def test_clicks_on_the_list(program, fake):
    program.until(lambda: program.shows(FOCUSED, "deploy"))
    row = next(y for y in range(LINES) if "ABC-102 develop" in program.screen.display[y])
    click(program, (12, row))
    program.until(lambda: program.shows(FOCUSED, "ABC-102"), 1)
    program.look(0.7)
    # Looking at a stopped session does not start it
    assert ["attach", "bbb1"] not in fake.calls("attach")
    click(program, (12, row))
    click(program, (12, row))
    program.until(lambda: ["attach", "bbb1"] in fake.calls("attach"))
    program.until(lambda: program.shows(ELSEWHERE, "ABC-102"), 1)


def test_key_hints_can_be_clicked(program, fake):
    program.until(lambda: program.shows(FOCUSED, "deploy"))

    def hint(text: str) -> tuple[int, int]:
        y = program.until(lambda: next((y for y in range(LINES) if text in program.screen.display[y]), None), 3)
        return program.screen.display[y].index(text), y
    click(program, hint("all keys"))
    program.until(lambda: "Esc: close" in "".join(program.screen.display))
    click(program, hint("Esc"))
    program.until(lambda: "Ctrl+Z" not in "".join(program.screen.display))
    program.look(0.5)
    click(program, hint("→ open"))
    program.until(lambda: program.shows(ELSEWHERE, "deploy"), 1)
    click(program, hint("Ctrl+Z"))
    program.until(lambda: program.shows(FOCUSED, "deploy"), 1)


def test_dragging_past_the_edge_scrolls_and_keeps_selecting(program, fake):
    fake.add("eee9", "ABC-103 long", "done", text="\n\n".join(f"line {n}" for n in range(40)))
    program.until(lambda: program.shows(FOCUSED, "deploy"))
    for row in (*ROWS[2:5], "ABC-103"):
        program.press(DOWN)
        program.until(lambda row=row: program.shows(FOCUSED, row), 2)
    program.until(lambda: "line 39" in "".join(program.screen.display))
    x, y = place(program, "line 39")
    drag(program, (x + 6, y), (x, 0))
    program.until(lambda: "line 0 " in "".join(program.screen.display))
    release(program, (x, 0))
    program.until(fake.clipboard)
    assert fake.clipboard().split("\n\n")[-38:] == [f"line {n}" for n in range(2, 40)]


def test_a_long_message_starts_at_its_end_and_scrolls(program, fake):
    fake.add("aab0", "ABC-101 a long", "done", text="\n\n".join(f"line {n}" for n in range(40)))
    program.until(lambda: "a long" in "".join(program.screen.display))
    program.press(UP)
    # From a live session, whose view covers the message
    program.until(lambda: live(program) or "line 39" in "".join(program.screen.display))
    row = next(y for y in range(LINES) if "a long" in program.screen.display[y][:LIST])
    click(program, (14, row))
    program.until(lambda: "line 39" in "".join(program.screen.display))
    for _ in range(40):
        program.press(f"\x1b[<64;{LIST + 20};10M".encode())
    program.until(lambda: "line 0 " in "".join(program.screen.display))
    # A refresh of the list does not move it
    program.look(3.5)
    assert "line 0 " in "".join(program.screen.display)


def rows(program) -> list[str]:
    """The list without the ages, empty lines left out."""
    found = [program.screen.display[y][:LIST - 1].replace("▌", " ").strip() for y in range(2, LINES - 2)]
    return [" ".join(line.split()).replace(" 20816d", "") for line in found if line]


def until_rows(program, expected: list[str]) -> None:
    def names() -> list[str]:
        return [r.split("  ")[0] for r in rows(program)]
    program.until(lambda: len(names()) == len(expected) and all(e in n for e, n in zip(expected, names(), strict=True)))


BY_PATH = ["▾ /work/shop", "▾ ABC-101", "deploy", "develop", "test", "ABC-102 develop", "▾ /work/site", "write docs"]


def test_fold_all_in_two_steps_and_back(program):
    program.until(lambda: program.shows(FOCUSED, "deploy"))
    until_rows(program, BY_PATH)
    program.press(b"z")
    until_rows(program, ["▾ /work/shop", "▸ ABC-101", "ABC-102 develop", "▾ /work/site", "write docs"])
    # The header of what was selected
    program.until(lambda: program.shows(FOCUSED, "ABC-101"), 1)
    program.press(b"z")
    until_rows(program, ["▸ /work/shop 2 need you", "▸ /work/site 1 need you"])
    program.until(lambda: program.shows(FOCUSED, "/work/shop"), 1)
    program.press(b"z")
    until_rows(program, BY_PATH)
    # One path alone
    program.press(b" ")
    until_rows(program, ["▸ /work/shop", *BY_PATH[6:]])
    # Finding what needs me opens it
    program.press(b"\t")
    until_rows(program, BY_PATH[:6] + ["▾ /work/site", "write docs"])


def test_grouping(program, fake):
    program.until(lambda: program.shows(FOCUSED, "deploy"))
    program.press(b"g")
    until_rows(program, ["▾ Needs you 2 sessions", "ABC-101 deploy", "abc-101 test", "▾ May need you", "write docs",
                         "▾ Working", "ABC-101 develop", "▾ Finished", "ABC-102 develop"])
    program.until(lambda: program.shows(FOCUSED, "deploy") and "by status" in program.screen.display[0], 1)
    # A session moves when its status changes, and stays selected
    fake.change("aaa3", state="working", waitingFor="", status="busy")
    until_rows(program, ["▾ Needs you 1 sessions", "abc-101 test", "▾ May", "write docs", "▾ Working 2",
                         "ABC-101 deploy", "ABC-101 develop", "▾ Fin", "ABC-102"])
    program.until(lambda: program.shows(FOCUSED, "ABC-101 deploy"), 1)
    # Ctrl+S, as in Claude's own view
    program.press(b"\x13")
    until_rows(program, ["▾ ABC-101", "deploy", "develop", "test", "▾ ABC-102", "develop", "▾ No group", "write docs"])
    x = program.screen.display[0].index("by group")
    click(program, (x, 0))
    program.until(lambda: "by project" in program.screen.display[0], 1)
    program.press(b"g")
    program.until(lambda: "by status" in program.screen.display[0], 1)
    # Remembered for the next run
    second = Program(fake.home)
    try:
        second.until(lambda: "by status" in second.screen.display[0])
    finally:
        second.process.kill()
        second.process.wait()
        os.close(second.master)


def test_full_screen(program, fake):
    program.until(lambda: program.shows(FOCUSED, "deploy") and live(program))

    def wide() -> bool:
        return program.screen.display[0].startswith(" ABC-101 deploy") and not program.bars()
    program.press(b"f")
    program.until(wide, 2)
    program.press(b"q")
    program.until(lambda: fake.typed("aaa3") == "q")
    # The list comes back next to it, the keys stay in the session
    program.press(b"\x1c")
    program.until(lambda: program.shows(ELSEWHERE, "deploy"), 2)
    program.press(b"\x1c")
    program.until(wide, 2)
    program.press(b"\x1a")
    program.until(lambda: program.shows(FOCUSED, "deploy"), 2)
    program.press(DOWN)
    program.until(lambda: program.shows(FOCUSED, "develop"), 1)
    assert fake.typed("aaa3") == "q"


def test_the_window_comes_back_when_a_full_screen_session_ends(program, fake):
    program.until(lambda: program.shows(FOCUSED, "deploy") and live(program))
    program.press(b"f")
    program.until(lambda: "ABC-101 deploy" in program.screen.display[0], 2)
    # The fake command ends on Ctrl+C
    program.press(b"\x03")
    program.until(lambda: any(colour == FOCUSED for colour, _ in program.bars()), 3)


def test_working_icon_moves(program):
    program.until(lambda: program.shows(FOCUSED, "deploy"))

    def icon(name: str) -> str:
        line = next(line for line in program.screen.display if name in line[:LIST])
        return line[:line.index(name)].strip(" ▌")
    seen, still = set(), set()
    for _ in range(25):
        program.look(0.06)
        seen.add(icon("develop  "))
        still.add(icon("test  "))
    assert len(seen) >= 4 and still == {"●"}


def test_ctrl_x_stops_then_deletes(program, fake):
    program.until(lambda: program.shows(FOCUSED, "deploy"))
    program.press(b"\x18")
    program.until(lambda: fake.calls("stop") == [["stop", "aaa3"]] and "again to take" in program.screen.display[-1], 2)
    program.press(b"\x18")
    program.until(lambda: fake.calls("rm") == [["rm", "aaa3"]], 2)
    # The next press is about another session, and starts over
    fake.items = [i for i in fake.items if i["id"] != "aaa3"]
    fake.save()
    program.until(lambda: program.shows(FOCUSED, "develop"), 6)
    program.press(b"\x18")
    program.until(lambda: fake.calls("stop")[1:] == [["stop", "aaa1"]], 2)
    assert len(fake.calls("rm")) == 1


@pytest.mark.parametrize("change", ["escape", "move", "wait"])
def test_ctrl_x_does_not_delete_after(program, fake, change):
    program.until(lambda: program.shows(FOCUSED, "deploy"))
    program.press(b"\x18")
    program.until(lambda: "again to take" in program.screen.display[-1], 2)
    if change == "escape":
        program.press(b"\x1b")
    elif change == "move":
        program.press(DOWN)
    program.until(lambda: "again to take" not in program.screen.display[-1], 3)
    program.press(b"\x18")
    program.until(lambda: len(fake.calls("stop")) == 2, 2)
    program.look(0.4)
    assert not fake.calls("rm")


def test_ctrl_x_when_stopping_moves_the_row_into_a_folded_section(program, fake):
    (fake.home / "stops").touch()
    program.until(lambda: program.shows(FOCUSED, "deploy"))
    program.press(b"g")
    program.until(lambda: "by status" in program.screen.display[0])
    y = next(y for y in range(LINES) if "Finished" in program.screen.display[y])
    click(program, (12, y))
    program.until(lambda: "▸ Finished" in "".join(program.screen.display), 1)
    y = next(y for y in range(LINES) if "ABC-101 deploy" in program.screen.display[y][:LIST])
    click(program, (12, y))
    program.until(lambda: program.shows(FOCUSED, "ABC-101 deploy"), 1)
    program.press(b"\x18")
    program.until(lambda: any("ABC-101 deploy" in text and "stopped" in text for _, text in program.bars()), 1.5)
    program.press(b"\x18")
    program.until(lambda: fake.calls("rm") == [["rm", "aaa3"]], 2)


def test_ctrl_x_on_a_header_deletes_the_group_after_confirmation(program, fake):
    program.until(lambda: program.shows(FOCUSED, "deploy"))
    program.press(UP)
    program.until(lambda: program.shows(FOCUSED, "ABC-101"), 1)
    # Twice is not a confirmation
    program.press(b"\x18")
    program.until(lambda: "Take all 3 sessions" in "".join(program.screen.display), 2)
    program.until(lambda: "3 of them are working or need you" in "".join(program.screen.display), 2)
    program.press(b"\x18")
    program.look(0.3)
    program.press(b"\x1b")
    program.until(lambda: program.shows(FOCUSED, "ABC-101"), 2)
    assert not fake.calls("rm") and not fake.calls("stop")
    program.press(b"\x18")
    program.until(lambda: "Take all 3 sessions" in "".join(program.screen.display), 2)
    program.press(b"\r")
    program.until(lambda: sorted(c[1] for c in fake.calls("rm")) == ["aaa1", "aaa2", "aaa3"], 4)


def test_a_header_lists_its_sessions_from_the_top(program, fake):
    for n in range(20):
        fake.add(f"zz{n:02}", f"ABC-900 job {n:02}", "done", text="\n\n".join("x" * 3 for _ in range(40)))
    program.until(lambda: program.shows(FOCUSED, "deploy") and "ABC-900" in "".join(program.screen.display))
    y = next(y for y in range(LINES) if "job 00" in program.screen.display[y][:LIST])
    # From a long message, which is shown at its end
    click(program, (14, y))
    program.until(lambda: program.shows(FOCUSED, "job 00"), 1)
    click(program, (14, y - 1))
    program.until(lambda: program.shows(FOCUSED, "ABC-900"), 1)
    program.until(lambda: "job 00" in program.screen.display[4][LIST:], 2)


def test_a_short_message_starts_at_the_top(program):
    program.until(lambda: program.shows(FOCUSED, "deploy"))
    for row in ROWS[2:5]:
        program.press(DOWN)
        program.until(lambda row=row: program.shows(FOCUSED, row), 1)
    program.until(lambda: "All good." in program.screen.display[4][LIST:], 2)


def test_help_fits_the_window(program):
    program.until(lambda: program.shows(FOCUSED, "deploy"))
    program.press(b"?")
    program.until(lambda: "Esc: close" in "".join(program.screen.display))
    shown = "\n".join(program.screen.display)
    assert "…" not in shown and all(EN[label] in shown for keys in HELP_KEYS.values() for _, label in keys)


def test_sort_by_status_inside_a_group(program, fake):
    program.until(lambda: program.shows(FOCUSED, "deploy"))
    program.press(b"t")
    until_rows(program, ["▾ /work/shop", "▾ ABC-101", "deploy", "test", "develop", *BY_PATH[5:]])
    program.until(lambda: program.shows(FOCUSED, "deploy") and "sorted by status" in program.screen.display[0], 1)
    # The selection follows its session when the order changes
    fake.change("aaa3", state="done", waitingFor="")
    until_rows(program, ["▾ /work/shop", "▾ ABC-101", "test", "develop", "deploy", *BY_PATH[5:]])
    program.until(lambda: program.shows(FOCUSED, "deploy"), 1)
    second = Program(fake.home)
    try:
        second.until(lambda: "sorted by status" in second.screen.display[0])
    finally:
        second.process.kill()
        second.process.wait()
        os.close(second.master)


def test_archive_and_undo(program, fake):
    program.until(lambda: program.shows(FOCUSED, "deploy"))
    for row in ("develop", "test", "ABC-102"):
        program.press(DOWN)
        program.until(lambda row=row: program.shows(FOCUSED, row), 1)
    without = [*BY_PATH[:5], *BY_PATH[6:], "▸ Archived 1"]
    program.press(b"a")
    until_rows(program, without)
    program.until(lambda: "4 sessions" in program.screen.display[0], 1)
    program.press(b"u")
    until_rows(program, BY_PATH)
    program.until(lambda: program.shows(FOCUSED, "ABC-102"), 1)
    program.press(b"a")
    until_rows(program, without)
    assert not fake.calls("rm") and not fake.calls("stop")
    # Still archived in the next run
    second = Program(fake.home)
    try:
        second.until(lambda: "Archived" in "".join(second.screen.display))
    finally:
        second.process.kill()
        second.process.wait()
        os.close(second.master)
    # Something new to say brings it back
    path = next((fake.home / "projects").rglob("*bbb1*.jsonl"))
    path.write_text(path.read_text().replace("m-bbb1", "m-new"))
    until_rows(program, BY_PATH)


def test_an_archived_session_keeps_working_and_returns_when_it_needs_me(program, fake):
    program.until(lambda: program.shows(FOCUSED, "deploy"))
    program.press(DOWN)
    program.until(lambda: program.shows(FOCUSED, "develop"), 1)
    program.press(b"a")
    until_rows(program, ["▾ /work/shop", "▾ ABC-101", "deploy", "test", *BY_PATH[5:], "▸ Archived 1"])
    assert not fake.calls("stop")
    fake.change("aaa1", state="blocked", status="waiting", waitingFor="input needed")
    until_rows(program, BY_PATH)


def test_archive_a_group_leaves_what_is_active_and_a_takes_out(program, fake):
    fake.add("aab0", "ABC-101 a done", "done")
    program.until(lambda: program.shows(FOCUSED, "deploy") and "a done" in "".join(program.screen.display))
    for row in ("a done", "ABC-101"):
        program.press(UP)
        program.until(lambda row=row: program.shows(FOCUSED, row), 1)
    program.press(b"a")
    until_rows(program, [*BY_PATH, "▸ Archived 1"])
    y = next(y for y in range(LINES) if "▸ Archived" in program.screen.display[y][:LIST])
    click(program, (12, y))
    until_rows(program, [*BY_PATH, "▾ Archived 1", "ABC-101 a done"])
    program.press(DOWN)
    program.until(lambda: program.shows(FOCUSED, "a done"), 1)
    program.press(b"a")
    until_rows(program, [*BY_PATH[:2], "a done", *BY_PATH[2:]])


def test_long_text_without_spaces_is_not_cut(program, fake):
    words = "".join(chr(0x4E00 + n) for n in range(300))
    fake.add("aab0", "ABC-101 a long", "done", text=f"{words}\n\n- {words}\n\n| a | b |\n|---|---|\n| x | {words} |")
    program.until(lambda: program.shows(FOCUSED, "deploy") and "a long" in "".join(program.screen.display))
    y = next(y for y in range(LINES) if "a long" in program.screen.display[y][:LIST])
    click(program, (12, y))
    program.until(lambda: program.shows(FOCUSED, "a long") and words[-1] in "".join(program.screen.display), 2)
    right = "".join(program.screen.buffer[y][x].data for y in range(2, LINES - 2) for x in range(LIST, COLUMNS))
    assert "…" not in right
    # Nor in the list of a group
    path = fake.home / "jobs" / "aab0"
    path.mkdir(parents=True)
    (path / "state.json").write_text(json.dumps({"detail": words}))
    program.press(UP)
    program.until(lambda: program.shows(FOCUSED, "ABC-101") and words[-1] in "".join(program.screen.display), 12)
    right = "".join(program.screen.buffer[y][x].data for y in range(2, LINES - 2) for x in range(LIST, COLUMNS))
    assert "…" not in right


def test_put_sessions_into_a_group(program, fake):
    fake.add("bbb2", "fix login bug", "done")
    fake.add("bbb3", "write login tests", "done")
    def text() -> str:
        return "".join(program.screen.display)

    def choose(row: str) -> None:
        y = next(y for y in range(LINES) if row in program.screen.display[y][:LIST])
        click(program, (14, y))
        # The title on the right has no arrow
        program.until(lambda: program.shows(FOCUSED, row.removeprefix("▾ ")), 2)
        program.look(0.6)
    program.until(lambda: program.shows(FOCUSED, "deploy") and "write login" in text())
    # A new group with one session has a header
    choose("fix login")
    program.press(b"v")
    program.until(lambda: "Put \"fix login bug\" into" in text(), 2)
    program.press("登录".encode())
    program.until(lambda: "New group \"登录\"" in text(), 2)
    program.press(b"\r")
    top = BY_PATH[:6]
    until_rows(program, [*top[:5], "▾ 登录", "fix login bug", "ABC-102 develop", "write login tests", *BY_PATH[6:]])
    program.until(lambda: program.shows(FOCUSED, "fix login"), 1)
    # The second one finds it in the list, below the ticket
    choose("write login")
    program.press(b"v")
    program.until(lambda: "登录   1 sessions" in text() and "ABC-101   3 sessions" in text(), 2)
    program.press(DOWN)
    program.press(DOWN)
    program.press(b"\r")
    grouped = [*top[:5], "▾ 登录", "fix login bug", "write login tests", "ABC-102 develop", *BY_PATH[6:]]
    until_rows(program, grouped)
    # Remembered
    second = Program(fake.home)
    try:
        second.until(lambda: "▾ 登录" in "".join(second.screen.display))
    finally:
        second.process.kill()
        second.process.wait()
        os.close(second.master)
    # Rename on the header
    program.press(UP)
    program.press(UP)
    program.until(lambda: program.shows(FOCUSED, "登录"), 1)
    program.press(b"v")
    program.until(lambda: "Rename or dissolve" in text(), 2)
    program.press(b" 2")
    program.until(lambda: "Rename \"登录\" to \"登录 2\"" in text(), 2)
    program.press(b"\r")
    until_rows(program, [*top[:5], "▾ 登录 2", *grouped[6:]])
    program.until(lambda: program.shows(FOCUSED, "登录 2"), 1)
    # The filter finds the name of the group
    program.press(b"/")
    program.until(lambda: "Filter" in text(), 2)
    program.look(0.2)
    program.press("登录".encode())
    program.until(lambda: "ABC-102" not in text() and "write login" in text(), 2)
    program.press(b"\x1b")
    program.until(lambda: "ABC-102" in text(), 2)
    # Take one out
    choose("fix login")
    program.press(b"v")
    program.until(lambda: "Take out of" in text(), 2)
    program.press(UP)
    program.press(b"\r")
    until_rows(program, [*top[:5], "▾ 登录 2", "write login tests", "ABC-102 develop", "fix login bug", *BY_PATH[6:]])


def test_a_group_from_names_keeps_its_name_and_takes_others_in(program, fake):
    program.until(lambda: program.shows(FOCUSED, "deploy"))
    program.press(UP)
    program.until(lambda: program.shows(FOCUSED, "ABC-101"), 1)
    program.press(b"v")
    program.until(lambda: "cannot be renamed" in "".join(program.screen.display), 2)
    for row in ("deploy", "develop", "test", "ABC-102"):
        program.press(DOWN)
        program.until(lambda row=row: program.shows(FOCUSED, row), 1)
    # Esc changes nothing
    program.press(b"v")
    program.until(lambda: "Put \"ABC-102" in "".join(program.screen.display), 2)
    program.press(b"\x1b")
    until_rows(program, BY_PATH)
    program.press(b"v")
    program.until(lambda: "Put \"ABC-102" in "".join(program.screen.display), 2)
    program.press(b"\r")
    until_rows(program, ["▾ /work/shop", "▾ ABC-101", "deploy", "develop", "test", "ABC-102 develop", "▾ /work/site", "write docs"])
    y = next(y for y in range(LINES) if "ABC-102" in program.screen.display[y][:LIST])
    # Inside the group, so further in
    assert program.screen.display[y].index("ABC-102") == program.screen.display[y - 1].index("test")


def test_a_new_session_joins_the_group(program, fake, tmp_path):
    work = tmp_path / "shop"
    work.mkdir()
    fake.items = []
    fake.add("bbb2", "fix login bug", "done", cwd=str(work))
    program.until(lambda: program.shows(FOCUSED, "fix login"))
    program.press(b"v")
    program.until(lambda: "Put \"fix login bug\" into" in "".join(program.screen.display), 2)
    program.press(b"Login")
    program.until(lambda: "New group" in "".join(program.screen.display), 2)
    program.press(b"\r")
    program.until(lambda: "▾ Login" in "".join(program.screen.display), 2)
    program.press(b"n")
    program.until(lambda: "Group \"Login\"" in "".join(program.screen.display), 2)
    program.press(b"check the texts")
    program.look(0.2)
    program.press(b"\r")
    program.until(lambda: len(rows(program)) == 4, 5)
    assert "▾ Login 1 working" in rows(program)[1] and "check the texts" in rows(program)[2]


def test_dissolve_a_group_and_keep_its_sessions(program, fake):
    fake.add("bbb2", "fix login bug", "done")
    fake.add("bbb3", "write login tests", "done")
    # Put there before, one of them out of sight now
    state = fake.home / "munkin" / "state.json"
    state.parent.mkdir(exist_ok=True)
    state.write_text(json.dumps({"groups": {"bbb2": "Login", "bbb3": "Login"}, "archived": {"bbb3": "m-bbb3|"}}))
    second = Program(fake.home)
    try:
        def text() -> str:
            return "".join(second.screen.display)
        second.until(lambda: second.shows(FOCUSED, "deploy") and "▾ Login" in text())
        for row in ("develop", "test", "Login"):
            second.press(DOWN)
            second.until(lambda row=row: second.shows(FOCUSED, row), 2)
        # Enter alone changes nothing
        second.press(b"v")
        second.until(lambda: "Dissolve the group" in text(), 2)
        second.press(b"\r")
        second.until(lambda: "▾ Login" in text() and "Dissolve" not in text(), 2)
        second.press(b"v")
        second.until(lambda: "Dissolve the group" in text(), 2)
        second.press(DOWN)
        second.press(b"\r")
        until_rows(second, [*BY_PATH[:6], "fix login bug", *BY_PATH[6:], "▸ Archived 1"])
        second.until(lambda: second.shows(FOCUSED, "fix login"), 2)
        assert json.loads(state.read_text())["groups"] == {} and not fake.calls("rm") and not fake.calls("stop")
    finally:
        second.process.kill()
        second.process.wait()
        os.close(second.master)


def test_grouping_and_sorting_are_offered_on_a_session(program):
    program.until(lambda: program.shows(FOCUSED, "deploy"))
    program.press(b"\x1b")
    program.press(DOWN)
    program.until(lambda: program.shows(FOCUSED, "develop"), 2)
    program.press(DOWN)
    program.press(DOWN)
    program.until(lambda: program.shows(FOCUSED, "ABC-102"), 2)
    # All in one line, the last one included
    line = next(line for line in program.screen.display if "group by" in line)
    assert "t sort" in line and "? all keys" in line


def stage_colours(program) -> set[str]:
    return {colour for y in range(5) for x in range(50) for colour in (program.screen.buffer[y][x].fg, program.screen.buffer[y][x].bg)}


def stage_text(program) -> str:
    return "\n".join(program.screen.display[y][:50] for y in range(5))


@pytest.fixture
def tall(fake):
    """A window with room for the effects. Nothing has waited for long."""
    for item in fake.items:
        item["startedAt"] = time.time() * 1000
    fake.save()
    state = fake.home / "munkin" / "state.json"
    state.parent.mkdir(exist_ok=True)
    state.write_text(json.dumps({"animal": "tiger"}))
    found = Program(fake.home, lines=40)
    found.state = state
    yield found
    found.process.kill()
    found.process.wait()
    os.close(found.master)


TIGER, CODER, HORSE, PAPER = "e8893c", "4f7fa0", "8a5a3a", "f0dfb2"


def test_effects_follow_the_sessions(tall, fake):
    # Beside the counts, and only there
    tall.until(lambda: TIGER in stage_colours(tall) and "3 waiting for you" in stage_text(tall))
    # The counts make room a moment after the effect is there
    tall.until(lambda: "need you" in tall.screen.display[2][39:], 2)
    assert not any(TIGER in (c.fg, c.bg) for y in range(5, 40) for c in tall.screen.buffer[y].values())
    for short_id in ("aaa2", "aaa3"):
        fake.change(short_id, state="working", waitingFor="", status="busy")
    fake.change("ccc1", state="working")
    # The counts move up to whatever is showing
    tall.until(lambda: CODER in stage_colours(tall) and "working" in tall.screen.display[2][19:45])
    for item in fake.items:
        item.update(state="stopped", status="")
    fake.save()
    tall.until(lambda: TIGER in stage_colours(tall) and "z" in stage_text(tall))
    # A question that has waited for long, and then its answer
    fake.change("aaa3", state="blocked", startedAt=0)
    tall.until(lambda: HORSE in stage_colours(tall) and "?" in stage_text(tall), 12)
    fake.change("aaa3", state="working", startedAt=time.time() * 1000)
    tall.until(lambda: PAPER in stage_colours(tall), 12)


def test_deleted_name_falls_and_a_new_one_is_built(tall, fake):
    # The animal is there before the sessions are
    tall.until(lambda: "waiting for you" in stage_text(tall))
    fake.items = [i for i in fake.items if i["id"] != "bbb1"]
    fake.save()
    tall.until(lambda: "ABC-102 develop" in stage_text(tall).splitlines()[0])
    # All of it lies in the lowest rows
    tall.until(lambda: sorted("".join(stage_text(tall).splitlines()[2:]).replace(" ", "")) == sorted("ABC-102develop"))
    tall.until(lambda: json.loads(tall.state.read_text())["gone"] == [["ABC-102 develop", 0]])
    # Then it goes back to what it was
    tall.until(lambda: TIGER in stage_colours(tall), 12)
    fake.add("new9", "code plan", "working", startedAt=time.time() * 1000)
    tall.until(lambda: "code plan" in stage_text(tall).splitlines()[0], 14)
    tall.until(lambda: TIGER in stage_colours(tall), 12)


def sheet_colours(program) -> set[str]:
    """Colours in the window at the bottom."""
    cells = [program.screen.buffer[y][x] for y in range(22, 40) for x in range(28, 100)]
    return {colour for cell in cells for colour in (cell.fg, cell.bg)}


RABBIT = "d98fa5"


def test_choosing_an_effect(tall):
    tall.until(lambda: "waiting for you" in stage_text(tall))
    screen = lambda: "\n".join(tall.screen.display)  # noqa: E731
    saved = lambda: json.loads(tall.state.read_text())  # noqa: E731
    tall.press(b"e")
    # All at once, and the present one plays
    words = ("Effects and animals", "Typing", "Second-hand", "Only the animal", "rooster", "← → animal")
    tall.until(lambda: all(word in screen() for word in words))
    tall.until(lambda: TIGER in sheet_colours(tall))
    tall.press(RIGHT)
    tall.until(lambda: RABBIT in sheet_colours(tall) and TIGER not in sheet_colours(tall))
    # It plays there before it is chosen, and without an animal there is none to see or to choose
    tall.press(DOWN)
    tall.until(lambda: CODER in sheet_colours(tall) and "while a session is working" in screen())
    assert RABBIT not in sheet_colours(tall) and "rooster" not in screen() and "← → animal" not in screen()
    assert CODER not in stage_colours(tall) and "effect" not in saved()
    # Nothing changes without Enter
    tall.press(b"\x1b")
    tall.until(lambda: "Effects and animals" not in screen())
    assert CODER not in stage_colours(tall) and saved()["animal"] == "tiger"
    # A click on the stage opens it as well
    tall.press(b"\x1b[<0;6;4M\x1b[<0;6;4m")
    tall.until(lambda: "Effects and animals" in screen())
    tall.press(UP)
    tall.until(lambda: "Hops when" in screen())
    tall.press(RIGHT)
    tall.press(b"\r")
    tall.until(lambda: RABBIT in stage_colours(tall) and "need you" in tall.screen.display[2][15:35])
    assert (saved()["effect"], saved()["animal"]) == ("off", "rabbit")
    # The other key goes where the animals are, and names can be clicked
    tall.press(b"p")
    tall.until(lambda: "Effects and animals" in screen())
    for name in ("tiger", "Typing"):
        row = next(y for y, line in enumerate(tall.screen.display) if name in line)
        spot = f"{tall.screen.display[row].index(name) + 2};{row + 1}"
        tall.press(f"\x1b[<0;{spot}M\x1b[<0;{spot}m".encode())
        tall.until(lambda name=name: (CODER if name == "Typing" else TIGER) in sheet_colours(tall))
    tall.press(b"\r")
    tall.until(lambda: CODER in stage_colours(tall))
    assert (saved()["effect"], saved()["animal"]) == ("typing", "tiger")
    tall.press(b"p")
    tall.until(lambda: "Hops when" in screen() and "rooster" in screen())
    tall.press(b"\x1b")
    tall.until(lambda: "Effects and animals" not in screen())
    # The whole window goes to the session
    tall.press(b"f")
    tall.until(lambda: CODER not in stage_colours(tall))


def test_no_animal_in_a_low_window(program):
    program.until(lambda: "need you" in program.screen.display[0])
    program.press(b"p")
    program.until(lambda: "at least 32 rows" in "".join(program.screen.display))
    program.press(b"e")
    program.until(lambda: "Effects need a window" in "".join(program.screen.display))


def test_nothing_about_the_work_is_seen_while_away(program, fake):
    program.until(lambda: program.shows(FOCUSED, "deploy"))
    program.press(b"l")
    program.until(lambda: "ABC" not in "".join(program.screen.display) and "need" not in "".join(program.screen.display), 2)
    fake.change("bbb1", state="blocked", status="waiting", waitingFor="input needed", pid=8)
    program.look(1.5)
    seen = "".join(program.screen.display)
    assert not any(char.isalnum() for char in seen)
    assert not fake.notified()
    # The key only comes back; "q" would quit
    program.press(b"q")
    program.until(lambda: program.shows(FOCUSED, "deploy"), 2)
