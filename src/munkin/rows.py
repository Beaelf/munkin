"""What stands in each row of the list, and how the work of a group stands."""
import re
from datetime import datetime

from rich.cells import cell_len
from rich.style import Style
from rich.text import Text
from textual import work

from . import progress, pulls, tickets
from .claude import Session, Status
from .folders import cut_path
from .groups import ARCHIVED, PINNED, Group, Grouping, Section
from .parts import ON_CLICK, styled
from .progress import Progress
from .pulls import PullState
from .session_list import ROW_WIDTH, SPINNER, STATUS_ICON, spread
from .tickets import Ticket, TicketError


class Rows:
    """Part of the app: writes the rows."""

    def age(self, since: datetime | None) -> str:
        if not since:
            return ""
        minutes = int((datetime.now().astimezone() - since).total_seconds() // 60)
        if minutes < 1:
            return self.text("age.now")
        if minutes < 60:
            return self.text("age.minutes", n=minutes)
        return self.text("age.hours", n=minutes // 60) if minutes < 24 * 60 else self.text("age.days", n=minutes // 1440)

    def session_line(self, session: Session, indent: int, group: str = "") -> Text:
        # The header already shows what groups it, if that is in the name
        found = self.labels.found_in_name(session)
        is_shown = group and found.key == group.upper()
        name = re.sub(re.escape(found.name), "", session.name, count=1, flags=re.I).strip(" -:：·") if is_shown else ""
        name = name or session.name
        style = self.status_style[session.status]
        left = Text(" " * indent)
        left.append(STATUS_ICON[session.status], style=Style(color=style, meta={SPINNER: session.status == Status.WORKING})).append(" ")
        left.append(name, style="" if session.needs_me or session.status == Status.WORKING else self.palette.muted)
        # Inside a group its header says how the work stands
        how = self.progress_of([session])
        right = self.facts(how, 1) if not is_shown else Text()
        if right:
            right.append("  ")
        if how.still and not is_shown:
            style = self.palette.urgent
        return spread(left, right.append(f"{self.text(f'status.{session.status}')} {self.age(session.since)}".strip(), style=style))

    # ---- how the work stands ----

    def ticket_name(self, session: Session) -> str:
        name = self.labels.of(session).name
        return name if self.config.ticket_command and not name.startswith("-") and self.config.ticket_pattern.fullmatch(name) else ""

    def ticket_of(self, session: Session) -> Ticket | None:
        return self.tickets.get(self.ticket_name(session))

    def progress_of(self, sessions: list[Session]) -> Progress:
        shown = [s for s in sessions if not self.is_archived(s)]
        return progress.measure(shown, self.ticket_of(shown[0]) if shown else None, self.pulls.get, datetime.now().astimezone())

    def pull_fact(self, how: Progress) -> Text:
        """Above the session on the right: a click opens it. In the list one would open it by accident."""
        fact, state = Text(), how.pull_state
        if state is None:
            return fact
        if len(how.links) == 1:
            words = f"{pulls.number(how.links[0])} {self.text(f'pull.{state}')}".strip()
        elif state == PullState.MERGED:
            words = self.text("pull.all_merged")
        else:
            # Of many, only those that are not over are worth a word
            count = {one: sum(p.state == one for p in how.pulls) for one in (PullState.FAILED, PullState.READY, PullState.PENDING)}
            open_ones = [f"{n} {self.text(f'pull.{one}')}" for one, n in count.items() if n]
            words = " · ".join([self.text("pull.count", n=len(how.links)), *open_ones])
        colour = {PullState.FAILED: self.palette.urgent, PullState.READY: self.palette.accent}.get(state, self.palette.muted)
        return fact.append(words, style=Style(color=colour, meta={ON_CLICK: "app.open_pull"}))

    def title_line(self, session: Session | None, header: Section | Group | None) -> Text:
        """Above the right side: the whole name of what is selected, then what the list has no room for."""
        name = session.name if session else self.header_title(header) if header else ""
        rest = []
        how = self.progress_of([session] if session else header.sessions if header and header.name else [])
        if session:
            rest.append(styled(self.text(f"status.{session.status}"), self.status_style[session.status]))
            if how.ticket and how.ticket.status:
                rest.append(styled(f"{self.ticket_name(session)} {how.ticket.status}", self.palette.muted))
        if pull := self.pull_fact(how):
            rest.append(pull)
        # Without enough room the end is cut, not the name
        return Text("   ", no_wrap=True, overflow="ellipsis").join([Text(name, style="bold"), *rest])

    def facts(self, how: Progress, room: int = 100) -> Text:
        """How a piece of work stands. What does not fit goes, the least important first. `room` 1 is for a row of its own."""
        found = []
        if how.due_in is not None:
            days = how.due_in
            key = "due.over" if days < 0 else f"due.{days}" if days < 2 else "due.days"
            found.append(styled(self.text(key, n=abs(days)), self.palette.urgent))
        if how.still and room > 1:
            found.append(styled(self.text("still", n=how.still), self.palette.urgent))
        if room > 1 and how.ticket and how.ticket.status:
            style = self.palette.muted if how.ticket.closed else self.palette.accent
            # What matters first when there is no room, but read first
            if sum(cell_len(f.plain) + 2 for f in found) + cell_len(how.ticket.status) <= room:
                found.insert(0, styled(how.ticket.status, style))
        while room > 1 and found and sum(cell_len(f.plain) + 2 for f in found) - 2 > room:
            found.pop()
        return Text("  ").join(found)

    @work(thread=True)
    def look_up(self, links: list[str], names: list[str]) -> None:
        # The list is there long before the first answer
        changed = [self.pulls.refresh(links), self.tickets.refresh(names)]
        if any(changed):
            self.call_from_thread(self.looked_up)

    def looked_up(self) -> None:
        if self.is_drawn:
            self.reload()

    def fetch_ticket(self, name: str) -> Ticket | None:
        try:
            return tickets.fetch(self.config.ticket_command, name)
        except TicketError as error:
            if not self.ticket_error:
                # Once is enough to know that the command does not work
                self.ticket_error = str(error)
                self.call_from_thread(self.notify, self.text("ticket.failed", name=name, reason=str(error)), severity="warning",
                                      timeout=15, markup=False)
            return None

    def header_line(self, header: Section | Group) -> Text:
        waiting = sum(s.needs_me for s in header.sessions)
        working = sum(s.status is Status.WORKING for s in header.sessions)
        is_section, folded = isinstance(header, Section), self.is_folded(header)
        # A status names itself, and the rows of an open section show who is waiting
        shows_state = header.kind in (Grouping.PROJECT, Grouping.GROUP, PINNED) and folded if is_section else True
        if waiting and shows_state:
            right = Text(self.text("group.waiting", n=waiting), style=self.palette.wait)
        elif working and shows_state:
            # Why a group is above finished sessions, also when it is folded
            right = Text(self.text("top.working", n=working), style=self.palette.accent)
        elif is_section and header.kind in (Grouping.PROJECT, PINNED) and not folded:
            right = Text()
        else:
            right = Text(self.text("group.count", n=len(header.sessions)), style=self.palette.muted)
        arrow = "▸ " if folded else "▾ "
        title = self.header_title(header)
        if is_section:
            title = cut_path(title, ROW_WIDTH - 4 - cell_len(right.plain))
            left = styled(f" {arrow}", self.palette.muted).append(title, style="bold")
            if header.kind in (Grouping.PROJECT, ARCHIVED):
                left.stylize(self.palette.muted)
        else:
            left = styled(f"   {arrow}", self.palette.muted).append(title, style="bold")
        if header.name:
            room = ROW_WIDTH - cell_len(left.plain) - cell_len(right.plain) - 4
            if room > 1 and (facts := self.facts(self.progress_of(header.sessions), room)):
                left.append("  ").append(facts)
        return spread(left, right)
