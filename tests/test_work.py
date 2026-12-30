"""The keys for pull requests, names, earlier sessions, order and clearing, in the running app."""
import json
import time

import pytest

from munkin import app, config, theme
from munkin.windows import ClearPicker, Picker

MINUTE = 60_000


def ago(minutes: float) -> float:
    return (time.time() - minutes * 60) * 1000


@pytest.fixture
def opened(monkeypatch):
    found = []
    monkeypatch.setattr(app.Munkin, "open_url", lambda self, url, **_: found.append(url))
    return found


async def until(pilot, check, seconds: float = 8):
    end = time.monotonic() + seconds
    while not (found := check()):
        assert time.monotonic() < end, rows(pilot.app)
        await pilot.pause(0.05)
    return found


def rows(desk) -> list[str]:
    box = desk.screen_stack[0].query_one("#list")
    return [str(box.get_option_at_index(i).prompt) for i in range(box.option_count)]


def row(desk, text: str) -> str:
    return next((" ".join(line.split()) for line in rows(desk) if text in line), "")


async def go(pilot, session_id: str) -> None:
    await until(pilot, lambda: session_id in [s.id for s in pilot.app.sessions])
    pilot.app.select(session_id)
    await pilot.pause()


async def test_pull_requests_are_shown_and_opened(fake, desk, opened):
    ready = fake.pull(304, statusCheckRollup=[{"conclusion": "SUCCESS"}])
    failed = fake.pull(311, reviewDecision="CHANGES_REQUESTED")
    merged = fake.pull(290, state="MERGED", mergedAt="2026-01-01T00:00:00Z")
    fake.job("aaa1", pulls=[ready])
    fake.job("bbb1", pulls=[merged, failed])
    fake.job("ccc1", pulls=[merged, "https://evil.example/x", 5])
    async with desk.run_test(size=(140, 40)) as pilot:
        def title() -> str:
            return str(desk.part("#title").content)
        await go(pilot, "aaa1")
        await until(pilot, lambda: "#304 ready to merge" in title())
        await go(pilot, "ccc1")
        await until(pilot, lambda: "#290 merged" in title())
        await go(pilot, "bbb1")
        await until(pilot, lambda: "2 PRs · 1 checks failed" in title())
        # The list stays free of them, so that a click there only selects
        assert not any("#" in line or "PR" in line for line in rows(desk))
        for x in range(4, app.LIST_WIDTH - 4, 3):
            await pilot.click("#list", offset=(x, 3))
        assert not opened
        await go(pilot, "aaa1")
        await pilot.click("#title", offset=(title().index("#304") + 1, 0))
        await until(pilot, lambda: opened == [ready])
        opened.clear()
        await go(pilot, "aaa1")
        await pilot.press("w")
        assert opened == [ready]
        # Of several, one is chosen
        await go(pilot, "bbb1")
        await pilot.press("w")
        assert isinstance(desk.screen, Picker) and [c.name for c in desk.screen.shown] == [merged, failed]
        await pilot.press(*"311", "enter")
        assert opened == [ready, failed]
        await go(pilot, "aaa2")
        await pilot.press("w")
        assert len(opened) == 2
        await pilot.press("slash", *"#304")
        await until(pilot, lambda: not row(desk, "docs") and row(desk, "develop"))


async def test_without_gh_the_number_is_shown(fake, desk):
    fake.job("bbb1", pulls=["https://github.com/me/shop/pull/7"])
    async with desk.run_test(size=(140, 40)) as pilot:
        await go(pilot, "bbb1")
        await until(pilot, lambda: str(desk.part("#title").content).endswith("#7"))


async def test_ticket_and_deadline_in_the_header(fake):
    script = fake.home / "ticket"
    due = time.strftime("%Y-%m-%d", time.localtime(time.time() + 86400))
    script.write_text(f'#!/bin/sh\necho $1 >> {fake.home}/asked\necho \'{{"status": "Testing", "due": "{due}"}}\'\n')
    script.chmod(0o755)
    for item in fake.items:
        item["startedAt"] = ago(5)
    fake.change("bbb1", startedAt=ago(5 * 1440))
    desk = app.Munkin(config.Config(language="en", ticket_command=str(script)), theme.LIGHT)
    async with desk.run_test(size=(140, 40)) as pilot:
        await until(pilot, lambda: "Testing due tomorrow" in row(desk, "▾ ABC-101"))
        # One that stands alone has no header to say so
        assert "due tomorrow done 5d" in row(desk, "ABC-102")
        # Only what is a ticket is asked for, and each once
        assert sorted((fake.home / "asked").read_text().split()) == ["ABC-101", "ABC-102"]


