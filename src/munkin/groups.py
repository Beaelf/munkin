"""Turns a flat list of sessions into sections, by project, status or group, and groups inside a project."""
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum

from .claude import Session, Status
from .progress import FINISHED
from .pulls import number

TICKET_NAME = re.compile(r"[A-Z][A-Z0-9]+-\d+", re.I)
# Issue numbers start over in every repository
LOCAL_NAME = re.compile(r"#\d+")


@dataclass(frozen=True)
class Label:
    """The group a session belongs to. Without a name it stands alone."""
    name: str = ""
    # Put there by hand, not found in the name of the session
    manual: bool = False

    @property
    def key(self) -> str:
        return self.name.upper()

    @property
    def is_local(self) -> bool:
        return bool(LOCAL_NAME.fullmatch(self.name))


class Labels:
    """Finds the group of a session: by hand first, then in its name."""

    def __init__(self, pattern: re.Pattern, manual: dict[str, str] | None = None) -> None:
        self.pattern = pattern
        # Session id, short or full -> group name
        self.manual = manual if manual is not None else {}

    def found_in_name(self, session: Session) -> Label:
        found = self.pattern.search(session.name)
        return Label(spell(found.group())) if found else Label()

    def of(self, session: Session) -> Label:
        # The full id survives deleting and resuming, the short one a conversation that starts over
        name = self.manual.get(session.id) or self.manual.get(session.session_id)
        return Label(name, True) if name else self.found_in_name(session)

    def put(self, session: Session, name: str) -> None:
        """An empty name takes the session out again."""
        for key in (session.id, session.session_id):
            self.manual.pop(key, None)
            if key and name and self.found_in_name(session).key != name.upper():
                self.manual[key] = spell(name)


def spell(name: str) -> str:
    name = " ".join(name.split())
    return name.upper() if TICKET_NAME.fullmatch(name) else name


@dataclass
class Group:
    project: str
    # Empty for a session that stands alone
    name: str
    sessions: list[Session]

    @property
    def id(self) -> str:
        return f"{self.project}|{self.name.upper()}"


class Choice(StrEnum):
    @property
    def next(self) -> "Choice":
        every = list(type(self))
        return every[(every.index(self) + 1) % len(every)]


class Grouping(Choice):
    # The values are in the state file of earlier versions
    PROJECT = "path"
    STATUS = "status"
    GROUP = "ticket"


class Order(Choice):
    """Of the sessions inside a group."""
    NAME = "name"
    STATUS = "status"
    RECENT = "recent"
    # As moved by hand
    MANUAL = "manual"


# What needs me first, then what may go wrong unnoticed
SORT_BY_STATUS = (Status.WAITING, Status.MAYBE, Status.FAILED, Status.WORKING, Status.DONE, Status.STOPPED)
ARCHIVED = "archived"
PINNED = "pinned"
# Finished sessions share one section, whatever the outcome
STATUS_ORDER = (Status.WAITING, Status.MAYBE, Status.WORKING, Status.DONE)


@dataclass
class Section:
    kind: str
    # A project, a status or a group; empty for sessions without a group
    key: str
    groups: list[Group] = field(default_factory=list)
    # Of a group: its name, and the project if other projects may have the same one
    name: str = ""
    project: str = ""

    @property
    def id(self) -> str:
        return f"{self.kind}:{self.key}"

    @property
    def sessions(self) -> list[Session]:
        return [s for g in self.groups for s in g.sessions]


def sort_key(session: Session, order: Order, places: dict[str, int] | None = None) -> tuple:
    """`places` is where each session was put by hand; one that came since is on top, where it is seen."""
    by_name = (session.name.lower(), session.id)
    if order == Order.MANUAL:
        return (places or {}).get(session.id, -1), *by_name
    if order == Order.STATUS:
        return SORT_BY_STATUS.index(session.status), *by_name
    if order == Order.RECENT:
        return -session.since.timestamp() if session.since else 0, *by_name
    return by_name


def group_name(sessions: list[Session], labels: Labels) -> str:
    """Of spellings that only differ in case, the one that comes first, whatever the order of the list."""
    return min(labels.of(s).name for s in sessions)


