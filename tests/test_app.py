import time

from munkin import app as app_module
from munkin.terminal import Terminal

SIZE = (150, 40)


async def until(pilot, check, seconds=6):
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, "timed out"
        await pilot.pause(0.05)


async def ready(desk, pilot, short_id):
    """Selects a session and waits until its live view shows the prompt."""
    await until(pilot, lambda: desk.sessions)
    desk.select(short_id)
    await until(pilot, lambda: short_id in desk.terminals and desk.terminals[short_id].at_prompt_start)
    return desk.terminals[short_id]


async def test_starts_on_something_that_needs_me_and_shows_it_live(desk):
    async with desk.run_test(size=SIZE) as pilot:
        await until(pilot, lambda: desk.current_session())
        assert desk.current_session().id == "aaa3"
        terminal = await ready(desk, pilot, "aaa3")
        text = "".join(s.text for s in terminal.render_line(0))
        assert text.startswith("red 你好 aaa3")
        assert terminal.render_line(0)._segments[0].style.color.name == "#c80000"
        assert terminal.screen_buffer.columns == terminal.size.width


async def test_type_on_the_right_and_come_back(desk, fake):
    async with desk.run_test(size=SIZE) as pilot:
        await ready(desk, pilot, "aaa2")
        await pilot.press("right")
        assert isinstance(desk.focused, Terminal)
        await pilot.press("q", "tab", "你")
        await until(pilot, lambda: fake.typed("aaa2") == "q\t你")
        # There is text before the cursor, so the arrow belongs to the session
        await pilot.press("left")
        await until(pilot, lambda: fake.typed("aaa2").endswith("\x1b[D"))
        assert isinstance(desk.focused, Terminal)
        await pilot.press("ctrl+z")
        assert desk.focused.id == "list"


async def test_left_leaves_an_empty_input(desk):
    async with desk.run_test(size=SIZE) as pilot:
        await ready(desk, pilot, "aaa2")
        await pilot.press("right", "left")
        await pilot.pause()
        assert desk.focused.id == "list"


async def test_a_session_that_is_not_running_is_only_started_on_request(desk, fake):
    async with desk.run_test(size=SIZE) as pilot:
        await until(pilot, lambda: desk.sessions)
        desk.select("ccc1")
        await pilot.pause(0.6)
        assert "ccc1" not in desk.terminals
        await pilot.press("right")
        await until(pilot, lambda: ["attach", "ccc1"] in fake.calls("attach"))


async def test_answer_moves_on_then_sends(desk, fake):
    async with desk.run_test(size=SIZE) as pilot:
        await ready(desk, pilot, "aaa2")
        await pilot.press("1")
        assert desk.current_session().id != "aaa2" and fake.typed("aaa2") == ""
        await until(pilot, lambda: fake.typed("aaa2") == "1")


async def test_undo(desk, fake):
    async with desk.run_test(size=SIZE) as pilot:
        await ready(desk, pilot, "aaa2")
        await pilot.press("1", "u")
        assert desk.current_session().id == "aaa2"
        await pilot.pause(1.5)
        assert fake.typed("aaa2") == ""


async def test_answer_is_dropped_if_a_permission_request_came_up(desk, fake):
    async with desk.run_test(size=SIZE) as pilot:
        await ready(desk, pilot, "aaa2")
        await pilot.press("1")
        fake.change("aaa2", waitingFor="permission prompt")
        await pilot.pause(1.8)
        assert desk.pending is None and fake.typed("aaa2") == ""


async def test_number_never_answers_a_permission_request(desk, fake):
    async with desk.run_test(size=SIZE) as pilot:
        await ready(desk, pilot, "aaa3")
        await pilot.press("1")
        await pilot.pause(1.2)
        assert desk.pending is None and fake.typed("aaa3") == ""


async def test_restate(desk, fake):
    async with desk.run_test(size=SIZE) as pilot:
        await until(pilot, lambda: desk.sessions)
        desk.select("ccc1")
        await pilot.pause()
        await pilot.press("m")
        await until(pilot, lambda: fake.typed("ccc1").endswith("\r"))
        assert fake.typed("ccc1").startswith("\x1b[200~I did not follow") and fake.typed("ccc1").endswith("\x1b[201~\r")


async def test_restate_leaves_a_draft_alone(desk, fake, monkeypatch):
    monkeypatch.setattr("munkin.terminal.READY_TIMEOUT", 1)
    (fake.home / "draft").write_text("half a thought")
    async with desk.run_test(size=SIZE) as pilot:
        await until(pilot, lambda: desk.sessions)
        desk.select("ccc1")
        await pilot.pause()
        await pilot.press("m")
        await pilot.pause(2)
        assert fake.typed("ccc1") == ""


async def test_pasted_text_cannot_break_out(desk, fake):
    async with desk.run_test(size=SIZE) as pilot:
        terminal = await ready(desk, pilot, "aaa2")
        terminal.paste("a\x1b[201~\rb")
        await until(pilot, lambda: fake.typed("aaa2"))
        assert fake.typed("aaa2").count("\x1b") == 2


