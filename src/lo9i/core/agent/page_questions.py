"""Questions asked from a plugin's web page, in its Ask card (docs/ask-card.md): each page has a conversation of its
own (core/conversation/page_conversations.py), which its questions go on in, never the inbox."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime

from langchain_core.messages import HumanMessage

from lo9i.core import conversations
from lo9i.core.agent.messaging import MessagingMixin
from lo9i.core.agent.session import Session
from lo9i.core.conversation import handoffs, page_conversations, turn_header
from lo9i.core.events import Event
from lo9i.core.i18n import said
from lo9i.core.mcp import servers

__all__ = ["PageQuestionError", "PageQuestionsMixin"]


class PageQuestionError(Exception):
    """The plugin has no page to ask from."""


class PageQuestionsMixin(MessagingMixin):
    async def page_conversation(self, user_id: str, plugin: str) -> str | None:
        """The conversation the page's questions go on in, None until its first one or once it was deleted."""
        store = self._storage.store
        thread_id = await page_conversations.current(store, user_id, plugin)
        if thread_id is None or await conversations.load(store, user_id, thread_id) is None:
            return None
        return thread_id

    async def page_question_thread(self, user_id: str, plugin: str) -> str:
        """Where the page's next question goes: its conversation, or a new one kept as its. Raises PageQuestionError
        for a plugin without a page."""
        await self._require_page(plugin)
        thread_id = await self.page_conversation(user_id, plugin) or conversations.new_id(user_id)
        await page_conversations.keep(self._storage.store, user_id, plugin, thread_id)
        return thread_id

    async def new_page_conversation(self, user_id: str, plugin: str) -> None:
        """The page's next question starts a new conversation; the one before stays."""
        await page_conversations.forget(self._storage.store, user_id, plugin)

    async def ask_from_page(self, session: Session, plugin: str, question: str, context: str) -> AsyncIterator[Event]:
        """The question as a message of the page's conversation, its turn header saying where it was asked and what
        the page shows. A conversation handed to an agent gets it there, as any message."""
        await self._note_activity(session, question)
        handoff = await handoffs.current(self._storage.store, session.user_id, session.thread_id)
        if handoff is not None:
            events = self._to_agent(session, handoff, question, [], [])
        else:
            notes = [*await self._header_notes(session, question), page_conversations.note(plugin, context)]
            header = turn_header.header_block(session.channel, datetime.now(UTC))
            message = HumanMessage([header, *notes, {"type": "text", "text": question}])
            events = self._run(session, {"messages": [message]}, text=question)
        async for event in events:
            yield event
        self._title_in_background(session)

    async def _require_page(self, plugin: str) -> None:
        try:
            server = await servers.load(self._storage.store, plugin)
        except servers.McpServerError as e:
            raise PageQuestionError(said("No plugin named {name}.", name=plugin)) from e
        if not server.page_command:
            raise PageQuestionError(said("{name} has no page.", name=plugin))