def group_sessions(sessions: list[Session], labels: Labels, order: Order = Order.NAME, places: dict[str, int] | None = None,
                   is_urgent: Callable[[list[Session]], bool] = lambda _: False) -> dict[str, list[Group]]:
    """Groups by project. Projects keep their place whatever the order, so the list does not jump as a whole.

    A group found in the names gets no header for a single session. Groups always come before sessions that stand alone.
    Both parts are in the chosen order, a group by its first session. By status, what is `is_urgent` leads its part.
    """
    projects: dict[str, dict[str, list[Session]]] = {}
    for session in sorted(sessions, key=lambda s: sort_key(s, order, places)):
        projects.setdefault(session.project, {}).setdefault(labels.of(session).key, []).append(session)
    result = {}
    for project in sorted(projects):
        with_header, alone = [], []
        for key, found in projects[project].items():
            if key and (len(found) > 1 or labels.of(found[0]).manual):
                with_header.append(Group(project, group_name(found, labels), found))
            else:
                alone += found
        if order == Order.NAME:
            with_header.sort(key=lambda g: g.name.upper())
            alone.sort(key=lambda s: (not labels.of(s).name, labels.of(s).key))
        parts = with_header, [Group(project, "", [s]) for s in alone]
        if order != Order.NAME:
            by_status = order == Order.STATUS
            for part in parts:
                part.sort(key=lambda g: (by_status and not is_urgent(g.sessions), sort_key(g.sessions[0], order, places)))
        result[project] = parts[0] + parts[1]
    return result


def make_sections(sessions: list[Session], grouping: Grouping, labels: Labels, order: Order = Order.NAME,
                  places: dict[str, int] | None = None, is_urgent: Callable[[list[Session]], bool] = lambda _: False) -> list[Section]:
    if grouping == Grouping.PROJECT:
        grouped = group_sessions(sessions, labels, order, places, is_urgent)
        return [Section(grouping, project, groups) for project, groups in grouped.items()]
    found: dict[str, Section] = {}
    for session in sorted(sessions, key=lambda s: sort_key(s, order, places)):
        project = ""
        if grouping == Grouping.STATUS:
            key = Status.DONE if session.status in FINISHED else session.status
        else:
            label = labels.of(session)
            project = session.project if label.is_local else ""
            key = f"{label.key} {project}".strip()
        section = found.setdefault(key, Section(grouping, key, project=project))
        section.groups.append(Group(session.project, "", [session]))
    if grouping == Grouping.STATUS:
        return [found[status] for status in STATUS_ORDER if status in found]
    for section in found.values():
        section.name = group_name(section.sessions, labels)
    return [found[key] for key in sorted(found, key=lambda k: (not k, k))]


def move(sections: list[Section], selected: str, step: int) -> list[str] | None:
    """Swaps a session or a group with its neighbour. Returns every id in the new order, or None at an edge."""
    for section in sections:
        units = section.groups
        for at, group in enumerate(units):
            ids = [s.id for s in group.sessions]
            if group.name and selected in ids:
                here, there = ids.index(selected), ids.index(selected) + step
                if not 0 <= there < len(ids):
                    return None
                group.sessions[here], group.sessions[there] = group.sessions[there], group.sessions[here]
            elif selected == group.id if group.name else selected in ids:
                # Groups stay above sessions that stand alone
                if not 0 <= at + step < len(units) or bool(units[at + step].name) != bool(group.name):
                    return None
                units[at], units[at + step] = units[at + step], units[at]
            else:
                continue
            return [s.id for one in sections for s in one.sessions]
    return None


def matches(session: Session, query: str, status_names: dict[Status, str], group: str = "") -> bool:
    """Every word must match: `s:` status, `a:` agent, `o:` result, a link or number a pull request, the rest name or group."""
    named = f"{session.name} {group}".lower()
    for word in query.lower().split():
        kind, _, value = word.partition(":")
        if word.startswith("https://"):
            link = word.rstrip("/")
            # Also the page of its commits or files
            fits = any(link == p.lower() or link.startswith(f"{p.lower()}/") for p in session.pulls) or link in session.prompt.lower()
        elif kind == "s":
            fits = value in session.status or value in status_names[session.status].lower()
        elif kind == "a":
            fits = value in session.agent.lower()
        elif kind == "o":
            fits = bool(session.result) and value in session.result.lower()
        elif re.fullmatch(r"[#!]\d+", word):
            fits = any(name.startswith(word) for name in (*map(number, session.pulls), *named.split()))
        elif kind == "n":
            fits = value in named or value in session.prompt.lower()
        else:
            fits = word in named
        if not fits:
            return False
    return True
