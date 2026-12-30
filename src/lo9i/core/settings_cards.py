"""How the user laid out the cards of each of the app's pages, Settings' tabs included (docs/page-cards.md), as a
plugin's page has its own (core/mcp/page_cards.py): their order, each one's width in columns and whether it's collapsed.
One Store record per page (`tab`), so two apps changing different ones never undo each other; no record: the page's own
layout. Home's is kept with its sections."""

import re

from langgraph.store.base import BaseStore

from lo9i.core.mcp.page_cards import PageCard

# Far more than the app has.
_MAX = 100
# Chat's list as cards: a card per conversation.
_CONVERSATIONS = "conversation-cards"


def _namespace(user_id: str) -> tuple[str, ...]:
    return ("settings_cards", user_id)


async def load(store: BaseStore, user_id: str) -> dict[str, list[PageCard]]:
    """The cards of each page the user laid out, in their order, by the page's id."""
    items = await store.asearch(_namespace(user_id), limit=_MAX)
    return {item.key: [PageCard.model_validate(card) for card in item.value["cards"]] for item in items}


async def save(store: BaseStore, user_id: str, tab: str, cards: list[PageCard]) -> None:
    await store.aput(_namespace(user_id), tab, {"cards": [card.model_dump() for card in cards]})


async def reset(store: BaseStore, user_id: str, tab: str) -> None:
    """Back to the page's own layout."""
    await store.adelete(_namespace(user_id), tab)


async def forget_conversation(store: BaseStore, user_id: str, thread_id: str) -> None:
    """Its card in Chat's list, whose name says which conversation it was."""
    item = await store.aget(_namespace(user_id), _CONVERSATIONS)
    if item is None:
        return
    cards = [card for card in item.value["cards"] if card["id"] != conversation_card(thread_id)]
    if len(cards) < len(item.value["cards"]):
        await store.aput(_namespace(user_id), _CONVERSATIONS, {"cards": cards})


def conversation_card(thread_id: str) -> str:
    """A conversation's name as a card, as the web app names it (`cardName` in lib/chat/cardLayout.ts)."""
    return "c" + re.sub(r"[^A-Za-z0-9_-]", "_", thread_id)[-63:]
