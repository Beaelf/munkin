import re
import subprocess
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from textual import events
from textual._xterm_parser import XTermParser

from munkin import app, clips, config, effects, i18n, theme, zodiac
from munkin.claude import ClaudeError, Message, Session, Status, Transcripts, find_project, list_sessions, name_of, remove, start
from munkin.folders import cut_path, full_path, short_path, suggest
from munkin.groups import Grouping, Labels, Order, group_sessions, make_sections, matches
from munkin.keys import encode_key, fix_key_names
from munkin.terminal import color

PATTERN = config.Config().ticket_pattern


def test_groups_by_project_then_ticket(fake):
    groups = group_sessions(list_sessions(Transcripts(), {}), Labels(PATTERN))
    assert [(g.name, [s.id for s in g.sessions]) for g in groups["/work/shop"]] == [("ABC-101", ["aaa3", "aaa1", "aaa2"]), ("", ["bbb1"])]
    assert [[s.id for s in g.sessions] for g in groups["/work/site"]] == [["ccc1"]]


def test_done_session_that_asks_is_flagged_until_dismissed(fake):
    assert {s.id: s.status for s in list_sessions(Transcripts(), {})}["ccc1"] == Status.MAYBE
    assert {s.id: s.status for s in list_sessions(Transcripts(), {"ccc1": "m-ccc1"})}["ccc1"] == Status.DONE
    fake.add("ccc2", "asks again", "done", text=ASK_LATER)
    assert {s.id: s.status for s in list_sessions(Transcripts(), {"ccc2": "older"})}["ccc2"] == Status.MAYBE


ASK_LATER = "可以发布吗？"


@pytest.mark.parametrize(("text", "asks"), [
    ("Ship it?", True), ("**可以吗？**", True), ("Done.\n```\nwhat?\n```", False), ("Why? Because.\n\na\nb\nc", False), ("", False),
])
def test_asks(text, asks):
    assert Message("1", text).asks is asks


def test_missing_or_broken_files_only_lose_detail(fake):
    (fake.home / "jobs" / "aaa1").mkdir(parents=True)
    (fake.home / "jobs" / "aaa1" / "state.json").write_text("{broken")
    (fake.home / "projects" / "p" / "full-aaa1.jsonl").unlink()
    session = next(s for s in list_sessions(Transcripts(), {}) if s.id == "aaa1")
    assert (session.status, session.detail, session.message.text) == (Status.WORKING, "", "")


def test_sessions_that_cannot_be_attached_are_left_out(fake):
    fake.items += [{"kind": "interactive", "cwd": "/x", "startedAt": 0}, {"id": "../../etc", "state": "done"}]
    fake.save()
    assert len(list_sessions(Transcripts(), {})) == 5


def test_refusal_is_reported(fake):
    (fake.home / "refuse").touch()
    with pytest.raises(ClaudeError, match="not pushed"):
        remove("bbb1")


def test_prompt_is_never_read_as_an_option(fake, tmp_path):
    start("--dangerously; rm -rf $HOME", str(tmp_path))
    assert fake.calls("--bg")[0][1:] == ["-n", "dangerously; rm -rf $HOME", " --dangerously; rm -rf $HOME"]


def test_filter(fake):
    names = {status: i18n.EN[f"status.{status}"] for status in Status}
    sessions = list_sessions(Transcripts(), {})
    assert {s.id for s in sessions if matches(s, "abc-101 s:needs", names)} == {"aaa2", "aaa3"}


def test_config(tmp_path):
    path = tmp_path / "config.toml"
    (tmp_path / "simple.md").write_text("again")
    path.write_text("ticket_pattern = '#\\d+'\nlanguage = 'zh'\nrestate_prompt_file = 'simple.md'")
    loaded = config.load_config(path)
    assert (loaded.ticket_pattern.pattern, loaded.language, loaded.restate_prompt) == (r"#\d+", "zh", "again")
    path.write_text("ticket_pattern = '['")
    with pytest.raises(config.ConfigError):
        config.load_config(path)


def test_state_survives_a_restart(tmp_path):
    path = tmp_path / "deep" / "state.json"
    state = config.State(path)
    state.dismissed["a"], state.grouping, state.folded = "m", "status", {"x"}
    state.save()
    again = config.State(path)
    assert (again.dismissed, again.grouping, again.folded) == ({"a": "m"}, "status", {"x"})
    # As the first version wrote it, and damaged
    path.write_text('{"dismissed": {"a": "m"}}')
    assert config.State(path).dismissed == {"a": "m"}
    path.write_text('{"dismissed": 3, "folded": null}')
    assert config.State(path).dismissed == {} and config.State(path).folded == set()


