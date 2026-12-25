"""The checks the assistant scheduled for itself (core/conversation/checks.py): each runs, when due, as a turn in
its conversation with no message from the user, whose header says it's an automatic check and what to look at. The
daemon takes the due ones and sends each once nothing else runs there (daemon/checks.py, daemon/queued.py). The
reply leaves the conversation unread. A conversation handed to an agent, or waiting for the user's answer, gets no
run: the check waits as a note in the turn header of the user's next message there."""

from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

from langchain_core.messages import HumanMessage

from lo9i.core import conversations, i18n
from lo9i.core.agent.conversations import ConversationsMixin
from lo9i.core.agent.runs import RunsMixin
from lo9i.core.agent.session import Session
from lo9i.core.background import short
from lo9i.core.conversation import checks, ended, handoffs, prompts, queued
from lo9i.core.conversation.checks import Check, RanCheck
from lo9i.core.conversation.queued import Queued
from lo9i.core.conversation.turn_header import header_block, note_block
from lo9i.core.events import Cancelled, Error, Event, Held
from lo9i.core.i18n import translatable

# Only the check's label, written for the user: what it checks is the assistant's note to itself, never shown.
_NOTICE = translatable("Automatic check: {label}")
_UNLABELED = translatable("Automatic check")
_NOTICE_CHARS = 160


class ChecksMixin(RunsMixin, ConversationsMixin):
    async def follow_up_checks(self, user_id: str, thread_id: str) -> list[Check]:
        """The conversation's checks still to run, soonest first."""
        return await checks.of_thread(self._storage.store, user_id, thread_id)

    async def ran_checks(self, user_id: str, thread_id: str) -> list[RanCheck]:
        """The conversation's checks that ran, the latest first, after the one running now."""
        now = [check for check in self._running_checks.values() if check.thread_id == thread_id]
        return [*now, *await checks.ran_in(self._storage.store, user_id, thread_id)]

    async def cancel_follow_up_check(self, user_id: str, thread_id: str, check_id: str) -> bool:
        """False when the conversation has no such check."""
        if not any(check.id == check_id for check in await self.follow_up_checks(user_id, thread_id)):
            return False
        await checks.remove(self._storage.store, user_id, check_id)
        self.bus.publish("follow_up_checks")
        return True

    async def queue_due_checks(self, user_id: str, now: datetime) -> list[Check]:
        """The checks due by `now` go to their conversations' queues (core/conversation/queued.py), to run once
        nothing else runs there, and are no longer kept as scheduled. Returns them."""
        store = self._storage.store
        due = await checks.due(store, user_id, now)
        for check in due:
            await queued.add(
                store,
                user_id,
                check.thread_id,
                Queued(check.channel, check.what, check_chain=check.chain, check_label=check.label, check_id=check.id),
            )
            await checks.remove(store, user_id, check.id)
        if due:
            self.bus.publish("follow_up_checks")
        return due

    async def mark_read(self, user_id: str, thread_id: str) -> None:
        async with self._conversations_lock:
            await conversations.mark_unread(self._storage.store, user_id, thread_id, False)

    async def check_notice(self, label: str) -> str:
        """What the apps show for a check's turn, in the language chosen: its label for the user, never what it
        checks."""
        texts = await i18n.chosen(self._storage.store)
        label = short(label.strip(), _NOTICE_CHARS)
        return texts(_NOTICE, label=label) if label else texts(_UNLABELED)

    async def check_back(
        self, session: Session, what: str, chain: int, label: str = "", check_id: str = ""
    ) -> AsyncIterator[Event]:
        """Runs the check; `check_id` is the scheduled one's, which it keeps as it runs."""
        store = self._storage.store
        notice = await self.check_notice(label)
        if await handoffs.current(store, session.user_id, session.thread_id) or await self.pending_approvals(
            session.thread_id
        ):
            # A turn header note, for the model only: it says what to check.
            note = f"{notice}. What you wanted to check: {what}"
            await ended.record(store, session.user_id, session.thread_id, f"check:{chain}", note)
            return
        await self._note_activity(session, notice)
        message = _message(session, what, chain, notice)
        run = self._run(session, {"messages": [message]}, notice=notice)
        async for event in self._recorded(session, check_id or uuid4().hex[:12], label, run):
            yield event
        async with self._conversations_lock:
            await conversations.mark_unread(store, session.user_id, session.thread_id, True)

    async def _recorded(
        self, session: Session, check_id: str, label: str, run: AsyncIterator[Event]
    ) -> AsyncIterator[Event]:
        """The check's run, kept with how it went; not one held while an update installs, which hasn't run. In
        memory while it runs, since a run doesn't outlive the daemon."""
        check = RanCheck(check_id, session.thread_id, label.strip(), _now())
        self._running_checks[check.id] = check
        self.bus.publish("follow_up_checks")
        # Until its run says otherwise: one cut short never does.
        ended: RanCheck | None = replace(check, status="stopped")
        try:
            outcome: RanCheck | None = replace(check, status="done")
            async for event in run:
                if isinstance(event, Error):
                    outcome = replace(check, status="failed", error=event.message)
                elif isinstance(event, Cancelled):
                    outcome = ended
                elif isinstance(event, Held):
                    outcome = None
                yield event
            ended = outcome
        finally:
            del self._running_checks[check.id]
            if ended is None or session.thread_id in self._ended_anonymous:
                self.bus.publish("follow_up_checks")
            else:
                await checks.record_ran(self._storage.store, session.user_id, replace(ended, ended_at=_now()))


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _message(session: Session, what: str, chain: int, notice: str) -> HumanMessage:
    asked = note_block(prompts.load("follow_up_check").format(chain=chain, most=checks.MAX_CHAIN, what=what))
    content: list[str | dict] = [header_block(session.channel, datetime.now(UTC)), asked]
    return HumanMessage(content=content, additional_kwargs={ended.FOLLOW_UP: notice, checks.CHAIN: chain})
