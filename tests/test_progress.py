"""How far the work is, what may be cleared away, and what is asked from other commands."""
import re
from datetime import date, datetime, timedelta

import pytest

from munkin import history, notify, progress, pulls, tickets
from munkin.claude import Session, Status
from munkin.groups import Grouping, Labels, Order, make_sections, matches, move
from munkin.lookup import Lookup
from munkin.pulls import Pull, PullState
from munkin.tickets import Ticket

NOW = datetime(2026, 12, 30, 12).astimezone()
TODAY = NOW.date()
LABELS = Labels(re.compile(r"[A-Z]+-\d+", re.I))


def one(name: str, status: Status = Status.DONE, days: float = 0, **more) -> Session:
    return Session(name, f"full-{name}", name, "/work/shop", status, since=NOW - timedelta(days=days), **more)


@pytest.mark.parametrize("ticket, session, urgent", [
    (None, one("a", Status.WAITING, 4), (None, 4)), (None, one("a", Status.WAITING, 2), (None, 0)),
    (None, one("a", Status.DONE, 9), (None, 0)), (Ticket("Doing"), one("a", Status.DONE, 9), (None, 9)),
    (Ticket("Done", closed=True), one("a", Status.WAITING, 9), (None, 0)), (Ticket("Doing"), one("a", Status.WORKING, 9), (None, 0)),
    (Ticket(due=TODAY + timedelta(2)), one("a"), (2, 0)), (Ticket(due=TODAY + timedelta(3)), one("a"), (None, 0)),
    (Ticket(due=TODAY - timedelta(5)), one("a"), (-5, 0)), (Ticket(due=TODAY, closed=True), one("a"), (None, 0)),
])
def test_what_lies_still_or_is_due(ticket, session, urgent):
    found = progress.measure([session], ticket, lambda _: None, NOW)
    assert (found.due_in, found.still) == urgent and found.is_urgent == (urgent != (None, 0))


def test_work_only_lies_still_when_all_of_it_does():
    sessions = [one("a", Status.WAITING, 9), one("b", Status.DONE, 1)]
    assert progress.measure(sessions, None, lambda _: None, NOW).still == 0
    assert progress.measure([], None, lambda _: None, NOW).still == 0


def test_what_may_be_cleared_away():
    merged = {"m4": Pull("", PullState.MERGED, NOW - timedelta(4)), "m1": Pull("", PullState.MERGED, NOW - timedelta(1)),
              "o": Pull("", PullState.READY)}
    known = {"closed": Ticket("Released", closed=True), "open": Ticket("Doing"), "waits": Ticket("Released", closed=True)}
    sessions = [
        one("closed"), one("open", days=8, pulls=("m4",)), one("waits", Status.WAITING),
        one("works", Status.WORKING, 20), one("maybe", Status.MAYBE, 20),
        one("merged", pulls=("m4",)), one("just", pulls=("m4", "m1")), one("half", pulls=("m4", "o")),
        one("old", Status.STOPPED, 9), one("new", days=6), one("pinned", days=30)]
    found = progress.leftovers(sessions, lambda s: known.get(s.name), merged.get, NOW, {"pinned"})
    assert [(f.session.name, f.is_sure, f.reason) for f in found] == [
        ("closed", True, "clear.ticket"), ("merged", True, "clear.merged"),
        ("old", False, "clear.old"), ("open", False, "clear.old_ticket")]


