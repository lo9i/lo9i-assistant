"""The checks the assistant scheduled for itself (core/conversation/checks.py): each runs, when due, as a turn in
its conversation with no message from the user, whose header says it's an automatic check and what to look at. The
daemon takes the due ones and sends each once nothing else runs there (daemon/checks.py, daemon/queued.py). The
reply leaves the conversation unread. A conversation handed to an agent, or waiting for the user's answer, gets no
run: the check waits as a note in the turn header of the user's next message there."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime

from langchain_core.messages import HumanMessage

from lo9i.core import conversations, i18n
from lo9i.core.agent.conversations import ConversationsMixin
from lo9i.core.agent.runs import RunsMixin
from lo9i.core.agent.session import Session
from lo9i.core.background import short
from lo9i.core.conversation import checks, ended, handoffs, prompts, queued
from lo9i.core.conversation.checks import Check
from lo9i.core.conversation.queued import Queued
from lo9i.core.conversation.turn_header import header_block, note_block
from lo9i.core.events import Event
from lo9i.core.i18n import translatable

_NOTICE = translatable("Automatic check: {what}")
_NOTICE_CHARS = 160


class ChecksMixin(RunsMixin, ConversationsMixin):
    async def follow_up_checks(self, user_id: str, thread_id: str) -> list[Check]:
        """The conversation's checks still to run, soonest first."""
        return await checks.of_thread(self._storage.store, user_id, thread_id)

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
                store, user_id, check.thread_id, Queued(check.channel, check.what, check_chain=check.chain)
            )
            await checks.remove(store, user_id, check.id)
        if due:
            self.bus.publish("follow_up_checks")
        return due

    async def mark_read(self, user_id: str, thread_id: str) -> None:
        async with self._conversations_lock:
            await conversations.mark_unread(self._storage.store, user_id, thread_id, False)

    async def check_notice(self, what: str) -> str:
        """What the apps show for a check's turn, in the language chosen."""
        texts = await i18n.chosen(self._storage.store)
        return texts(_NOTICE, what=short(what, _NOTICE_CHARS))

    async def check_back(self, session: Session, what: str, chain: int) -> AsyncIterator[Event]:
        store = self._storage.store
        notice = await self.check_notice(what)
        if await handoffs.current(store, session.user_id, session.thread_id) or await self.pending_approvals(
            session.thread_id
        ):
            await ended.record(store, session.user_id, session.thread_id, f"check:{chain}", notice)
            return
        await self._note_activity(session, notice)
        message = _message(session, what, chain, notice)
        async for event in self._run(session, {"messages": [message]}, notice=notice):
            yield event
        async with self._conversations_lock:
            await conversations.mark_unread(store, session.user_id, session.thread_id, True)


def _message(session: Session, what: str, chain: int, notice: str) -> HumanMessage:
    asked = note_block(prompts.load("follow_up_check").format(chain=chain, most=checks.MAX_CHAIN, what=what))
    content: list[str | dict] = [header_block(session.channel, datetime.now(UTC)), asked]
    return HumanMessage(content=content, additional_kwargs={ended.FOLLOW_UP: notice, checks.CHAIN: chain})