def test_languages_match():
    def fields(text):
        return set(re.findall(r"{(\w+)}", text))
    assert i18n.EN.keys() == i18n.ZH.keys()
    assert all(fields(i18n.EN[k]) == fields(i18n.ZH[k]) for k in i18n.EN)


def test_keys_and_colours():
    assert encode_key("ctrl+c", "\x03") == "\x03" and encode_key("ctrl+a", None) == "\x01"
    assert encode_key("你", "你") == "你" and encode_key("f13", None) == ""
    assert (color("default"), color("ff8800"), color("brightbrown")) == (None, "#ff8800", "bright_yellow")


def test_long_paths_keep_their_end():
    assert cut_path("~/short", 52) == "~/short"
    assert cut_path("~/" + "folder/" * 10 + "project", 52) == "…/" + "folder/" * 6 + "project"


def contrast(one: str, two: str) -> float:
    def light(colour: str) -> float:
        parts = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        red, green, blue = (p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts)
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue
    high, low = sorted((light(one), light(two)), reverse=True)
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize(("palette", "background"), [(theme.LIGHT, "#f7f8f8"), (theme.DARK, "#1e1e1e")])
def test_text_is_readable_also_on_the_selected_row(palette, background):
    for colour in (palette.wait, palette.urgent, palette.accent, palette.muted):
        for behind in (background, palette.selected, palette.selected_elsewhere):
            assert contrast(colour, behind) >= 4.5, (colour, behind)


def test_background_reply():
    assert theme.parse_background("\x1b]11;rgb:f7f7/f8f8/f8f8\x1b\\") == replace(theme.LIGHT, background="#f7f8f8")
    assert theme.parse_background("\x1b]11;rgb:1e/1e/1e\x07") == replace(theme.DARK, background="#1e1e1e")
    assert theme.parse_background("\x1b[?62c") is None


@pytest.mark.parametrize("sent", [
    "\x1b\r", "\x1b\x7f", "\r", "\n", "\t", "\x7f", "\x1b[Z", "\x01", "\x16", "\x1f", "\x1bp", "\x1bB", "\x1b[A", "\x1b[1;2A", "\x1b[1;2H",
    "\x1b[1;5F", "\x1b[1;5C", "\x1b[1;9D", "\x1b[3~", "\x1b[3;5~", "\x1b[5~", "\x1b[13;5u", "\x1bOP", "\x1b[15~", "你",
])
def test_keys_reach_the_session_as_they_were_sent(sent):
    fix_key_names()
    parser = XTermParser(False)
    keys = [e for e in [*parser.feed(sent), *parser.feed("")] if isinstance(e, events.Key)]
    assert "".join(encode_key(k.key, k.character) for k in keys) == sent


def test_order():
    def session(name: str, status: Status, hour: int | None) -> Session:
        since = datetime(2026, 1, 1, hour, tzinfo=UTC) if hour is not None else None
        return Session(name, name, name, "/a", status, since=since)
    found = [session("AB-1 a", Status.DONE, 1), session("AB-1 b", Status.WAITING, 2), session("AB-2 a", Status.STOPPED, 9),
             session("AB-2 b", Status.WORKING, 3), session("AB-3 one", Status.DONE, None), session("x", Status.FAILED, 5),
             session("y", Status.MAYBE, 4)]
    pattern = config.Config().ticket_pattern

    def names(order: Order, grouping: Grouping = Grouping.PROJECT) -> list[str]:
        return [s.name for section in make_sections(found[::-1], grouping, Labels(pattern), order) for s in section.sessions]
    assert names(Order.NAME) == ["AB-1 a", "AB-1 b", "AB-2 a", "AB-2 b", "AB-3 one", "x", "y"]
    # Groups first, then single sessions, whether their names have a ticket or not; each part in the chosen order
    assert names(Order.STATUS) == ["AB-1 b", "AB-1 a", "AB-2 b", "AB-2 a", "y", "x", "AB-3 one"]
    assert names(Order.RECENT) == ["AB-2 a", "AB-2 b", "AB-1 b", "AB-1 a", "x", "y", "AB-3 one"]
    assert names(Order.STATUS, Grouping.GROUP) == ["AB-1 b", "AB-1 a", "AB-2 b", "AB-2 a", "AB-3 one", "y", "x"]
    found += [session("plain", Status.DONE, 7), session("AB-9 late", Status.WORKING, 8)]
    assert names(Order.STATUS).index("AB-9 late") < names(Order.STATUS).index("plain")