async def test_fold_filter_and_keep_the_selection(desk):
    async with desk.run_test(size=SIZE) as pilot:
        await until(pilot, lambda: desk.sessions)
        desk.select("/work/shop|ABC-101")
        await pilot.press("space")
        ids = [o.id for o in desk.list_box._options]
        assert "aaa1" not in ids and "/work/shop|ABC-101" in ids
        await pilot.press("tab")
        assert desk.current_session().id == "aaa3" and not desk.state.folded
        await pilot.press("slash", *"docs", "enter")
        assert [o.id for o in desk.list_box._options if not o.disabled] == ["path:/work/site", "ccc1"]
        assert desk.current_session().id == "ccc1"
        await pilot.press("escape")
        assert not desk.query_text and desk.current_session().id == "ccc1"
        await pilot.pause(1)
        assert desk.current_session().id == "ccc1"


async def test_new_stop_remove_dismiss(desk, fake, tmp_path):
    fake.change("ccc1", cwd=str(tmp_path))
    async with desk.run_test(size=SIZE) as pilot:
        await until(pilot, lambda: desk.sessions)
        desk.select("ccc1")
        await pilot.press("d")
        assert not desk.current_session().needs_me
        await pilot.press("n", *"go", "enter")
        await until(pilot, lambda: fake.calls("--bg") == [["--bg", "-n", "go", "go"]])
        await pilot.press("s")
        await until(pilot, lambda: fake.calls("stop") == [["stop", "ccc1"]])
        await pilot.press("x", "escape")
        await pilot.pause(0.3)
        assert not fake.calls("rm")
        await pilot.press("x", "enter")
        await until(pilot, lambda: fake.calls("rm") == [["rm", "ccc1"]])


async def test_only_a_few_views_stay_open_and_quitting_closes_them(desk, fake):
    for n in range(6):
        fake.add(f"ddd{n}", f"job {n}", "working", pid=9, status="busy")
    async with desk.run_test(size=SIZE) as pilot:
        await until(pilot, lambda: len(desk.sessions) == 11)
        processes = []
        for n in range(6):
            processes.append((await ready(desk, pilot, f"ddd{n}")).process)
        assert len(desk.terminals) == app_module.MAX_TERMINALS
    assert all(p.poll() is not None for p in processes)


async def test_a_view_that_ends_falls_back_to_the_list(desk):
    async with desk.run_test(size=SIZE) as pilot:
        first = await ready(desk, pilot, "aaa2")
        await pilot.press("right", "ctrl+c")
        await until(pilot, lambda: desk.terminals.get("aaa2") is not first)
        assert desk.focused.id == "list"


async def test_list_failure_is_shown_and_recovers(desk, fake):
    async with desk.run_test(size=SIZE) as pilot:
        await until(pilot, lambda: desk.sessions)
        (fake.home / "sessions.json").write_text("not json")
        await until(pilot, lambda: desk.list_error)
        assert desk.sessions
        fake.save()
        await until(pilot, lambda: not desk.list_error)


async def test_dialog_survives_a_refresh(desk):
    async with desk.run_test(size=SIZE) as pilot:
        await until(pilot, lambda: desk.sessions)
        await pilot.press("question_mark")
        await pilot.pause(1)
        assert len(desk.screen_stack) == 2
        await pilot.press("escape")
        assert len(desk.screen_stack) == 1


async def test_left_leaves_a_dialog(desk, fake):
    (fake.home / "dialog").touch()
    async with desk.run_test(size=SIZE) as pilot:
        await until(pilot, lambda: desk.sessions)
        desk.select("aaa1")
        await until(pilot, lambda: "aaa1" in desk.terminals and "Notifications" in desk.terminals["aaa1"].screen_buffer.display[9])
        await pilot.press("right", "down")
        await until(pilot, lambda: fake.typed("aaa1") == "\x1b[B")
        await pilot.press("left")
        await pilot.pause()
        assert desk.focused.id == "list" and fake.typed("aaa1") == "\x1b[B"


async def test_left_moves_inside_a_draft_of_several_lines(desk, fake):
    (fake.home / "draft").write_text("first\x1b[11;1H  second")
    async with desk.run_test(size=SIZE) as pilot:
        await until(pilot, lambda: desk.sessions)
        desk.select("aaa1")
        await until(pilot, lambda: "aaa1" in desk.terminals and desk.terminals["aaa1"].typing)
        await pilot.press("right", "left")
        await until(pilot, lambda: fake.typed("aaa1") == "\x1b[D")
        assert isinstance(desk.focused, Terminal)


async def test_arrows_walk_every_row_while_the_list_refreshes(desk, fake):
    for n in range(30):
        fake.add(f"ddd{n:02}", f"job {n:02}", "working", pid=9, status="busy")
    async with desk.run_test(size=(150, 20)) as pilot:
        await until(pilot, lambda: len(desk.sessions) == 35)
        rows = [o.id for o in desk.list_box._options if not o.disabled]
        desk.select(rows[0])
        for key, expected in (("down", rows[1:]), ("up", rows[-2::-1])):
            for row in expected:
                await pilot.press(key)
                assert desk.selected_id() == row
                await pilot.pause(0.05)
                box = desk.list_box
                assert box.scroll_y <= box.highlighted < box.scroll_y + box.size.height


