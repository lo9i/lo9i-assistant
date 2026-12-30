"""How the user laid out the cards of each of Settings' tabs (docs/page-cards.md), as a plugin's page has its own
(core/mcp/page_cards.py): their order, each one's width in columns and whether it's collapsed. One Store record per
tab, so two apps changing different tabs never undo each other; no record: the tab's own layout."""

from langgraph.store.base import BaseStore

from lo9i.core.mcp.page_cards import PageCard

# Far more tabs than Settings has.
_MAX = 100


def _namespace(user_id: str) -> tuple[str, ...]:
    return ("settings_cards", user_id)


async def load(store: BaseStore, user_id: str) -> dict[str, list[PageCard]]:
    """The cards of each tab the user laid out, in their order, by the tab's id."""
    items = await store.asearch(_namespace(user_id), limit=_MAX)
    return {item.key: [PageCard.model_validate(card) for card in item.value["cards"]] for item in items}


async def save(store: BaseStore, user_id: str, tab: str, cards: list[PageCard]) -> None:
    await store.aput(_namespace(user_id), tab, {"cards": [card.model_dump() for card in cards]})


async def reset(store: BaseStore, user_id: str, tab: str) -> None:
    """Back to the tab's own layout."""
    await store.adelete(_namespace(user_id), tab)