@pytest.mark.parametrize("written, sent", [("plain-words", "/plain-words"), ("/cn", "/cn"), ("tools:plain", "/tools:plain")])
def test_restate_with_a_skill(tmp_path, written, sent):
    path = tmp_path / "config.toml"
    path.write_text(f'restate_skill = "{written}"')
    assert config.load_config(path).restate_prompt == sent


@pytest.mark.parametrize("text", ['restate_skill = "two words"', 'restate_skill = "a\\nb"', "restate_skill = 3",
                                  'restate_skill = "a"\nrestate_prompt_file = "b.md"'])
def test_restate_skill_mistakes_are_explained(tmp_path, text):
    (tmp_path / "b.md").write_text("again")
    path = tmp_path / "config.toml"
    path.write_text(text)
    with pytest.raises(config.ConfigError, match="config.toml"):
        config.load_config(path)


@pytest.mark.parametrize("name", ["keys.md", "keys.zh.md"])
def test_every_key_is_documented_in_its_group(name):
    text = (Path(__file__).parent.parent / "docs" / name).read_text(encoding="utf-8").replace("空格", "Space").replace("回车", "Enter")
    groups = text.split("\n## ")[1:]
    for keys, group in zip(app.HELP_KEYS.values(), groups, strict=False):
        written = re.sub(r"[`/\s]", "", "".join(line.split("|")[1] for line in group.splitlines() if line.startswith("| `")))
        assert written.replace("/", "") == re.sub(r"[/\s]", "", "".join(key for key, _ in keys))
    # And every key the app reacts to is in the help
    listed = {part for keys in app.HELP_KEYS.values() for key, _ in keys for part in re.split(r" / | ", key)}
    names = {"slash": "/", "question_mark": "?", "ctrl+s": "Ctrl+S", "ctrl+r": "Ctrl+R", "ctrl+t": "Ctrl+T", "escape": None}
    bound = {names.get(key, key) for b in app.Munkin.BINDINGS for key in b.key.split(",") if not key.isdigit()} - {None}
    assert bound <= listed


def sessions_in(project: str, *names: str) -> list[Session]:
    return [Session(f"{project}{n}", f"full-{project}{n}", name, project, Status.DONE) for n, name in enumerate(names)]


def shape(groups: list) -> list[tuple[str, list[str]]]:
    return [(g.name, [s.name for s in g.sessions]) for g in groups]


@pytest.mark.parametrize("name, group", [
    ("ABC-101 test", "ABC-101"), ("fix abc-7", "ABC-7"), ("#12 pay", "#12"), ("pay (#12)", "#12"), ("fixes #12: pay", "#12"),
    ("colour #123abc", ""), ("see page/#12", ""), ("a&#12;", ""), ("nothing", "")])
def test_numbers_in_names(name, group):
    assert Labels(PATTERN).of(sessions_in("/a", name)[0]).name == group


def test_groups_without_and_with_a_rule_of_your_own():
    found = sessions_in("/a", "#12 dev", "#12 test", "#15 search", "Login: dev", "login: test")
    assert shape(group_sessions(found, Labels(PATTERN))["/a"]) == [
        ("#12", ["#12 dev", "#12 test"]), ("", ["#15 search"]), ("", ["Login: dev"]), ("", ["login: test"])]
    # The rule replaces the built-in one, and names keep their spelling
    own = Labels(re.compile("^[^:]+(?=:)", re.I))
    assert shape(group_sessions(found, own)["/a"])[0] == ("Login", ["Login: dev", "login: test"])


def test_groups_made_by_hand():
    found = sessions_in("/a", "fix login bug", "write login tests", "ABC-1 dev", "research")
    labels = Labels(PATTERN)
    labels.put(found[0], " Login  page ")
    # One is enough for a header, since it was asked for
    assert shape(group_sessions(found, labels)["/a"])[0] == ("Login page", ["fix login bug"])
    labels.put(found[1], "login page")
    labels.put(found[3], "abc-1")
    assert shape(group_sessions(found, labels)["/a"]) == [
        ("ABC-1", ["ABC-1 dev", "research"]), ("Login page", ["fix login bug", "write login tests"])]
    # Renaming, restarting and resuming keep it: one of the two ids is enough
    renamed = [Session("other", found[0].session_id, "x", "/a", Status.DONE), Session(found[1].id, "other", "y", "/a", Status.DONE)]
    assert [labels.of(s).key for s in renamed] == ["LOGIN PAGE"] * 2
    labels.put(found[0], "")
    assert not labels.of(found[0]).name
    # By hand comes before the name, and the name's own group needs no entry
    labels.put(found[2], "Login page")
    assert labels.of(found[2]).manual
    labels.put(found[2], "abc-1")
    assert labels.of(found[2]).name == "ABC-1" and not labels.of(found[2]).manual


