"""Turns a flat list of sessions into sections, by project, status or group, and groups inside a project."""
import re
from dataclasses import dataclass, field
from enum import StrEnum

from .claude import Session, Status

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


# What needs me first, then what may go wrong unnoticed
SORT_BY_STATUS = (Status.WAITING, Status.MAYBE, Status.FAILED, Status.WORKING, Status.DONE, Status.STOPPED)
ARCHIVED = "archived"
# Finished sessions share one section, whatever the outcome
FINISHED = (Status.DONE, Status.FAILED, Status.STOPPED)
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


def sort_key(session: Session, order: Order) -> tuple:
    by_name = (session.name.lower(), session.id)
    if order == Order.STATUS:
        return SORT_BY_STATUS.index(session.status), *by_name
    if order == Order.RECENT:
        return -session.since.timestamp() if session.since else 0, *by_name
    return by_name


def group_name(sessions: list[Session], labels: Labels) -> str:
    """Of spellings that only differ in case, the one that comes first, whatever the order of the list."""
    return min(labels.of(s).name for s in sessions)


def group_sessions(sessions: list[Session], labels: Labels, order: Order = Order.NAME) -> dict[str, list[Group]]:
    """Groups by project. Projects keep their place whatever the order, so the list does not jump as a whole.

    A group found in the names gets no header for a single session. By name, groups come before sessions that stand
    alone. In any other order both mix, each group at the place of its first session, so that nothing which needs me
    hides below something finished.
    """
    projects: dict[str, dict[str, list[Session]]] = {}
    for session in sorted(sessions, key=lambda s: sort_key(s, order)):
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
        result[project] = with_header + [Group(project, "", [s]) for s in alone]
        if order != Order.NAME:
            result[project].sort(key=lambda g: sort_key(g.sessions[0], order))
    return result


def make_sections(sessions: list[Session], grouping: Grouping, labels: Labels, order: Order = Order.NAME) -> list[Section]:
    if grouping == Grouping.PROJECT:
        return [Section(grouping, project, groups) for project, groups in group_sessions(sessions, labels, order).items()]
    found: dict[str, Section] = {}
    for session in sorted(sessions, key=lambda s: sort_key(s, order)):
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


def matches(session: Session, query: str, status_names: dict[Status, str], group: str = "") -> bool:
    """Every word must match: `s:` by status, anything else by name or group."""
    for word in query.lower().split():
        if word.startswith("s:"):
            if word[2:] not in session.status and word[2:] not in status_names[session.status].lower():
                return False
        elif word.removeprefix("n:") not in f"{session.name} {group}".lower():
            return False
    return True
