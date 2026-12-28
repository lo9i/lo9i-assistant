"""The layout the user gave the cards of a plugin's web page (docs/page-cards.md). The page can't call the daemon: it
asks the web app around it, which calls these for the plugin it shows, so a page reaches only its own layouts."""

from typing import Annotated

from fastapi import FastAPI, HTTPException, Path
from pydantic import BaseModel, Field

from lo9i.core.agent import AssistantService, PageCardsError
from lo9i.core.config import settings
from lo9i.core.i18n import message
from lo9i.core.mcp.page_cards import MAX_CARDS, NAME, PageCard

Key = Annotated[str, Path(pattern=NAME)]


class PageCards(BaseModel):
    """None while the page has its own layout."""

    cards: list[PageCard] | None


class PageCardsChange(BaseModel):
    """Every card, in order."""

    cards: list[PageCard] = Field(max_length=MAX_CARDS)


def add_page_card_routes(app: FastAPI, service: AssistantService) -> None:
    @app.get("/pages/{name}/cards/{key}")
    async def page_cards(name: str, key: Key) -> PageCards:
        return PageCards(cards=await service.page_cards(settings.owner_id, name, key))

    @app.put("/pages/{name}/cards/{key}")
    async def save_page_cards(name: str, key: Key, body: PageCardsChange) -> PageCards:
        """404: the plugin has no page."""
        try:
            await service.save_page_cards(settings.owner_id, name, key, body.cards)
        except PageCardsError as e:
            raise HTTPException(404, message(e)) from e
        return PageCards(cards=body.cards)

    @app.delete("/pages/{name}/cards/{key}")
    async def reset_page_cards(name: str, key: Key) -> PageCards:
        """Back to the page's own layout."""
        await service.reset_page_cards(settings.owner_id, name, key)
        return PageCards(cards=None)
