import asyncio
import logging
from datetime import UTC, datetime

from lo9i.core import conversations
from lo9i.core.agent.locking import LockingMixin
from lo9i.core.agent.titles import TitlesMixin
from lo9i.core.anonymous import is_anonymous
from lo9i.core.conversation.epochs import archive

logger = logging.getLogger(__name__)


class ArchiveMixin(LockingMixin, TitlesMixin):
    """Turns a conversation that is being left into an episode and memory updates."""

    def _archive_in_background(self, thread_id: str, user_id: str) -> None:
        """Never an anonymous one: nothing learns from it."""
        if is_anonymous(thread_id):
            return
        task = asyncio.create_task(self._archive(thread_id, user_id))
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    async def _archive(self, thread_id: str, user_id: str) -> None:
        try:
            async with self._thread_lock(thread_id):
                await self._archive_locked(thread_id, user_id)
        except Exception:
            logger.exception("Couldn't archive conversation %s", thread_id)

    async def _archive_locked(self, thread_id: str, user_id: str) -> None:
        """Archives only what came after the last archive, so a conversation resumed and left
        again doesn't repeat an episode."""
        store = self._storage.store
        state = (await self._graph.aget_state({"configurable": {"thread_id": thread_id}})).values
        record = await conversations.load(store, user_id, thread_id)
        after = record.archived_upto if record else 0
        if not await archive(state, store, user_id, thread_id, datetime.now(UTC), after):
            return
        logger.info("Archived conversation %s; its memory is digested next", thread_id)
        async with self._conversations_lock:
            await conversations.mark_archived(store, user_id, thread_id, len(state.get("messages", [])))
        await self._retitle(user_id, thread_id, state.get("messages", []))
