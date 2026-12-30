"""The window for a new session, in the real program with real keys."""
import json

import pytest
from test_screen import COLUMNS, DOWN, ELSEWHERE, FOCUSED, LEFT, LINES, LIST, RIGHT, UP, Program, click, program, rows  # noqa: F401

from munkin.new_session import Draft

LATER = 3


@pytest.fixture
def places(fake, tmp_path, monkeypatch):
    # Short paths, as in real life
    monkeypatch.setenv("HOME", str(tmp_path))
    for name in ("shop/src", "site", "new-place"):
        (tmp_path / name).mkdir(parents=True)
    fake.items = []
    fake.add("aaa1", "fix login", "done", cwd=str(tmp_path / "shop"))
    fake.add("bbb1", "write docs", "done", cwd=str(tmp_path / "site"))
    return tmp_path


@pytest.fixture
def window(places, program):  # noqa: F811
    program.until(lambda: program.shows(FOCUSED, "fix login"))
    program.press(b"n")
    # Down to its last line, which may be drawn later than its title
    program.until(lambda: "New session" in text(program) and any(line.strip().startswith("╰") for line in program.screen.display), LATER)
    return program


def text(program: Program) -> str:  # noqa: F811
    return "\n".join(program.screen.display)


def started(fake) -> list[str]:
    return fake.calls("--bg")[-1] if fake.calls("--bg") else []


def field(window, name: str) -> str:
    """What stands behind the name of a field."""
    return next((line.split(name)[1] for line in window.screen.display if name in line[:20]), "")


def to_folder(window) -> None:
    window.press(DOWN)
    window.until(lambda: "folders used before" in text(window), LATER)


def test_several_lines_and_every_field_with_the_arrow_keys(window, fake, places):
    # Every way to make a new line
    for part in (b"one", b"\x1b\r", b"two", b"\n", b"three\\", b"\r", b"four"):
        window.press(part)
        window.look(0.1)
    window.until(lambda: all(word in text(window) for word in ("one", "two", "three", "four")), LATER)
    assert not started(fake) and "three\\" not in text(window)
    # Up stays in the text, down leaves it at the last line
    window.press(UP)
    window.press(b"2")
    window.press(DOWN)
    window.press(DOWN)
    window.until(lambda: "folders used before" in text(window), LATER)
    window.press(DOWN)
    window.until(lambda: "▌default" in field(window, "Model"), LATER)
    window.press(RIGHT)
    window.press(RIGHT)
    window.until(lambda: "▌opus" in field(window, "Model"), LATER)
    window.press(DOWN)
    window.until(lambda: "▌default" in field(window, "Permissions"), LATER)
    window.press(LEFT)
    window.press(RIGHT)
    window.press(RIGHT)
    window.until(lambda: "▌plan only" in field(window, "Permissions"), LATER)
    window.press(DOWN)
    window.until(lambda: "▌default" in field(window, "Agent") and "tester" in field(window, "Agent"), LATER)
    window.press(LEFT)
    window.until(lambda: "▌tester" in field(window, "Agent"), LATER)
    # Nothing below the last field, and all the way up again
    for key in (DOWN, UP, UP, UP, UP):
        window.press(key)
        window.look(0.1)
    window.until(lambda: "Option+Enter" in text(window), LATER)
    window.press(b"\r")
    window.until(lambda: started(fake), LATER)
    prompt = "one\ntwo\nthre2e\nfour"
    assert started(fake) == ["--bg", "--model", "opus", "--permission-mode", "plan", "--agent", "tester", "-n", "one", prompt]


def test_the_list_stays_in_view_above(window):
    window.until(lambda: "sorted by name" in window.screen.display[0], LATER)
    lines = window.screen.display
    top = next(y for y, line in enumerate(lines) if "New session" in line)
    assert any("fix login" in line[:LIST] for line in lines[:top])
    # At the very bottom, over the full width
    assert lines[LINES - 1].strip().startswith("╰") and len(lines[top].strip()) > COLUMNS - 4