@pytest.mark.parametrize("raw, state", [
    ({"state": "MERGED"}, "merged"), ({"state": "CLOSED"}, "closed"), ({"state": "OPEN", "isDraft": True}, "draft"),
    ({"state": "OPEN", "statusCheckRollup": [{"conclusion": "SUCCESS"}, {"state": "SUCCESS"}, {"conclusion": "SKIPPED"}]}, "ready"),
    ({"state": "OPEN", "statusCheckRollup": [{"conclusion": "SUCCESS"}, {"conclusion": "", "status": "IN_PROGRESS"}]}, "pending"),
    ({"state": "OPEN", "statusCheckRollup": [{"conclusion": "FAILURE"}, {"conclusion": ""}]}, "failed"),
    ({"state": "OPEN", "reviewDecision": "REVIEW_REQUIRED"}, "pending"),
    ({"state": "OPEN", "reviewDecision": "CHANGES_REQUESTED"}, "failed"),
    ({"state": "OPEN", "reviewDecision": "APPROVED", "statusCheckRollup": None}, "ready"),
])
def test_state_of_a_pull_request(raw, state):
    assert pulls.parse(raw).state == state


def test_pull_request_of_the_group_is_the_one_that_needs_me():
    states = {"a": Pull(state=PullState.MERGED), "b": Pull(state=PullState.FAILED), "c": Pull(state=PullState.READY)}
    found = progress.measure([one("x", pulls=("a", "c")), one("y", pulls=("a", "b"))], None, states.get, NOW)
    assert found.pull_state == PullState.FAILED and found.links == ("a", "c", "b")
    assert pulls.number("https://github.com/me/shop/pull/12") == "#12"
    assert pulls.number("https://gitlab.com/me/shop/-/merge_requests/7") == "!7"


def test_ticket_command(tmp_path):
    script = tmp_path / "ticket"
    script.write_text('#!/bin/sh\necho "$#:$1" > "$0.args"\n'
                      'echo \'{"status": "In  review", "due": "2027-01-31T00:00", "closed": false}\'\n')
    script.chmod(0o755)
    for command in (f"{script} {{ticket}}", str(script)):
        assert tickets.fetch(command, "A-1; rm x") == Ticket("In review", date(2027, 1, 31), False)
        # One argument, never read by a shell
        assert (tmp_path / "ticket.args").read_text() == "1:A-1; rm x\n"
    for answer in ("no", "[]", '{"closed": "no"}', '{"due": "soon"}', '{"due": 5}'):
        with pytest.raises(tickets.TicketError):
            tickets.parse(answer)
    assert tickets.parse("{}") == Ticket()
    with pytest.raises(tickets.TicketError):
        tickets.fetch("/no/such/command", "A-1")


def test_lookup_keeps_what_it_knows():
    answers, asked = {"a": 1, "b": 2}, []

    def fetch(key):
        asked.append(key)
        return answers.get(key)
    lookup = Lookup(fetch, 0, lambda value: value == 2)
    assert lookup.refresh(["a", "b", "b"]) and sorted(asked) == ["a", "b"]
    answers.clear()
    # The final one is not asked again, and no answer does not wipe out the last
    assert not lookup.refresh(["a", "b"]) and sorted(asked) == ["a", "a", "b"] and lookup.get("a") == 1
    slow = Lookup(fetch, 60)
    slow.refresh(["c"])
    slow.refresh(["c"])
    assert asked.count("c") == 1


@pytest.mark.parametrize("query, found", [
    ("#304", True), ("#30", True), ("#4", False), ("!304", False), ("https://github.com/me/shop/pull/304/files", True),
    ("https://github.com/me/shop/pull/30", False), ("https://example.com/spec", True), ("a:review", True), ("a:tester", False),
    ("o:", True), ("o:merged", True), ("o:failed", False), ("n:spec", True), ("spec", False),
    ("s:done a:review deploy", True), ("s:done nope", False),
])
def test_filters(query, found):
    session = one("ABC-1 deploy", pulls=("https://github.com/me/shop/pull/304",), agent="reviewer", result="Merged it",
                  prompt="Read https://example.com/spec")
    assert matches(session, query, dict.fromkeys(Status, "x")) == found
    assert not matches(one("ABC-1"), "o:", dict.fromkeys(Status, "x"))


def order(sessions, places, chosen=Order.MANUAL, **more):
    places = {name: at for at, name in enumerate(places)}
    return make_sections(sessions, Grouping.PROJECT, LABELS, chosen, places, **more)


