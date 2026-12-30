"""Folding, grouping, sorting, pinning and moving by hand."""
from functools import partial

from .claude import Session
from .groups import ARCHIVED, Group, Grouping, Order, Section, move
from .windows import Choice, Picker


class Arranging:
    """Part of the app: the keys that arrange the list."""

    def action_fold(self) -> None:
        if header := self.current_header():
            self.set_folded(header, not self.is_folded(header))
            self.state.save()
            self.reload()

    def action_fold_all(self) -> None:
        """First folds the groups, then everything, then opens it all again."""
        sections = [section for section in self.sections() if section.kind != ARCHIVED]
        groups = [g for s in sections for g in s.groups if g.name]
        # Folded away with its row, the selection would jump; its header takes over
        session, header = self.current_session(), None
        if any(not self.is_folded(g) and not self.is_folded(s) for s in sections for g in s.groups if g.name):
            header = next((g for g in groups if session in g.sessions), None)
            for group in groups:
                self.set_folded(group, True)
        elif any(not self.is_folded(s) for s in sections):
            header = next((s for s in sections if session in s.sessions or self.selected_id() in [g.id for g in s.groups]), None)
            for section in sections:
                self.set_folded(section, True)
        else:
            for one in (*sections, *groups):
                self.set_folded(one, False)
        self.state.save()
        self.reload()
        if header:
            self.select(header.id)

    def action_sort_by(self) -> None:
        self.order = self.order.next
        if self.order == Order.MANUAL and not self.state.places:
            # Nothing was moved yet
            self.order = self.order.next
        self.state.order = str(self.order)
        self.state.save()
        self.reload()

    def action_group_by(self) -> None:
        self.grouping = self.grouping.next
        self.state.grouping = str(self.grouping)
        self.state.save()
        selected = self.current_session()
        if selected:
            # Stay on the same session
            self.show_session(selected)
        self.reload()

    def action_move_to_group(self) -> None:
        """Puts the selected session into a group, or renames the group whose header is selected."""
        if session := self.current_session():
            title = self.text("group.title", name=session.name)
            self.push_screen(Picker(title, "", partial(self.group_choices, session)), partial(self.group_chosen, [session]))
            return
        header = self.current_header()
        is_group = isinstance(header, Group) or header is not None and header.kind == Grouping.GROUP and bool(header.name)
        if not is_group:
            self.notify(self.text("group.select"), severity="warning")
            return
        if not all(self.labels.of(s).manual for s in header.sessions):
            self.notify(self.text("group.automatic"), severity="warning")
            return
        # Also those a filter or the archive hides
        project = header.project
        members = [s for s in self.sessions if project in ("", s.project) and self.labels.of(s).key == header.name.upper()]
        self.push_screen(Picker(self.text("group.rename_title", name=header.name), header.name, partial(self.rename_choices, header.name)),
                         partial(self.group_chosen, members))

    def group_choices(self, session: Session, typed: str) -> list[Choice]:
        now, members = self.labels.of(session), {}
        for other in self.sessions:
            if other.project == session.project and (key := self.labels.of(other).key) and key != now.key:
                members.setdefault(key, []).append(other)
        names = {key: min(self.labels.of(s).name for s in found) for key, found in members.items()}
        choices = [Choice(names[key], names[key], self.text("group.count", n=len(members[key])))
                   for key in sorted(members) if typed.upper() in key]
        # The one that was typed in full comes first
        choices.sort(key=lambda c: c.name.upper() != typed.upper())
        if typed and typed.upper() not in {*members, now.key}:
            choices.append(Choice(self.text("group.new", name=typed), typed))
        if now.manual and not typed:
            choices.append(Choice(self.text("group.take_out", name=now.name)))
        return choices

    def rename_choices(self, old: str, typed: str) -> list[Choice]:
        if typed and typed != old:
            return [Choice(self.text("group.rename", old=old, new=typed), typed)]
        # Not the first, so that Enter alone changes nothing
        return [Choice(self.text("group.keep"), old), Choice(self.text("group.dissolve"), hint=self.text("group.dissolve_hint"))]

    def group_chosen(self, sessions: list[Session], choice: Choice | None) -> None:
        if not choice:
            return
        for session in sessions:
            self.labels.put(session, choice.name)
        self.state.save()
        kept = self.current_session()
        self.show_session(sessions[0])
        self.reload()
        if not kept:
            # The header has a new name
            header = next((h for section in self.sections() for h in (*section.groups, section)
                           if sessions[0] in h.sessions and h.name), None)
            self.select(header.id if header else sessions[0].id)

    def show_session(self, session: Session) -> None:
        """Unfolds what is around it."""
        for section in self.sections():
            for header in (section, *section.groups):
                if session in header.sessions:
                    self.set_folded(header, False)

    def action_place(self, step: int) -> None:
        """Moves the selected session or group up or down."""
        if self.query_text:
            self.notify(self.text("place.filter"), severity="warning")
            return
        selected = self.selected_id()
        if isinstance(self.current_header(), Section):
            self.notify(self.text("place.section"), severity="warning")
        elif places := move(self.sections(), selected, step):
            if self.order != Order.MANUAL:
                self.notify(self.text("place.done"), timeout=4)
            self.order, self.state.places = Order.MANUAL, places
            self.state.order = str(self.order)
            self.state.save()
            self.reload()
            self.select(selected)

    def action_pin(self) -> None:
        session = self.current_session()
        if not session:
            self.notify(self.text("pin.select"), severity="warning")
            return
        known = {s.id for s in self.sessions}
        pinned = [i for i in self.state.pinned if i in known]
        self.state.pinned = [i for i in pinned if i != session.id] if session.id in pinned else [session.id, *pinned]
        # One out of sight is not at the top
        self.state.archived.pop(session.id, None)
        self.state.save()
        self.show_session(session)
        self.reload()