def test_folders_used_before_with_left_and_right(window, fake, places):
    window.press(b"go")
    to_folder(window)
    assert "/shop" in field(window, "Folder")
    window.press(RIGHT)
    window.until(lambda: "/site" in field(window, "Folder"), LATER)
    window.press(LEFT)
    window.until(lambda: "/shop" in field(window, "Folder"), LATER)
    window.press(LEFT)
    window.until(lambda: "/site" in field(window, "Folder"), LATER)
    window.press(b"\r")
    assert cwd_of_new(window, fake).endswith("/site")


def cwd_of_new(window, fake) -> str:
    def find() -> str:
        items = json.loads((fake.home / "sessions.json").read_text())
        return next((i["cwd"] for i in items if i["id"] == "new1"), "")
    return window.until(find, LATER)


def test_find_a_folder_used_before(window, fake, places):
    window.press(b"go")
    to_folder(window)
    window.press(b"SIT")
    window.until(lambda: "go into it" in text(window) and "shop" not in text(window).split("Folder")[1].split("Model")[0], LATER)
    # Esc only closes the list
    window.press(b"\x1b")
    window.until(lambda: "folders used before" in text(window) and "/shop" in field(window, "Folder"), LATER)
    window.press(b"sit")
    window.until(lambda: "go into it" in text(window), LATER)
    window.press(b"\r")
    window.until(lambda: "folders used before" in text(window), LATER)
    window.press(b"\r")
    assert cwd_of_new(window, fake).endswith("/site")
    window.until(lambda: "go" in [r.split(" ")[1] for r in rows(window)], 6)


def test_find_a_new_folder_on_disk_and_go_into_folders(window, fake, places):
    window.press(b"go")
    to_folder(window)
    window.press(b"~/sh")
    window.until(lambda: "▌ " in text(window) and "/shop" in text(window).split("Folder")[1], LATER)
    window.press(RIGHT)
    window.until(lambda: "shop/src" in text(window), LATER)
    window.press(DOWN)
    # Faster than anyone types
    window.press(b"\r\r")
    assert cwd_of_new(window, fake).endswith("/shop/src")
    state = json.loads(window.until(lambda: (fake.home / "munkin" / "state.json").exists()
                                    and (fake.home / "munkin" / "state.json").read_text(), LATER))
    assert state["folders"][0].endswith("/shop/src")


def test_typing_a_folder_and_leaving_at_once(window, fake, places):
    window.press(b"go")
    to_folder(window)
    window.press(b"site\t\r")
    assert cwd_of_new(window, fake).endswith("/site")


def test_nothing_starts_without_text_or_folder(window, fake):
    window.press(b"\r")
    window.until(lambda: "Type what to do first" in text(window), LATER)
    window.press(b"go")
    to_folder(window)
    window.press(b"/no/such")
    window.until(lambda: "There is no such folder" in text(window), LATER)
    for key in (b"\r", b"\t", b"\r"):
        window.press(key)
        window.look(0.2)
    assert not started(fake) and "New session" in text(window)


def test_text_is_kept_after_closing_and_after_a_failure(window, fake):
    window.press(b"a long task")
    window.until(lambda: "a long task" in text(window), LATER)
    window.press(b"\x1b")
    window.until(lambda: "New session" not in text(window), LATER)
    (fake.home / "nostart").touch()
    window.press(b"n")
    window.until(lambda: "a long task" in text(window), LATER)
    window.press(b"\r")
    window.until(lambda: "Not started: not signed in" in text(window), LATER)
    (fake.home / "nostart").unlink()
    window.press(b"n")
    window.until(lambda: "New session" in text(window) and "a long task" in text(window), LATER)
    window.press(b"\r")
    window.until(lambda: len(fake.calls("--bg")) == 2, LATER)
    window.look(0.4)
    window.press(b"n")
    window.until(lambda: "New session" in text(window), LATER)
    assert "What should Claude do?" in text(window)