async def test_failing_ticket_command_is_told_once(fake):
    desk = app.Munkin(config.Config(language="en", ticket_command="/no/such"), theme.LIGHT)
    async with desk.run_test(size=(140, 40)) as pilot:
        await until(pilot, lambda: desk.ticket_error)
        await pilot.pause(0.5)
        assert len([n for n in desk._notifications if "ticket_command" in n.message]) == 1


async def test_rename(fake, desk):
    async with desk.run_test(size=(140, 40)) as pilot:
        await go(pilot, "bbb1")
        await pilot.press("ctrl+r", *["backspace"] * 20, *"ABC-101 paid", "enter")
        await until(pilot, lambda: "/rename ABC-101 paid" in fake.typed("bbb1") and fake.typed("bbb1").endswith("\r"))
        # Shown at once, though the list still has the old name
        await until(pilot, lambda: row(desk, "● paid") or row(desk, "✓ paid"))
        await pilot.pause(0.7)
        assert row(desk, "✓ paid") and not row(desk, "ABC-102")
        fake.change("bbb1", name="from elsewhere")
        await until(pilot, lambda: row(desk, "from elsewhere"))
        # Never into a dialog, and not without a new name
        await go(pilot, "aaa3")
        await pilot.press("ctrl+r")
        assert len(desk.screen_stack) == 1
        await go(pilot, "ccc1")
        await pilot.press("ctrl+r", "enter")
        await pilot.pause(0.3)
        assert not fake.typed("ccc1") and not fake.typed("aaa3")


async def test_put_back_an_earlier_session(fake, desk, tmp_path):
    folder = fake.home / "projects" / "p"
    (folder / "full-old.jsonl").write_text(json.dumps({"cwd": str(tmp_path), "customTitle": "ABC-88 payments"}))
    (folder / "full-lost.jsonl").write_text(json.dumps({"cwd": "/no/such/place", "customTitle": "lost"}))
    fake.job("old")
    async with desk.run_test(size=(140, 40)) as pilot:
        await until(pilot, lambda: desk.sessions)
        await pilot.press("h")
        await until(pilot, lambda: isinstance(desk.screen, Picker))
        assert {c.label for c in desk.screen.shown} == {"ABC-88 payments", "lost"}
        await pilot.press(*"88 pay", "enter")
        await until(pilot, lambda: desk.selected_id() == "old")
        assert fake.calls("--bg") == [["--bg", "--resume", "full-old"]] and "waiting" in str(desk.current_session().status)
        # That it waits is no news
        assert not fake.notified()
        await pilot.press("h")
        await until(pilot, lambda: isinstance(desk.screen, Picker))
        assert [c.label for c in desk.screen.shown] == ["lost"]
        await pilot.press("enter")
        await until(pilot, lambda: any("folder is gone" in n.message for n in desk._notifications))
        assert len(fake.calls("--bg")) == 1


async def test_pin_and_place(fake, desk):
    async with desk.run_test(size=(140, 40)) as pilot:
        await go(pilot, "bbb1")
        await pilot.press("ctrl+t")
        assert "Pinned" in rows(desk)[0] and "ABC-102" in rows(desk)[1] and desk.selected_id() == "bbb1"
        await pilot.press("ctrl+t")
        assert "Pinned" not in rows(desk)[0]
        # Not above the group
        await pilot.press("shift+up")
        assert "ABC-101" in rows(desk)[1] and desk.order == app.Order.NAME and desk.selected_id() == "bbb1"
        # Inside a group, up to its edge
        await go(pilot, "aaa1")
        await pilot.press("shift+up")
        assert "develop" in rows(desk)[2] and desk.order == app.Order.MANUAL and desk.selected_id() == "aaa1"
        await pilot.press("shift+up")
        assert "develop" in rows(desk)[2]
        again = config.State()
        assert again.order == "manual" and again.places[0] == "aaa1"
        await pilot.press("t")
        assert desk.order == app.Order.NAME


async def test_sorting_by_hand_is_skipped_until_something_was_moved(fake, desk):
    async with desk.run_test() as pilot:
        await until(pilot, lambda: desk.sessions)
        await pilot.press("t", "t", "t")
        assert desk.order == app.Order.NAME


