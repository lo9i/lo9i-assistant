"""Questions asked from a plugin's web page or one of Settings', in its Ask card (docs/ask-card.md): each page has a
conversation of its own (core/conversation/page_conversations.py), which its questions go on in, never the inbox, and
which the apps leave out of their lists of conversations."""

from collections.abc import AsyncIterator, Sequence
from datetime import UTC, datetime

from lo9i.core import conversations, settings_pages
from lo9i.core.agent.messaging import MessagingMixin
from lo9i.core.agent.session import Session
from lo9i.core.attachments import Attachment, Block
from lo9i.core.conversation import page_conversations
from lo9i.core.events import Event
from lo9i.core.i18n import said
from lo9i.core.mcp import page_data, servers

__all__ = ["PageQuestionError", "PageQuestionsMixin"]


class PageQuestionError(Exception):
    """There's no such page to ask from."""


class PageQuestionsMixin(MessagingMixin):
    async def page_conversation(self, user_id: str, page: str) -> str | None:
        """The conversation the page's questions go on in, None until its first one or once it was deleted."""
        store = self._storage.store
        thread_id = await page_conversations.current(store, user_id, page)
        if thread_id is None or await conversations.load(store, user_id, thread_id) is None:
            return None
        return thread_id

    async def page_question_thread(self, user_id: str, page: str) -> str:
        """Where the page's next question goes: its conversation, or a new one kept as its. Raises PageQuestionError
        for a plugin without a page, or a page Settings doesn't have."""
        await self._require_page(page)
        if (current := await self.page_conversation(user_id, page)) is not None:
            return current
        store = self._storage.store
        thread_id = await conversations.start_on_page(store, user_id, page, datetime.now(UTC).isoformat())
        await page_conversations.keep(store, user_id, page, thread_id)
        return thread_id

    async def mark_page_conversations(self, user_id: str) -> int:
        """Marks the conversations asked from a page before their records said so, once. Returns how many were."""
        store = self._storage.store
        if await page_conversations.all_marked(store):
            return 0
        marked = 0
        for conversation in await conversations.recent(store, user_id):
            if conversation.page:
                continue
            state = await self._graph.aget_state({"configurable": {"thread_id": conversation.thread_id}})
            if plugin := page_conversations.started_from(state.values.get("messages", [])):
                async with self._conversations_lock:
                    await conversations.mark_page(store, user_id, conversation.thread_id, plugin)
                marked += 1
        await page_conversations.set_all_marked(store)
        return marked

    async def new_page_conversation(self, user_id: str, page: str) -> None:
        """The page's next question starts a new conversation; the one before stays."""
        await page_conversations.forget(self._storage.store, user_id, page)

    async def ask_from_page(
        self, session: Session, page: str, question: str, context: str, attachments: Sequence[Attachment] = ()
    ) -> AsyncIterator[Event]:
        """The question, with its files, as any message of the page's conversation, its turn header saying where it
        was asked and what the page shows, as data from outside unless it's one of Settings' or the plugin says it's
        the user's own. A conversation handed to an agent gets it there, as any message."""
        asked_from = [await _note(page, context)]
        async for event in self.send(session, question, attachments, asked_from=asked_from):
            yield event

    async def _require_page(self, page: str) -> None:
        if not settings_pages.is_one(page):
            return await self._require_plugin_page(page)
        if settings_pages.name_of(page) is None:
            raise PageQuestionError(said("No page named {name}.", name=page))

    async def _require_plugin_page(self, plugin: str) -> None:
        try:
            server = await servers.load(self._storage.store, plugin)
        except servers.McpServerError as e:
            raise PageQuestionError(said("No plugin named {name}.", name=plugin)) from e
        if not server.page_command:
            raise PageQuestionError(said("{name} has no page.", name=plugin))


async def _note(page: str, context: str) -> Block:
    if name := settings_pages.name_of(page):
        return page_conversations.settings_note(name, context)
    return page_conversations.note(page, context, await page_data.is_own(page))
