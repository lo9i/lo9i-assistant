"""Which of Settings' cards the user collapsed to their title bar. A Store record per collapsed card, so two apps
changing different cards at once never undo each other; an expanded one has none."""

from langgraph.store.base import BaseStore

# Far more than Settings has.
_MAX = 500


def _namespace(user_id: str) -> tuple[str, ...]:
    return ("settings_cards", user_id)


async def collapsed(store: BaseStore, user_id: str) -> list[str]:
    """The collapsed cards' ids."""
    return sorted(item.key for item in await store.asearch(_namespace(user_id), limit=_MAX))


async def collapse(store: BaseStore, user_id: str, card: str, on: bool) -> None:
    """`on` False expands it."""
    if on:
        await store.aput(_namespace(user_id), card, {"collapsed": True})
    else:
        await store.adelete(_namespace(user_id), card)