async def test_right_and_left_follow_the_selection(desk):
    async with desk.run_test(size=SIZE) as pilot:
        await until(pilot, lambda: desk.sessions)
        for short_id in ("aaa3", "aaa1", "aaa2"):
            await ready(desk, pilot, short_id)
            await pilot.press("right")
            assert desk.focused is desk.terminals[short_id]
            await pilot.press("left")
            assert desk.focused.id == "list" and desk.selected_id() == short_id


async def test_links_and_clipboard_requests_of_a_session(desk, fake):
    async with desk.run_test(size=SIZE) as pilot:
        await ready(desk, pilot, "aaa1")
        view = desk.terminals["aaa1"]
        # Cut in the middle, as a read from the process can be
        parts = (b"\x1b[2;1H\x1b]8;id=1;https://exa", b"mple.com/a\x1b",
                 b"\\\x1b[1mlink\x1b[0mmore\x1b]8;;\x07 end\x1b]52;c;aGVs", b"bG8=\x07")
        for part in parts:
            view.feed(part)
        links = {s.text: s.style.link for s in view.draw_line(1) if s.text.strip()}
        assert links["link"] == links["more"] == "https://example.com/a" and not links[next(t for t in links if "end" in t)]
        assert fake.clipboard() == "hello"


async def test_keyboard_setup_is_not_drawn(desk):
    """Ghostty gets these from Claude Code, other terminals do not."""
    async with desk.run_test(size=SIZE) as pilot:
        await ready(desk, pilot, "aaa1")
        view = desk.terminals["aaa1"]
        view.feed(b"\x1b[2;1H\x1b[0m\x1b[<u\x1b[>5u\x1b[>4;2m\x1b[>0qplain\x1b[K")
        # Cut anywhere, as a read from the process can be
        for part in (b"\x1b", b"[>4", b";2mcut\x1b[4", b"mreal\x1b[24m"):
            view.feed(part)
        cells = view.screen_buffer.buffer[1]
        assert view.screen_buffer.display[1].startswith("plaincutreal")
        assert [cells[x].underscore for x in range(20)] == [False] * 8 + [True] * 4 + [False] * 8


async def test_starts_on_a_session_when_nothing_is_waiting(desk, fake):
    fake.items = [i for i in fake.items if i["id"] == "bbb1"]
    fake.save()
    async with desk.run_test(size=SIZE) as pilot:
        await until(pilot, lambda: desk.sessions)
        assert desk.selected_id() == "bbb1"


async def test_takes_the_size_back_from_another_window(desk, fake, monkeypatch):
    monkeypatch.setattr("munkin.terminal.SETTLE_SECONDS", 0.1)
    async with desk.run_test(size=SIZE) as pilot:
        await ready(desk, pilot, "aaa1")
        terminal = desk.terminals["aaa1"]
        sizes, set_size = [], terminal.set_size
        monkeypatch.setattr(terminal, "set_size", lambda *size: (sizes.append(size), set_size(*size)))
        ours, nudge = tuple(terminal.size), (terminal.size.width - 1, terminal.size.height)

        async def repaint():
            """What a session sends after another window changed its size."""
            await pilot.pause(0.2)
            terminal.feed(b"\x1b[2J\x1b[H")
            terminal.notice_resize()
            await pilot.pause(0.5)

        await repaint()
        assert sizes == [nudge, ours]
        # The other window took it again: do not fight over it
        await repaint()
        assert sizes == [nudge, ours]
        # Working here takes it back
        await pilot.press("right")
        await until(pilot, lambda: sizes == [nudge, ours] * 2)


async def test_leaves_the_size_alone_while_another_program_is_in_front(desk, fake, monkeypatch):
    monkeypatch.setattr("munkin.terminal.SETTLE_SECONDS", 0.1)
    async with desk.run_test(size=SIZE) as pilot:
        await ready(desk, pilot, "aaa1")
        terminal = desk.terminals["aaa1"]
        sizes = []
        monkeypatch.setattr(terminal, "set_size", lambda *size: sizes.append(size))
        desk.app_focus = False
        await pilot.pause(0.2)
        terminal.feed(b"\x1b[2J\x1b[H")
        terminal.notice_resize()
        await pilot.pause(0.4)
        assert not sizes and terminal.resized_elsewhere


async def test_news_from_a_field_while_the_new_session_window_closes(desk):
    async with desk.run_test(size=SIZE) as pilot:
        await until(pilot, lambda: desk.is_drawn and desk.current_session())
        await pilot.press("n")
        await until(pilot, lambda: getattr(desk.screen, "is_reading", True) is False)
        window = desk.screen
        # The menu goes before the text does
        await window.query_one("#new-menu").remove()
        window.text_changed()
        window.cursor_moved()
        window.on_descendant_focus()
        window.catalog_read(window.draft.folder, None)
        assert not window.is_drawn
