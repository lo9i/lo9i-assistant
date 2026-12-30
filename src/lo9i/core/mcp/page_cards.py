"""How the user laid out the cards of a plugin's web page (docs/page-cards.md): their order, each one's width in
columns, whether it's folded and the column it was left in, as Home's sections have. One Store record per user, plugin
and layout (`key`: a plugin's page may have more than one grid of cards), so saving one never touches another. No
record: the page's own layout."""

from langgraph.store.base import BaseStore
from pydantic import BaseModel, Field

from lo9i.core.home.model import MAX_COLUMNS, MOST_COLUMNS

# A layout's key and a card's id, as the page names them.
NAME = r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$"
MAX_CARDS = 100


class PageCard(BaseModel):
    id: str = Field(pattern=NAME)
    # 0 for the width the page gives it.
    columns: int = Field(0, ge=0, le=MAX_COLUMNS)
    # Folded down to its header.
    collapsed: bool = False
    # The column (from 1) the user left it in, on a page of `of_columns`; 0 for the grid to choose, as it does on a page
    # with another number of them.
    column: int = Field(default=0, ge=0, le=MOST_COLUMNS)
    of_columns: int = Field(default=0, ge=0, le=MOST_COLUMNS)


def _namespace(user_id: str, plugin: str) -> tuple[str, ...]:
    return ("page_cards", user_id, plugin)


async def load(store: BaseStore, user_id: str, plugin: str, key: str) -> list[PageCard] | None:
    """The cards in the user's order, None while the page has its own layout."""
    item = await store.aget(_namespace(user_id, plugin), key)
    return [PageCard.model_validate(card) for card in item.value["cards"]] if item else None


async def save(store: BaseStore, user_id: str, plugin: str, key: str, cards: list[PageCard]) -> None:
    await store.aput(_namespace(user_id, plugin), key, {"cards": [card.model_dump() for card in cards]})


async def reset(store: BaseStore, user_id: str, plugin: str, key: str) -> None:
    """Back to the page's own layout."""
    await store.adelete(_namespace(user_id, plugin), key)
