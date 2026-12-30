"""Sending numbers and texts to a session."""
from dataclasses import dataclass

from textual import work
from textual.timer import Timer

from . import claude
from .claude import Session, Status
from .i18n import RESTATE_PROMPT

# Time to change your mind after pressing a number
UNDO_SECONDS = 4


@dataclass
class Pending:
    """A number that was pressed but not sent yet."""
    session: Session
    number: int
    timer: Timer


class Answering:
    """Part of the app: the keys that answer."""

    def action_answer(self, number: int) -> None:
        session = self.current_session()
        if not session or session.status != Status.WAITING:
            return
        if session.waiting_for != claude.QUESTION_DIALOG:
            # A number typed into a permission prompt could approve it by accident
            is_permission = bool(session.waiting_for)
            self.notify(self.text("answer.permission" if is_permission else "answer.not_menu"), severity="warning")
            return
        self.finish_pending()
        self.open_terminal(session)
        self.pending = Pending(session, number, self.set_timer(UNDO_SECONDS, self.finish_pending))
        self.go_next_waiting()
        self.draw()

    def finish_pending(self) -> None:
        if not self.pending:
            return
        pending, self.pending = self.pending, None
        pending.timer.stop()
        self.deliver(pending)
        self.draw()

    @work
    async def deliver(self, pending: Pending) -> None:
        """Sends the number only if the session still waits on a question, not on an approval that came up since."""
        transcripts, dismissed = self.transcripts, dict(self.state.dismissed)
        try:
            latest = await self.run_worker(lambda: claude.list_sessions(transcripts, dismissed), thread=True).wait()
        except Exception as error:
            self.notify(str(error), severity="error")
            return
        now = next((s for s in latest if s.id == pending.session.id), None)
        terminal = self.terminals.get(pending.session.id)
        same = now and now.waiting_for == claude.QUESTION_DIALOG and now.message.id == pending.session.message.id
        if not same or not terminal:
            self.notify(self.text("pending.changed", name=pending.session.name), severity="warning")
            return
        terminal.write(str(pending.number))
        self.refresh_sessions()

    def action_undo(self) -> None:
        if self.pending:
            pending, self.pending = self.pending, None
            pending.timer.stop()
            self.select(pending.session.id)
            self.draw()
            self.notify(self.text("pending.cancelled"))
        elif self.last_archived:
            for session_id in self.last_archived:
                self.state.archived.pop(session_id, None)
            self.state.save()
            self.reload()
            self.select(self.last_archived[0])
            self.last_archived = []

    def action_restate(self) -> None:
        session = self.current_session()
        if not session:
            return
        if session.is_shell:
            self.notify(self.text("shell.no_claude"), severity="warning")
        elif session.waiting_for:
            self.notify(self.text("restate.dialog"), severity="warning")
        elif session.status == Status.WORKING:
            self.notify(self.text("restate.busy"), severity="warning")
        else:
            self.send(session, self.config.restate_prompt or RESTATE_PROMPT[self.text.language])

    @work
    async def send(self, session: Session, message: str) -> None:
        await self.deliver_text(session, message)

    async def deliver_text(self, session: Session, message: str) -> bool:
        sent = await self.open_terminal(session).send_message(message)
        if not sent:
            self.notify(self.text("send.draft"), severity="warning")
        return sent

    def action_dismiss(self) -> None:
        session = self.current_session()
        if session and session.status == Status.MAYBE:
            self.state.dismissed[session.id] = session.message.id
            self.state.save()
            session.status = Status.DONE
            self.reload()
