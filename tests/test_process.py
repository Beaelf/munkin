"""The name of the process on macOS."""
import os
import subprocess
import sys

import pytest
from test_screen import FOCUSED, Program

from munkin import process

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="only macOS shows the name of the file")


def name_of(program) -> str:
    return subprocess.run(["ps", "-o", "comm=", "-p", str(program.process.pid)], capture_output=True, text=True).stdout.strip()


@pytest.fixture
def start(fake, tmp_path):
    opened = []
    # Must not be taken for the real one
    (tmp_path / "textual.py").write_text("raise SystemExit('wrong file')")

    def start() -> Program:
        code = f"import os; os.chdir({str(tmp_path)!r}); from munkin.__main__ import main; main()"
        opened.append(Program(fake.home, command=[sys.executable, "-P", "-c", code], env={"HOME": str(tmp_path)}))
        return opened[-1]
    yield start
    for program in opened:
        program.process.kill()
        program.process.wait()
        os.close(program.master)


def test_two_at_once_have_the_name(start, tmp_path):
    both = [start(), start()]
    for program in both:
        program.until(lambda program=program: program.shows(FOCUSED, "deploy"), 25)
        assert name_of(program).endswith("/bin/munkin")
    # One copy for both, and nothing half made
    assert len(list((tmp_path / "Library/Caches/munkin/runtime").iterdir())) == 1


def test_without_a_place_for_the_copy_it_starts_all_the_same(start, tmp_path):
    (tmp_path / "Library").write_text("not a folder")
    program = start()
    program.until(lambda: program.shows(FOCUSED, "deploy"), 25)
    assert "python" in name_of(program).lower()


def test_only_copies_nobody_needs_are_cleaned(tmp_path):
    def copy(name: str, target) -> None:
        (tmp_path / name / "lib").mkdir(parents=True)
        (tmp_path / name / "pyvenv.cfg").touch()
        (tmp_path / name / "lib" / "python3.11").symlink_to(target)
    other = tmp_path / "elsewhere" / "lib" / "python3.11"
    other.mkdir(parents=True)
    copy("now", os.path.join(sys.prefix, "lib", "python3.11"))
    copy("older", os.path.join(sys.prefix, "lib", "python3.11"))
    copy("gone", tmp_path / "no" / "such")
    copy("other", other)
    copy("draft.123", tmp_path / "no" / "such")
    process.clean(tmp_path, tmp_path / "now")
    assert {path.name for path in tmp_path.iterdir()} == {"now", "other", "draft.123", "elsewhere"}