def ids(sections):
    return [s.id for section in sections for s in section.sessions]


def test_moving_by_hand():
    sessions = [one(name) for name in ("A-1 x", "A-1 y", "b", "c")]
    names = ["A-1 x", "A-1 y", "b", "c"]
    # Inside its group, never out of it
    assert move(order(sessions, names), "A-1 y", -1) == ["A-1 y", "A-1 x", "b", "c"]
    assert move(order(sessions, names), "A-1 y", 1) is None
    # Alone, but not above a group; nor the group below it
    assert move(order(sessions, names), "c", -1) == ["A-1 x", "A-1 y", "c", "b"]
    assert move(order(sessions, names), "b", -1) is None and move(order(sessions, names), "/work/shop|A-1", 1) is None
    assert move(order(sessions, names), "c", 1) is None and move(order(sessions, names), "gone", 1) is None
    # A group past another one
    more = [*sessions, one("B-1 x"), one("B-1 y")]
    assert move(order(more, [*names[:2], "B-1 x", "B-1 y", "b", "c"]), "/work/shop|B-1", -1) == ["B-1 x", "B-1 y", *names]
    # One that came since is on top of those that stand alone
    assert ids(order([*sessions, one("new")], names)) == ["A-1 x", "A-1 y", "new", "b", "c"]


def test_urgent_work_comes_first_by_status_only():
    sessions = [one("A-1 x"), one("A-1 y"), one("B-1 x", Status.WAITING), one("B-1 y"), one("c", Status.WAITING)]

    def is_urgent(found):
        return found[0].name.startswith("A-1")
    assert ids(order(sessions, [], Order.STATUS, is_urgent=is_urgent)) == ["A-1 x", "A-1 y", "B-1 x", "B-1 y", "c"]
    assert ids(order(sessions, [], Order.STATUS)) == ["B-1 x", "B-1 y", "A-1 x", "A-1 y", "c"]


def test_notification_cannot_command_the_terminal():
    bad = "x\x1b]0;evil\x07\ny;z"
    for env, start in (({"TERM_PROGRAM": "ghostty"}, "\x1b]777;notify;"), ({"TERM_PROGRAM": "iTerm.app"}, "\x1b]9;"),
                       ({"TERM": "xterm-kitty"}, "\x1b]99;")):
        shown = notify.sequence(bad, bad, env)
        assert shown.startswith(start) and "\n" not in shown and "\x1b]0" not in shown
    assert notify.sequence("t;1", "b", {"TERM_PROGRAM": "ghostty"}) == "\x1b]777;notify;t,1;b\x1b\\"
    assert not notify.sequence("t", "b", {"TERM_PROGRAM": "zed"})
    assert not notify.sequence("t", "b", {"TERM_PROGRAM": "ghostty", "TMUX": "1"})


def test_system_gets_names_as_arguments(fake, monkeypatch):
    monkeypatch.setattr(notify.sys, "platform", "darwin")
    notify.show_with_system('-e "quit"', "body")
    assert fake.notified().splitlines()[-2:] == [' -e "quit"', " body"]


def test_past_conversations(fake):
    folder = fake.home / "projects" / "p"
    write = {"old": '{"cwd":"/work/shop"}\n{"type":"custom-title","customTitle":"ABC-88 payments"}\n{"lastPrompt":"go on"}',
             "bare": '{"cwd":"/work/site","lastPrompt":"look at this\\nplease"}',
             "script": '{"cwd":"/x","lastPrompt":"a","entrypoint":"sdk-cli"}',
             "empty": "", "broken": "[1]\nnot json"}
    for name, text in write.items():
        (folder / f"{name}.jsonl").write_text(text)
    found = {p.session_id: (p.name, p.project) for p in history.list_past()}
    assert found == {"old": ("ABC-88 payments", "/work/shop"), "bare": ("look at this", "/work/site")}