def test_a_group_belongs_to_its_project(places, program, fake):  # noqa: F811
    program.until(lambda: program.shows(FOCUSED, "fix login"))
    program.press(b"v")
    program.until(lambda: 'Put "fix login" into' in text(program), LATER)
    program.press(b"Login")
    program.until(lambda: "New group" in text(program), LATER)
    program.press(b"\r")
    program.until(lambda: "▾ Login" in text(program), LATER)
    program.press(b"n")
    program.until(lambda: 'Group "Login": New session' in text(program), LATER)
    program.press(b"go")
    to_folder(program)
    program.press(RIGHT)
    program.until(lambda: "/site" in field(program, "Folder") and 'Group "Login"' not in text(program), LATER)
    program.press(b"\r")
    program.until(lambda: started(fake), LATER)
    program.look(0.5)
    groups = json.loads((fake.home / "munkin" / "state.json").read_text())["groups"]
    assert "new1" not in groups


def test_choose_with_the_mouse(window, fake):
    window.press(b"go")
    window.until(lambda: "tester" in field(window, "Agent"), LATER)
    for word in ("sonnet", "accept edits", "tester"):
        y = next(y for y, line in enumerate(window.screen.display) if word in line)
        click(window, (window.screen.display[y].index(word) + 1, y))
        window.until(lambda word=word: f"▌{word}" in text(window), LATER)
    window.press(b"\r")
    window.until(lambda: started(fake), LATER)
    assert started(fake)[:7] == ["--bg", "--model", "sonnet", "--permission-mode", "acceptEdits", "--agent", "tester"]


def test_text_typed_right_before_a_click_is_kept(window, fake):
    window.until(lambda: "tester" in field(window, "Agent"), LATER)
    y = next(y for y, line in enumerate(window.screen.display) if "sonnet" in line)
    x = window.screen.display[y].index("sonnet") + 2
    # All in one go, so that the click is there before the letters are dealt with
    window.press(b"check the texts" + f"\x1b[<0;{x};{y + 1}M\x1b[<0;{x};{y + 1}m".encode())
    window.until(lambda: "▌sonnet" in text(window) and "check the texts" in text(window), LATER)
    window.press(b"\r")
    window.until(lambda: started(fake), LATER)


def test_many_folders_scroll_and_nothing_is_painted_in_foreign_colours(window, places):
    for n in range(30):
        (places / "site" / f"part{n:02}").mkdir()
    to_folder(window)
    # The old path is selected, so that typing replaces it, in the colour of the selected row
    window.look(0.3)
    colours = {window.screen.buffer[y][x].bg for y in range(LINES) for x in range(COLUMNS)}
    assert colours - {"default"} <= {FOCUSED, ELSEWHERE}
    window.press(b"~/site/")
    window.until(lambda: "31 folders" in text(window) and "part00" in text(window) and "part12" not in text(window), LATER)
    for _ in range(12):
        window.press(DOWN)
    window.until(lambda: "part11" in text(window) and "part00" not in text(window), LATER)


def test_skills(window, fake):
    window.press(b"fix it /")
    # Commands that need an open session are not offered
    window.until(lambda: "/cn " in text(window) and "Check it all" in text(window) and "/init" in text(window), LATER)
    assert "/rename" not in text(window)
    window.press(b"che")
    window.until(lambda: "▌/tools:check" in text(window).replace("▌ ", "▌") and "/cn " not in text(window), LATER)
    window.press(b"\r")
    # Moved to the front, where Claude Code looks for it
    window.until(lambda: "/tools:check fix it" in text(window) and "Option+Enter" in text(window), LATER)
    assert not started(fake)
    window.press(b"\r")
    window.until(lambda: started(fake), LATER)
    assert started(fake)[-1] == "/tools:check fix it"


def test_a_skill_typed_in_full_starts_at_once_and_paths_are_left_alone(window, fake):
    window.press(b"/zzz")
    window.look(0.5)
    window.until(lambda: "Option+Enter" in text(window), LATER)
    window.press(b"\x7f\x7f\x7fcn")
    window.until(lambda: "Answer in Chinese" in text(window), LATER)
    # Esc closes the list and keeps it closed for this word
    window.press(b"\x1b")
    window.until(lambda: "Answer in Chinese" not in text(window), LATER)
    window.press(b"\x7fn")
    window.look(0.4)
    assert "Answer in Chinese" not in text(window) and "New session" in text(window)
    window.press(b"\x7f\x7f\x7f")
    window.until(lambda: "/ skills" in text(window), LATER)
    window.press(b"/cn")
    window.until(lambda: "Answer in Chinese" in text(window), LATER)
    window.press(b"\r")
    window.until(lambda: started(fake), LATER)
    assert started(fake)[-1] == "/cn"