def test_same_number_in_two_repositories():
    found = sessions_in("/a/shop", "#12 dev", "ABC-2 back") + sessions_in("/a/site", "#12 home", "ABC-2 front")
    sections = make_sections(found, Grouping.GROUP, Labels(PATTERN))
    assert [(s.name, s.project, len(s.sessions)) for s in sections] == [("#12", "/a/shop", 1), ("#12", "/a/site", 1), ("ABC-2", "", 2)]
    assert len({s.id for s in sections}) == 3


def test_a_project_is_a_repository_with_its_worktrees(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    def git(*args, cwd):
        subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=a@b", *args], cwd=cwd, check=True, capture_output=True)
    shop = tmp_path / "shop"
    (shop / "src").mkdir(parents=True)
    git("init", cwd=shop)
    git("commit", "--allow-empty", "-m", "a", cwd=shop)
    inside, outside = shop / ".claude" / "worktrees" / "dev", tmp_path / "elsewhere"
    git("worktree", "add", str(inside), cwd=shop)
    git("worktree", "add", str(outside), cwd=shop)
    for path in (shop, shop / "src", inside, outside, shop / ".claude" / "worktrees" / "gone"):
        assert find_project(str(path)) == str(shop), path
    (tmp_path / "plain").mkdir()
    assert find_project(str(tmp_path / "plain")) == str(tmp_path / "plain")
    # A repository of settings in the home directory
    git("init", cwd=tmp_path)
    assert find_project(str(tmp_path / "plain")) == str(tmp_path / "plain")
    assert find_project(str(tmp_path)) == str(tmp_path) and find_project("") == ""
    # A submodule
    (shop / "lib").mkdir()
    (shop / "lib" / ".git").write_text("gitdir: ../.git/modules/lib\n")
    assert find_project(str(shop / "lib")) == str(shop / "lib")


def test_folder_suggestions(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    for name in ("work/shop/src", "work/site", "work/.hidden", "word"):
        (tmp_path / name).mkdir(parents=True)
    (tmp_path / "work" / "shop.txt").write_text("")
    work = tmp_path / "work"
    known = [str(work / "shop"), str(work / "site")]
    def shown(typed: str) -> list[str]:
        return [short_path(p) for p in suggest(typed, known)]
    assert shown("") == ["~/work/shop", "~/work/site"] and shown("SIT") == ["~/work/site"] and shown("nothing") == []
    assert shown("~/wor") == ["~/word", "~/work"]
    # The folder itself first, then others that start like it or are in it
    assert shown("~/work") == ["~/work"] and shown("~/work/") == ["~/work", "~/work/shop", "~/work/site"]
    assert shown("~/work/SH") == ["~/work/shop"] and shown("~/work/.h") == ["~/work/.hidden"]
    assert shown("/no/such/") == [] and full_path("work") == "" and full_path("~/work/") == str(work)


def test_name_of_a_new_session():
    assert name_of("fix it\nand more") == "fix it" and name_of("--flag") == "flag" and len(name_of("x" * 90)) == 40


@pytest.mark.parametrize("name", zodiac.NAMES)
def test_animal_keeps_its_size(name):
    """Otherwise the text beside it would jump."""
    colours, rows = zodiac.ART[name]
    assert {len(row) for row in rows.split()} <= {10, 20} and len(rows.split()) == 8
    assert set(rows) <= set(colours) | set(".e ")
    for background in ("", "#f7f8f8"):
        for mood in zodiac.Mood:
            for frame in range(60):
                lines = zodiac.draw(name, mood, frame, background, "#8a5a00").split("\n", allow_blank=True)
                assert len(lines) == zodiac.HEIGHT and max(line.cell_len for line in lines) <= zodiac.WIDTH


def test_animal_of_the_year():
    assert zodiac.animal_of(date(2026, 12, 29)) == "horse" and zodiac.animal_of(date(2027, 1, 1)) == "goat"


def test_animal_setting(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text("animal = false")
    assert not config.load_config(path).animal
    path.write_text('animal = "horse"')
    with pytest.raises(config.ConfigError):
        config.load_config(path)


@pytest.mark.parametrize("choice", effects.CHOICES[1:-1])
@pytest.mark.parametrize("palette", [theme.UNKNOWN, replace(theme.LIGHT, background="#f7f8f8"), replace(theme.DARK, background="#16191f")])
def test_effect_keeps_its_size(choice, palette):
    """Otherwise the text beside it would jump."""
    player = effects.Player()
    player.choose(choice)
    for _ in range(280):
        player.tick()
        lines = player.draw("dog", ("12 waiting for you", "回我一下嘛～"), palette).split("\n", allow_blank=True)
        assert [line.cell_len for line in lines] == [player.width("dog", ("12 waiting for you", "回我一下嘛～"))] * effects.HEIGHT


def parts(player, seconds: float) -> list[str]:
    """Clips that play, each once in a row."""
    found: list[str] = []
    for _ in range(round(seconds * clips.FPS)):
        player.tick(1 / clips.FPS)
        if found[-1:] != [player.story.part.clip]:
            found.append(player.story.part.clip)
    return found


def test_the_stage_follows_what_happens():
    player, mood = effects.Player(greets=True), zodiac.Mood
    player.follow(mood.WORKING, frozenset(), set())
    assert parts(player, 8) == ["logo", "bobber-work"]
    player.follow(mood.RESTING, frozenset(), set())
    assert parts(player, 1) == ["bobber-rest"]
    player.follow(mood.WAITING, frozenset("ab"), set())
    assert parts(player, 9) == ["door-arrive", "door-knock"]
    # One answer opens the door, the last one ends the whole queue
    player.follow(mood.WAITING, frozenset("b"), {"a"})
    assert parts(player, 9) == ["door-open", "door-arrive", "door-knock"]
    player.follow(mood.WORKING, frozenset(), {"b"})
    assert parts(player, 12) == ["door-open", "domino", "bobber-work"]
    # No longer waiting, but nothing happened in it: marked as no question, archived, or stopped
    player.follow(mood.WAITING, frozenset("c"), set())
    parts(player, 5)
    player.follow(mood.RESTING, frozenset(), set())
    assert parts(player, 5) == ["bobber-rest"]


@pytest.mark.parametrize("choice", clips.NAMES)
def test_a_chosen_effect_plays_all_of_it_without_a_break(choice):
    player = effects.Player(choice, greets=True)
    count, seen = len(clips.load(choice)["light"]), []
    for _ in range(count * 2):
        seen.append(player.story.shown)
        # Whatever happens meanwhile
        player.follow(zodiac.Mood.WAITING, frozenset("a") if len(seen) % 50 < 25 else frozenset(), {"a"})
        player.tick(1 / clips.FPS)
    assert seen == [(choice, frame) for frame in range(count)] * 2


@pytest.mark.parametrize("name", clips.PICTURES)
@pytest.mark.parametrize("which", ["light", "dark"])
def test_pictures_go_with_the_characters(name, which):
    frames = clips.load(name)[which]
    assert len(clips.pictures(name, which).namelist()) == len(frames)
    assert clips.png(name, len(frames) - 1, which).startswith(b"\x89PNG")


def test_letters_of_real_names():
    letters = effects.Letters([("修复登录 bug", 0), ("retry", 1)], "Bug 登顶")
    # Same letters whatever their case; what the pile lacks is made new
    assert sorted(item.sign for i, item in enumerate(letters.letters) if i in letters.taken) == ["B", "g", "u", "登"]
    assert [sign for sign, *_ in letters.cast] == ["顶"]
    # No two letters share a place, before or after some are taken
    for taken in (set(), set(letters.taken)):
        places = [(row, letters.letters[i].slot + right) for i, row in letters.rows(taken).items()
                  for right in range(effects.cell_len(letters.letters[i].sign))]
        assert len(places) == len(set(places))


def test_broken_effect_state_is_ignored(tmp_path):
    path = tmp_path / "state.json"
    path.write_text('{"gone": [["ok", 3]], "effect": 7}')
    state = config.State(path)
    assert state.effect == ""


@pytest.mark.parametrize("name", zodiac.NAMES)
def test_a_sleeping_animal_is_the_same_one_with_closed_eyes(name):
    awake = [row if len(row) == zodiac.PICTURE_WIDTH else row + row[::-1] for row in zodiac.ART[name][1].split()]
    asleep = effects.close_eyes(awake)
    assert [re.sub("[^.]", "#", row) for row in asleep] == [re.sub("[^.]", "#", row.replace("e", "#")) for row in awake]
    lines = [eye for row in asleep for eye in re.findall("e+", row)]
    # One whole line for each eye, not bits of one
    assert lines and {len(line) for line in lines} == {4}
