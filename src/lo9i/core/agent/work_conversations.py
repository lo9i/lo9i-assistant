"""Which conversation works on something outside lo9i, by its link (core/conversation/work_conversations.py), and how
its agent's work there goes."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from lo9i.core import conversations
from lo9i.core.agent.held import HeldRunsMixin
from lo9i.core.agent.threads import ThreadsMixin
from lo9i.core.agent_tasks.service import AgentTaskError
from lo9i.core.conversation import handoffs, queued, work_conversations
from lo9i.core.conversations import Conversation


@dataclass(frozen=True)
class WorkState:
    """How the agent's latest work on a link goes, in the conversation that works on it."""

    thread_id: str
    status: Literal["running", "done", "failed", "stopped"]
    # When it ended, or was asked for while it runs (ISO 8601); "" when that isn't known.
    at: str = ""


class WorkConversationsMixin(ThreadsMixin, HeldRunsMixin):
    async def work_conversation(self, user_id: str, link: str) -> Conversation | None:
        """The conversation that works on `link`; None before there's one, or once it was deleted."""
        thread_id = await work_conversations.current(self._storage.store, user_id, link)
        return await conversations.load(self._storage.store, user_id, thread_id) if thread_id else None

    async def work_thread(self, user_id: str, link: str) -> str | None:
        """The id `work_conversation`'s has or, just asked for and not listed yet, will have."""
        return await work_conversations.current(self._storage.store, user_id, link)

    async def keep_work_conversation(self, user_id: str, link: str, thread_id: str) -> None:
        await work_conversations.keep(self._storage.store, user_id, link, thread_id)

    async def work_state(self, user_id: str, link: str) -> WorkState | None:
        """As the agent's own task says, so a task that outlived a restart of lo9i still counts; None before its agent
        did anything there. The daemon knows too of a run whose task hasn't started yet
        (daemon/work_conversations.py)."""
        store = self._storage.store
        thread_id, asked_at = await work_conversations.asked(store, user_id, link)
        if thread_id is None:
            return None
        if await self.held_messages(user_id, thread_id) or thread_id in await queued.threads(store, user_id):
            return WorkState(thread_id, "running", asked_at)
        handoff = await handoffs.current(store, user_id, thread_id)
        if handoff is None:
            return None
        try:
            last = await self.agent_tasks.last_in(handoff.server, thread_id, handoff.folder)
        except AgentTaskError:
            # Its plugin is off or gone.
            return None
        if last is not None and last.task.started_at >= asked_at:
            return WorkState(thread_id, last.status, last.ended_at or last.task.started_at)
        # Asked for, and no task came of it: it couldn't start.
        return WorkState(thread_id, "failed", asked_at) if asked_at else None

    async def hand_work(self, user_id: str, link: str, command: str, folder: str, new: bool = False) -> str:
        """The conversation to ask for work on `link` in: the one that works on it, or a new one when there's none or
        `new`, handed to the agent `command` in `folder` unless it's with that agent already, which keeps its folder.
        From now on it works on the link. Raises HandoffError as `hand_conversation`, and then nothing changed."""
        existing = None if new else await self.work_conversation(user_id, link)
        thread_id = existing.thread_id if existing else await self.new_thread(user_id)
        handoff = await handoffs.current(self._storage.store, user_id, thread_id)
        if handoff is None or handoff.command != command:
            await self.hand_conversation(user_id, thread_id, command, folder)
        # To the second, as a task's start.
        now = datetime.now(UTC).isoformat(timespec="seconds")
        await work_conversations.keep(self._storage.store, user_id, link, thread_id, now)
        return thread_id
