"""How far the work of a few sessions is: what is overdue, what lies still, and what can be cleared away. No interface."""
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .claude import Session, Status
from .pulls import OVER, Pull, PullState
from .tickets import Ticket

STALE_DAYS = 3
DUE_DAYS = 3
# A merge may still be followed by something, for example a release
MERGED_DAYS = 3
OLD_DAYS = 7
FINISHED = (Status.DONE, Status.FAILED, Status.STOPPED)


@dataclass(frozen=True)
class Progress:
    """Of one piece of work: a group, or a session that stands alone."""
    ticket: Ticket | None = None
    # Days until it is due, below zero once it is overdue. None if that is far off or unknown
    due_in: int | None = None
    # Days without any move, 0 while that is no reason to worry
    still: int = 0
    links: tuple[str, ...] = ()
    pulls: tuple[Pull, ...] = field(default=())

    @property
    def is_urgent(self) -> bool:
        return self.due_in is not None or self.still > 0

    @property
    def pull_state(self) -> PullState | None:
        """Of several pull requests, the one that needs me most."""
        states = list(PullState)
        return min((p.state for p in self.pulls), key=states.index, default=None)


def measure(sessions: list[Session], ticket: Ticket | None, find_pull: Callable[[str], Pull | None], now: datetime) -> Progress:
    links = tuple(dict.fromkeys(url for s in sessions for url in s.pulls))
    pulls = tuple(find_pull(url) or Pull() for url in links)
    is_open = ticket is not None and not ticket.closed
    due_in = (ticket.due - now.date()).days if is_open and ticket.due else None
    if due_in is not None and due_in >= DUE_DAYS:
        due_in = None
    still = 0
    is_waited_for = is_open or ticket is None and any(s.needs_me for s in sessions)
    times = [s.since for s in sessions]
    if is_waited_for and all(times) and times and not any(s.status == Status.WORKING for s in sessions):
        days = (now - max(times)).days
        still = days if days >= STALE_DAYS else 0
    return Progress(ticket, due_in, still, links, pulls)


@dataclass(frozen=True)
class Leftover:
    """A session that may be cleared away."""
    session: Session
    # Text key and values
    reason: str
    values: dict[str, int | str]
    # The work is known to be over, not only the session
    is_sure: bool


def leftovers(sessions: list[Session], find_ticket: Callable[[Session], Ticket | None], find_pull: Callable[[str], Pull | None],
              now: datetime, kept: set[str]) -> list[Leftover]:
    """Never one that works, waits for me or is in `kept`."""
    found = []
    for session in sessions:
        if session.status not in FINISHED or session.id in kept:
            continue
        ticket = find_ticket(session)
        pulls = [find_pull(url) or Pull() for url in session.pulls]
        merged = [p.merged for p in pulls if p.state == PullState.MERGED and p.merged]
        days = (now - session.since).days if session.since else 0
        if ticket and ticket.closed:
            found.append(Leftover(session, "clear.ticket", {"status": ticket.status}, True))
        elif pulls and len(merged) == len(pulls) and now - max(merged) >= timedelta(days=MERGED_DAYS) and not ticket:
            found.append(Leftover(session, "clear.merged", {"n": (now - max(merged)).days}, True))
        elif days >= OLD_DAYS:
            is_over = pulls and all(p.state in OVER for p in pulls)
            reason = "clear.old_ticket" if ticket else "clear.old" if not pulls else "clear.old_over" if is_over else "clear.old_pull"
            found.append(Leftover(session, reason, {"n": days, "status": ticket.status if ticket else ""}, False))
    return sorted(found, key=lambda one: (not one.is_sure, one.session.project, one.session.name.lower()))

