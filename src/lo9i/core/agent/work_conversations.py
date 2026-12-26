"""Which conversation works on something outside lo9i, by its link (core/conversation/work_conversations.py)."""

from lo9i.core import conversations
from lo9i.core.agent.base import ServiceBase
from lo9i.core.conversation import work_conversations
from lo9i.core.conversations import Conversation


class WorkConversationsMixin(ServiceBase):
    async def work_conversation(self, user_id: str, link: str) -> Conversation | None:
        """The conversation that works on `link`; None before there's one, or once it was deleted."""
        thread_id = await work_conversations.current(self._storage.store, user_id, link)
        return await conversations.load(self._storage.store, user_id, thread_id) if thread_id else None

    async def keep_work_conversation(self, user_id: str, link: str, thread_id: str) -> None:
        await work_conversations.keep(self._storage.store, user_id, link, thread_id)