def test_mention_an_agent_a_folder_and_a_file(window, fake, places):
    (places / "site" / "notes.md").write_text("x")
    window.press(b"look @test")
    window.until(lambda: "Writes tests" in text(window), LATER)
    window.press(b"\t")
    window.until(lambda: "tester" in field(window, "Agent") and "@test" not in text(window), LATER)
    window.press(b"@sit")
    window.until(lambda: "run in" in text(window), LATER)
    window.press(b"\r")
    window.until(lambda: "/site" in field(window, "Folder") and "@sit" not in text(window), LATER)
    # Files of the folder that was just chosen
    window.press(b"at @no")
    window.until(lambda: "▌ @notes.md" in text(window), LATER)
    window.press(b"\r")
    window.look(0.3)
    window.press(b"\r")
    window.until(lambda: started(fake), LATER)
    assert started(fake) == ["--bg", "--agent", "tester", "-n", "look at @notes.md", "look at @notes.md"]
    assert cwd_of_new(window, fake).endswith("/site")


def test_starting_works_without_the_list_of_skills(places, program, fake):  # noqa: F811
    (fake.home / "nocatalog").touch()
    program.until(lambda: program.shows(FOCUSED, "fix login"))
    program.press(b"n")
    program.until(lambda: "New session" in text(program), LATER)
    program.press(b"/")
    program.until(lambda: "Nothing matches" in text(program), LATER)
    program.press(b"cn go\r")
    program.until(lambda: started(fake), LATER)
    assert started(fake)[-1] == "/cn go"


def test_closing_before_the_skills_are_read(places, program, fake):  # noqa: F811
    program.until(lambda: program.shows(FOCUSED, "fix login"))
    for _ in range(6):
        program.press(b"n")
        program.look(0.05)
        program.press(b"\x1b")
        program.look(0.1)
    program.look(1)
    program.until(lambda: "New session" not in text(program) and program.shows(FOCUSED, "fix login"), LATER)


def test_keys_faster_than_the_window(window, fake):
    # All at once, as on a busy computer: every key still has to reach the field it was meant for
    window.press(b"go" + DOWN + b"site\r" + DOWN + RIGHT + RIGHT + DOWN + RIGHT + b"\r")
    window.until(lambda: started(fake), LATER)
    assert started(fake) == ["--bg", "--model", "opus", "--permission-mode", "plan", "-n", "go", "go"]
    assert cwd_of_new(window, fake).endswith("/site")


def test_run_a_shell_command(window, fake):
    window.press(b"! ls /tmp")
    window.until(lambda: "without Claude" in text(window), LATER)
    # The path is no skill, so Enter starts it
    window.press(b"\r")
    window.until(lambda: started(fake), LATER)
    assert started(fake) == ["--bg", "-n", "ls /tmp", "--exec", "ls /tmp"]
    window.until(lambda: "ls /tmp" in text(window) and "New session" not in text(window), LATER)
    fake.add("sh1", "ABC-7 build", "failed")
    fake.job("sh1", template="exec", intent="make build", detail="exit 1")
    window.until(lambda: "build" in text(window), LATER)
    y = next(y for y, line in enumerate(window.screen.display) if "build" in line)
    click(window, (12, y))
    window.until(lambda: "$ make build" in text(window) and "exit 1" in text(window) and "see its output" in text(window), LATER)
    # Nothing is typed into a program that is not Claude
    for key in (b"m", b"\x12"):
        window.press(key)
        window.until(lambda: "no Claude in it" in text(window), LATER)
    window.look(0.5)
    assert not fake.typed("sh1")


@pytest.mark.parametrize("prompt, prefix, command", [
    ("! make test", "", "make test"), ("ABC-1 !make", "ABC-1 ", "make"), ("!", "", ""),
    ("fix it!", "", None), ("ABC-1 fix !important", "ABC-1 ", None),
])
def test_what_is_a_shell_command(prompt, prefix, command):
    assert Draft(prompt, prefix=prefix).command == command
