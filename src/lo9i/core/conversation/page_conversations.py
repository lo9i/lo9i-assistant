"""The conversation each plugin's web page asks the assistant in, from its Ask card (docs/ask-card.md): a Store record
per user and plugin, so the card's follow-up questions go on there until the user starts a new one. What the page
shows comes with each question as a turn header note, as data from outside, since it may hold what others can name (a
Wi-Fi network), unless its plugin says it's the user's own (core/mcp/page_data.py)."""

from langgraph.store.base import BaseStore

from lo9i.core import untrusted
from lo9i.core.attachments import Block
from lo9i.core.conversation import prompts
from lo9i.core.conversation.turn_header import note_block
from lo9i.core.hidden_text import strip_hidden

# What the page says it shows is cut to this many characters: a summary, not the page.
MAX_CONTEXT = 4000


def _namespace(user_id: str) -> tuple[str, ...]:
    return ("page_conversations", user_id)


async def current(store: BaseStore, user_id: str, plugin: str) -> str | None:
    """The page's conversation, None before its first question or after a new one was asked for."""
    item = await store.aget(_namespace(user_id), plugin)
    return item.value["thread_id"] if item else None


async def keep(store: BaseStore, user_id: str, plugin: str, thread_id: str) -> None:
    await store.aput(_namespace(user_id), plugin, {"thread_id": thread_id})


async def forget(store: BaseStore, user_id: str, plugin: str) -> None:
    """The next question starts a new conversation; the one before stays, listed as any other."""
    await store.adelete(_namespace(user_id), plugin)


def note(plugin: str, context: str, own_data: bool = False) -> Block:
    """The question's turn header note: where it was asked, and what the page says it shows, wrapped as data from
    outside unless it's the user's `own_data`, which doesn't taint the run."""
    parts = [prompts.load("page_question").format(plugin=plugin)]
    shown = context.strip()[:MAX_CONTEXT]
    if shown:
        parts.append(_own(shown) if own_data else untrusted.wrap(shown, f"{plugin} page"))
    return note_block("\n\n".join(parts))


def _own(shown: str) -> str:
    return f"{prompts.load('page_own_data')}\n{strip_hidden(shown)}"
