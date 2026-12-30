"""New sessions, names, earlier sessions, the archive, stopping and taking out of the list."""
import os
from collections.abc import Callable
from datetime import datetime
from functools import partial

from rich.text import Text
from textual import work

from . import claude, history, progress
from .claude import ClaudeError, Session, Status, find_project
from .folders import short_path
from .groups import ARCHIVED, Grouping, Label, Section
from .new_session import Draft, NewSession
from .progress import FINISHED
from .session_list import STATUS_ICON
from .windows import Choice, ClearPicker, Dialog, Picker

# A second Ctrl+X within this time deletes, as in Claude's own view
DELETE_SECONDS = 2
# Names listed before a whole group is deleted
MAX_NAMES = 10
# Folders offered for a new session
MAX_FOLDERS = 8
# A new name takes a moment to arrive in the list
RENAME_SECONDS = 20


class Managing:
    """Part of the app: the keys that manage sessions."""

    def action_rename(self) -> None:
        session = self.current_session()
        if not session:
            # The name of a group is changed where it was given
            self.action_move_to_group()
        elif session.is_shell or session.waiting_for:
            self.notify(self.text("shell.no_claude" if session.is_shell else "rename.dialog"), severity="warning")
        else:
            def choices(typed: str) -> list[Choice]:
                if not typed or typed == session.name:
                    return [Choice(self.text("group.keep"))]
                return [Choice(self.text("group.rename", old=session.name, new=typed), typed)]
            self.push_screen(Picker(self.text("rename.title"), session.name, choices, self.text("rename.placeholder")),
                             partial(self.rename_chosen, session))

    @work
    async def rename_chosen(self, session: Session, choice: Choice | None) -> None:
        if not choice or not choice.name:
            return
        if await self.deliver_text(session, f"/rename {choice.name}"):
            self.renamed[session.id] = session.name, choice.name, datetime.now()
            self.keep_new_names(self.sessions)
            self.reload()

    def keep_new_names(self, sessions: list[Session]) -> None:
        for session in sessions:
            old, new, since = self.renamed.get(session.id, ("", "", datetime.now()))
            if session.name == old and (datetime.now() - since).total_seconds() < RENAME_SECONDS:
                session.name = new
            elif session.name != new:
                self.renamed.pop(session.id, None)

    @work(thread=True, exclusive=True, group="history")
    def action_history(self) -> None:
        try:
            found = history.list_past()
        except (ClaudeError, OSError, ValueError) as error:
            self.call_from_thread(self.notify, str(error), severity="error", markup=False)
            return
        self.call_from_thread(self.show_history, found)

    def show_history(self, found: list[history.Past]) -> None:
        if len(self.screen_stack) > 1:
            # Another window was opened while the files were read
            return
        if not found:
            self.notify(self.text("history.none"))
            return
        by_id = {past.session_id: past for past in found}

        def choices(typed: str) -> list[Choice]:
            words = typed.lower().split()
            fitting = [p for p in found if all(w in f"{p.name} {self.group_of_past(p)} {p.project}".lower() for w in words)]
            return [Choice(p.name, p.session_id, f"{short_path(p.project)}   {self.text('history.ago', age=self.age(p.since))}")
                    for p in fitting]

        def chosen(choice: Choice | None) -> None:
            if choice:
                self.restore(by_id[choice.name])
        self.push_screen(Picker(self.text("history.title", n=len(found)), "", choices, self.text("history.search")), chosen)

    def group_of_past(self, past: history.Past) -> str:
        return self.state.groups.get(past.session_id, "")

    @work(thread=True)
    def restore(self, past: history.Past) -> None:
        # The folder may be gone, as a worktree is once its session was deleted
        folder = next((place for place in (past.cwd, past.project) if os.path.isdir(place)), "")
        try:
            if not folder:
                raise ClaudeError(self.text("history.no_folder", path=past.cwd))
            # Before the command: the list may show it before that ends
            self.restored.add(past.session_id)
            with self.command_lock:
                new_id = claude.resume(past.session_id, folder)
        except (ClaudeError, OSError) as error:
            self.restored.discard(past.session_id)
            self.call_from_thread(self.notify, self.text("history.failed", reason=str(error)), severity="error", timeout=15, markup=False)
            return
        self.call_from_thread(self.came_back, new_id, past)

    def came_back(self, new_id: str, past: history.Past) -> None:
        self.wanted = new_id
        self.notify(self.text("history.done", name=past.name), timeout=5, markup=False)
        self.refresh_sessions()

    def action_clear(self) -> None:
        found = progress.leftovers(self.sessions, self.ticket_of, self.pulls.get, datetime.now().astimezone(), set(self.state.pinned))
        if not found:
            self.notify(self.text("clear.none"))
            return

        def chosen(ids: list[str] | None) -> None:
            # Some may have started again while the window was open
            self.delete([s for s in self.sessions if s.id in (ids or ()) and s.status in FINISHED])
        self.push_screen(ClearPicker(found), chosen)

    @work(thread=True)
    def run_command(self, command: Callable[..., None], *args: str) -> None:
        try:
            with self.command_lock:
                command(*args)
        except (ClaudeError, OSError) as error:
            # Claude Code explains why it refused, for example unpushed work
            self.call_from_thread(self.notify, str(error), severity="error", timeout=15, markup=False)
        self.call_from_thread(self.refresh_sessions)

    def action_stop(self) -> None:
        if session := self.current_session():
            self.drop_terminal(session.id)
            self.run_command(claude.stop, session.id)

    def action_archive(self) -> None:
        """Puts sessions out of sight without stopping or deleting them, or takes one out again."""
        session, header = self.current_session(), self.current_header()
        if session and self.is_archived(session):
            del self.state.archived[session.id]
            self.state.save()
            self.notify(self.text("archive.back", name=session.name), timeout=3, markup=False)
            self.reload()
            return
        if header and header.id == f"{ARCHIVED}:":
            return
        # A group only loses what is finished; one session is the user's own call
        chosen = [session] if session else [s for s in header.sessions if s.status in FINISHED] if header else []
        if not chosen:
            self.notify(self.text("archive.none"), severity="warning")
            return
        kept = len(header.sessions) - len(chosen) if header else 0
        known = {s.id for s in self.sessions}
        before = {i: look for i, look in self.state.archived.items() if i in known}
        self.state.archived = before | {s.id: self.look(s) for s in chosen}
        self.last_archived = [s.id for s in chosen]
        self.state.save()
        self.notify(self.text("archive.done", n=len(chosen)) + (self.text("archive.kept", n=kept) if kept else ""), timeout=5)
        self.reload()

    def action_stop_or_delete(self) -> None:
        """Ctrl+X as in Claude's own view: stop, and delete when pressed again. On a header: delete all of it."""
        if armed := self.armed:
            self.disarm()
            self.delete([armed])
        elif session := self.current_session():
            self.armed = session
            self.armed_timer = self.set_timer(DELETE_SECONDS, self.disarm)
            if session.live:
                self.action_stop()
            self.draw_keys()
        else:
            self.action_remove()

    def disarm(self) -> None:
        if self.armed:
            self.armed = None
            self.armed_timer.stop()
            self.draw_keys()

    def delete(self, sessions: list[Session]) -> None:
        for session in sessions:
            self.drop_terminal(session.id)
            self.run_command(claude.remove, session.id)
        if sessions:
            self.notify(self.text("remove.done", n=len(sessions)), timeout=5)

    def action_remove(self) -> None:
        self.disarm()
        session, header = self.current_session(), self.current_header()
        if session:
            sessions, title, body = [session], self.text("remove.title", name=session.name), Text()
        elif header:
            sessions = header.sessions
            title = self.text("remove.group", name=self.header_title(header), n=len(sessions))
            body = Text("\n".join(f"{STATUS_ICON[s.status]} {s.name}" for s in sessions[:MAX_NAMES]) + "\n")
            if len(sessions) > MAX_NAMES:
                body.append(self.text("remove.more", n=len(sessions) - MAX_NAMES) + "\n")
            if active := sum(s.needs_me or s.status == Status.WORKING for s in sessions):
                body.append(self.text("remove.active", n=active) + "\n", style=self.palette.urgent)
            body.append("\n")
        else:
            return

        def done(confirmed: bool | None) -> None:
            if confirmed:
                self.delete(sessions)
        self.push_screen(Dialog(title, body.append(self.text("remove.body")), self.text("confirm")), done)

    def action_new(self) -> None:
        header = self.current_header()
        session = self.current_session() or (header.sessions[0] if header else None)
        # Above several groups, only the header of one says which is meant
        is_section = isinstance(header, Section) and header.kind != Grouping.GROUP
        group = self.labels.of(session) if session and not is_section else Label()
        places = [session.project, session.cwd] if is_section and session else [session.cwd, session.project] if session else []
        # A worktree may be gone
        folder = next((place for place in places if os.path.isdir(place)), os.getcwd())
        home = find_project(folder)

        def group_in(where: str) -> Label:
            """Another project has its own groups; only a list by group shows them as one."""
            is_shared = self.grouping == Grouping.GROUP and not group.is_local
            return group if is_shared or find_project(where) == home else Label()

        def title(where: str) -> str:
            found = group_in(where)
            return self.text("new.group", name=found.name) if found.manual else ""

        # A name found in names is written into the new one too, so that others see it
        prefix = f"{group.name} " if group.name and not group.manual else ""
        draft = Draft(self.unsent or prefix, folder, prefix=prefix)

        def closed(is_start: bool | None) -> None:
            if is_start:
                self.unsent = ""
                self.start_session(draft, group_in(draft.folder))
            else:
                self.unsent = draft.prompt if draft.prompt.strip() != prefix.strip() else ""
        self.push_screen(NewSession(draft, self.known_folders(folder), title), closed)

    def known_folders(self, first: str) -> list[str]:
        """Where sessions run or were started before, the latest first."""
        latest = sorted(self.sessions, key=lambda s: s.since.timestamp() if s.since else 0, reverse=True)
        found = [first, *self.state.folders, *(place for s in latest for place in (s.project, s.cwd))]
        return [place for place in dict.fromkeys(found) if os.path.isdir(place)][:MAX_FOLDERS]

    @work(thread=True)
    def start_session(self, draft: Draft, group: Label) -> None:
        try:
            if draft.command:
                new_id = claude.start_shell(draft.command, draft.prefix + draft.command, draft.folder)
            else:
                new_id = claude.start(draft.prompt.strip(), draft.folder, draft.model, draft.permission, draft.agent)
        except (ClaudeError, OSError) as error:
            self.call_from_thread(self.start_failed, draft, str(error))
            return
        self.call_from_thread(self.started, new_id, draft, group.name)
        self.call_from_thread(self.refresh_sessions)

    def start_failed(self, draft: Draft, reason: str) -> None:
        # Pressing the key again brings the text back
        self.unsent = self.unsent or draft.prompt
        self.notify(self.text("new.failed", reason=reason), severity="error", timeout=15, markup=False)

    def started(self, new_id: str, draft: Draft, group: str) -> None:
        self.state.folders = [draft.folder, *(f for f in self.state.folders if f != draft.folder)][:MAX_FOLDERS]
        if new_id and group:
            self.labels.put(Session(new_id, "", claude.name_of(draft.prompt.strip()), "", Status.WORKING), group)
        self.state.save()
