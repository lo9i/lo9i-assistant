"""The end of anonymous conversations (core/anonymous.py): closed or deleted by the user, or left idle for
`settings.anonymous_idle_minutes`, one goes with all it kept (its messages and tool outputs, files, background work and
the coding agents' task records). The daemon looks for idle ones every minute, and at its start for what one cut short
left behind (daemon/anonymous.py)."""

import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

from lo9i.core import checkpoints, conversations, i18n, uploads
from lo9i.core.agent.background_work import BackgroundWorkMixin
from lo9i.core.agent.thread_files import referenced
from lo9i.core.agent.threads import ThreadsMixin
from lo9i.core.agent_tasks.steps import Upload
from lo9i.core.anonymous import is_anonymous, new_id
from lo9i.core.channels.chat import threads as chat_threads
from lo9i.core.config import settings
from lo9i.core.conversation import held, queued
from lo9i.core.conversations import Conversation
from lo9i.core.i18n import translatable
from lo9i.core.outbox import DeliveryError

logger = logging.getLogger(__name__)

# One with work in the background isn't idle, but for this long after its last activity at most.
_LONGEST = timedelta(hours=24)
_ENDED = translatable(
    "The anonymous conversation ended and was deleted. Your next message is an ordinary one: /anon starts another."
)


class AnonymousMixin(ThreadsMixin, BackgroundWorkMixin):
    async def new_anonymous_thread(self, user_id: str) -> str:
        """A new anonymous conversation's id; `new_thread` starts an ordinary one."""
        return new_id(user_id)

    async def delete_conversation(self, user_id: str, thread_id: str) -> None:
        """An anonymous one ends, even with a reply running or before its first message."""
        if is_anonymous(thread_id):
            await self.end_anonymous(user_id, thread_id)
        else:
            await super().delete_conversation(user_id, thread_id)

    async def close_anonymous(self, user_id: str, thread_id: str) -> None:
        """An app closed the conversation, and no other has it open: it ends if it's anonymous, unless a chat channel's
        messages go to it."""
        if is_anonymous(thread_id) and not await chat_threads.channels_in(self._storage.store, user_id, thread_id):
            await self.end_anonymous(user_id, thread_id)

    async def end_anonymous(self, user_id: str, thread_id: str) -> None:
        """Stops all that goes on in the conversation and deletes everything it kept. Nothing runs in it again, and a
        chat channel whose messages went to it is told."""
        self._ended_anonymous.add(thread_id)
        await self.cancel(thread_id)
        # Its run writes as it winds down (what a handed-off agent did, the messages it hadn't taken).
        async with self._thread_lock(thread_id):
            pass
        await self.background_subagents.forget(thread_id)
        files = await self._drop_waiting(user_id, thread_id)
        files += [_saved_at(f) for f in await self.tasks_beside.discard(user_id, thread_id)]
        self.session_approvals.forget(thread_id)
        await self._storage.approvals.forget(thread_id)
        await self._delete_thread(user_id, thread_id, files)
        logger.info("An anonymous conversation ended and was deleted")
        for channel in await chat_threads.channels_in(self._storage.store, user_id, thread_id):
            await self._tell_ended(user_id, channel)

    async def end_idle_anonymous(self, user_id: str, now: datetime) -> int:
        """Ends the ones idle by `now`. Returns how many."""
        idle = [c for c in await conversations.anonymous(self._storage.store, user_id) if await self._idle(c, now)]
        for conversation in idle:
            await self.end_anonymous(user_id, conversation.thread_id)
        return len(idle)

    async def end_unlisted_anonymous(self, user_id: str) -> int:
        """Deletes what's kept of anonymous conversations that aren't listed: the daemon stopped as one was deleted.
        At its start only, when none is starting. Returns how many."""
        listed = {c.thread_id for c in await conversations.anonymous(self._storage.store, user_id)}
        saved = [t for t in await checkpoints.threads(self._storage.checkpointer) if is_anonymous(t)]
        left = [t for t in saved if t not in listed]
        for thread_id in left:
            await self.end_anonymous(user_id, thread_id)
        return len(left)

    async def _idle(self, conversation: Conversation, now: datetime) -> bool:
        thread_id = conversation.thread_id
        if thread_id in self._active_runs or await self._has_waiting(thread_id):
            return False
        work = await self.background_work(settings.owner_id, thread_id)
        last = max(map(_time, [conversation.updated_at, *(w.ended_at for w in work if w.ended_at)]))
        if any(w.status in ("running", "waiting", "scheduled") for w in work):
            return now - last >= _LONGEST
        return now - last >= timedelta(minutes=settings.anonymous_idle_minutes)

    async def _has_waiting(self, thread_id: str) -> bool:
        """A message waits to run there: its turn in the conversation, or the end of an update."""
        store, user_id = self._storage.store, settings.owner_id
        if thread_id in await queued.threads(store, user_id):
            return True
        return any(run.thread_id == thread_id for run in await held.waiting(store, user_id))

    async def _drop_waiting(self, user_id: str, thread_id: str) -> list[Path]:
        """The messages waiting to run there don't. Returns their files, which its history doesn't hold yet."""
        store = self._storage.store
        waiting = (await queued.waiting(store, user_id)).get(thread_id, [])
        files = [_saved_at(upload) for message in waiting for upload in message.files]
        await queued.forget(store, user_id, thread_id)
        for run in await held.waiting(store, user_id):
            if run.thread_id == thread_id:
                files += referenced(held.messages(run.input))
                await held.take(store, user_id, run.id)
        return files

    async def _tell_ended(self, user_id: str, channel: str) -> None:
        """The channel's next message is an ordinary one only once the user was told: until then it goes to another
        anonymous conversation, so nothing they take for anonymous is kept."""
        store = self._storage.store
        try:
            await self.outbox.send(channel, (await i18n.chosen(store))(_ENDED))
        except DeliveryError as e:
            logger.warning("Couldn't tell %s that its anonymous conversation ended: %s", channel, e)
            await chat_threads.go_anonymous(store, user_id, channel, new_id(user_id))
        else:
            await chat_threads.leave_anonymous(store, user_id, channel)


def _saved_at(upload: Upload) -> Path:
    return uploads.absolute(upload["path"])


def _time(at: str) -> datetime:
    time = datetime.fromisoformat(at)
    return time if time.tzinfo else time.replace(tzinfo=UTC)