async def test_clear_away(fake, desk):
    merged = fake.pull(1, state="MERGED", mergedAt="2026-01-01T00:00:00Z")
    fake.job("bbb1", pulls=[merged])
    fake.add("old1", "old one", "stopped", startedAt=ago(9 * 1440))
    fake.add("old2", "old two", "done", startedAt=ago(9 * 1440))
    async with desk.run_test(size=(140, 40)) as pilot:
        await until(pilot, lambda: desk.pulls.get(merged))
        await pilot.press("c")
        assert isinstance(desk.screen, ClearPicker)
        assert [f.session.id for f in desk.screen.found] == ["bbb1", "old1", "old2"] and desk.screen.ticked == {"bbb1"}
        await pilot.press("escape")
        assert not (fake.home / "calls.log").read_text().count('"rm"')
        await pilot.press("c", "down", "space", "down", "space")
        # It went back to work while the window was open
        fake.change("old2", state="working")
        await until(pilot, lambda: next(s for s in desk.sessions if s.id == "old2").status == "working")
        await pilot.press("enter")
        await until(pilot, lambda: sorted(c[1] for c in fake.calls("rm")) == ["bbb1", "old1"])


async def test_news_reach_the_system(fake, desk):
    async with desk.run_test(size=(140, 40)) as pilot:
        await go(pilot, "aaa2")
        await pilot.pause(0.5)
        # What waited before is no news
        assert not fake.notified()
        fake.change("aaa1", state="done")
        await until(pilot, lambda: "ABC-101 develop · done" in fake.notified())
        # Several at once are one notification
        fake.change("aaa1", state="working")
        fake.change("bbb1", state="working")
        await until(pilot, lambda: sum(s.status == "working" for s in desk.sessions) == 2)
        for item in fake.items[:4]:
            if item["id"] in ("aaa1", "bbb1"):
                item["state"] = "failed"
        fake.save()
        await until(pilot, lambda: "2 sessions have news" in fake.notified() and "2 failed" in fake.notified())
        # Not about the one on screen, unless the window is not
        before = fake.notified()
        await go(pilot, "bbb1")
        fake.change("bbb1", state="done")
        await until(pilot, lambda: desk.current_session().status == "done")
        await pilot.pause(0.4)
        assert fake.notified() == before
        desk.app_focus = False
        fake.change("bbb1", state="failed")
        await until(pilot, lambda: "ABC-102 develop · failed" in fake.notified())


async def test_news_can_be_turned_off(fake):
    desk = app.Munkin(config.Config(language="en", notifications=False), theme.LIGHT)
    async with desk.run_test() as pilot:
        await go(pilot, "aaa2")
        fake.change("aaa1", state="done")
        await until(pilot, lambda: next(s for s in desk.sessions if s.id == "aaa1").status == "done")
        await pilot.pause(0.4)
        assert not fake.notified()


async def test_old_claude_code_is_told(fake, desk):
    (fake.home / "version").write_text("2.0.9 (Claude Code)")
    async with desk.run_test() as pilot:
        await until(pilot, lambda: any("2.0.9 is older" in n.message for n in desk._notifications))


@pytest.mark.parametrize("text", ["ticket_command = 5", "ticket_command = \"\"", "ticket_command = \"a 'b\"", "notifications = 1"])
def test_mistakes_in_the_settings(tmp_path, text):
    path = tmp_path / "config.toml"
    path.write_text(text)
    with pytest.raises(config.ConfigError, match=text.split()[0]):
        config.load_config(path)


def test_crash_is_kept_without_the_home_path(tmp_path, monkeypatch):
    from munkin import errors
    monkeypatch.setattr(errors, "ERROR_FILE", tmp_path / "x" / "error.log")
    monkeypatch.setattr(errors.Path, "home", lambda: errors.Path(__file__).parent)
    try:
        raise ValueError("broken")
    except ValueError as error:
        written = errors.write_error(error, "1.0")
    text = written.read_text()
    assert "ValueError: broken" in text and "munkin 1.0" in text and "~/test_work.py" in text and str(errors.Path.home()) not in text


async def test_the_whole_name_is_above_the_session(fake, desk):
    name = "ABC-7 a name that is much too long for the list, but not for the right side"
    fake.add("long", name, "done")
    fake.job("long", pulls=[fake.pull(304, statusCheckRollup=[{"conclusion": "SUCCESS"}])])
    async with desk.run_test(size=(140, 40)) as pilot:
        await go(pilot, "long")
        title = desk.part("#title")
        await until(pilot, lambda: "#304" in str(title.content))
        await pilot.pause(0.1)
        assert "".join(part.text for part in title.render_line(0)).startswith(name)
