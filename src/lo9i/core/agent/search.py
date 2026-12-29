import logging

from lo9i.core.agent.conversations import Conversation, ConversationsMixin

logger = logging.getLogger(__name__)

# The shortest search looked for in messages: one letter starts most of their words.
_MESSAGE_SEARCH_MIN = 2


class SearchMixin(ConversationsMixin):
    """Keeps the message search index (core/conversation/search.py) in step with conversations."""

    async def index_messages(self, user_id: str) -> int:
        """Indexes the messages of conversations saved before search existed, or whose last run
        wasn't indexed. Returns how many messages were added."""
        added = 0
        for thread_id in await self._saved_threads(user_id):
            added += await self._index_thread(user_id, thread_id)
        return added

    async def conversations_containing(self, user_id: str, text: str) -> list[str]:
        """The ids of the conversations whose messages hold every word of `text`, each as a word's start."""
        return await self._storage.search.threads_with(user_id, text)

    async def conversations_page(
        self, user_id: str, query: str = "", offset: int = 0, limit: int | None = None, *, chats: bool = False
    ) -> list[Conversation]:
        """The conversations whose title holds `query` or whose messages hold its words, newest activity first, from
        `offset`: at most `limit`, all of them with None. `chats` leaves out the inbox and plugin pages'."""
        listed = await self.list_conversations(user_id)
        if chats:
            listed = [c for c in listed if not c.inbox and not c.page]
        matching = await self._matching_conversations(user_id, listed, query.strip())
        return matching[offset : None if limit is None else offset + limit]

    async def _matching_conversations(self, user_id: str, listed: list[Conversation], query: str) -> list[Conversation]:
        if not query:
            return listed
        said_in = await self.conversations_containing(user_id, query) if len(query) >= _MESSAGE_SEARCH_MIN else []
        found, words = set(said_in), query.lower()
        return [c for c in listed if words in c.title.lower() or c.thread_id in found]

    async def _index_after_run(self, user_id: str, thread_id: str) -> None:
        """A failure leaves the conversation as it is; its messages are indexed after its next run."""
        try:
            await self._index_thread(user_id, thread_id)
        except Exception:
            logger.exception("Couldn't index the messages of conversation %s", thread_id)

    async def _index_thread(self, user_id: str, thread_id: str) -> int:
        state = await self._graph.aget_state({"configurable": {"thread_id": thread_id}})
        return await self._storage.search.add(user_id, thread_id, state.values.get("messages", []))
