"""The conversation each plugin's web page, and each of Settings' (core/settings_pages.py), asks the assistant in, from
its Ask card (docs/ask-card.md): a Store record per user and page, named by its plugin or `settings:<tab>`, so the
card's follow-up questions go on there until the user starts a new one. What the page shows comes with each question as
a turn header note, as data from outside, since it may hold what others can name (a Wi-Fi network), unless its plugin
says it's the user's own (core/mcp/page_data.py), as what Settings shows is."""

from collections.abc import Sequence

from langchain_core.messages import AnyMessage, HumanMessage
from langgraph.store.base import BaseStore

from lo9i.core import untrusted
from lo9i.core.attachments import Block
from lo9i.core.conversation import prompts
from lo9i.core.conversation.turn_header import note_block, noted
from lo9i.core.hidden_text import strip_hidden

# What the page says it shows is cut to this many characters: a summary, not the page.
MAX_CONTEXT = 4000

# Set once the conversations asked from a page before their records said so were marked.
_MARKED = ("settings",), "page_conversations_marked"


def _namespace(user_id: str) -> tuple[str, ...]:
    return ("page_conversations", user_id)


async def current(store: BaseStore, user_id: str, page: str) -> str | None:
    """The page's conversation, None before its first question or after a new one was asked for."""
    item = await store.aget(_namespace(user_id), page)
    return item.value["thread_id"] if item else None


async def keep(store: BaseStore, user_id: str, page: str, thread_id: str) -> None:
    await store.aput(_namespace(user_id), page, {"thread_id": thread_id})


async def forget(store: BaseStore, user_id: str, page: str) -> None:
    """The next question starts a new conversation; the one before stays, unlisted as it was."""
    await store.adelete(_namespace(user_id), page)


async def all_marked(store: BaseStore) -> bool:
    return await store.aget(*_MARKED) is not None


async def set_all_marked(store: BaseStore) -> None:
    await store.aput(*_MARKED, {"marked": True})


def started_from(messages: Sequence[AnyMessage]) -> str:
    """The plugin whose page the conversation's first message was asked from, by the note it carries; "" for none."""
    first = next((m for m in messages if isinstance(m, HumanMessage)), None)
    if first is None or isinstance(first.content, str):
        return ""
    before = prompts.load("page_question").partition("{plugin}")[0]
    for text in filter(None, map(noted, first.content)):
        if text.startswith(before):
            return text.removeprefix(before).partition(" ")[0]
    return ""


def note(plugin: str, context: str, own_data: bool = False) -> Block:
    """The question's turn header note: where it was asked, and what the page says it shows, wrapped as data from
    outside unless it's the user's `own_data`, which doesn't taint the run."""
    parts = [prompts.load("page_question").format(plugin=plugin)]
    shown = context.strip()[:MAX_CONTEXT]
    if shown:
        parts.append(_own(shown) if own_data else untrusted.wrap(shown, f"{plugin} page"))
    return note_block("\n\n".join(parts))


def settings_note(name: str, context: str) -> Block:
    """The same for a question from the Settings page of that name: what it shows is lo9i's own and the user's data."""
    asked = prompts.load("settings_question").format(page=name)
    shown = context.strip()[:MAX_CONTEXT]
    return note_block(f"{asked}\n\n{_own(shown)}" if shown else asked)


def _own(shown: str) -> str:
    return f"{prompts.load('page_own_data')}\n{strip_hidden(shown)}"
