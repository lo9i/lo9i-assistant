"""The layout the user gave the cards of the app's pages and Settings' tabs, kept so they show so in every browser."""

from typing import Annotated

from fastapi import FastAPI, Path
from pydantic import BaseModel

from lo9i.core.agent import AssistantService
from lo9i.core.config import settings
from lo9i.core.mcp.page_cards import NAME, PageCard
from lo9i.daemon.page_cards import PageCardsChange

Tab = Annotated[str, Path(pattern=NAME)]


class SettingsCards(BaseModel):
    """The cards of each tab the user laid out, in order; any other tab has its own layout."""

    tabs: dict[str, list[PageCard]]


def add_settings_card_routes(app: FastAPI, service: AssistantService) -> None:
    @app.get("/settings/cards")
    async def settings_cards() -> SettingsCards:
        return SettingsCards(tabs=await service.settings_cards(settings.owner_id))

    @app.put("/settings/cards/{tab}")
    async def save_settings_cards(tab: Tab, body: PageCardsChange) -> SettingsCards:
        await service.save_settings_cards(settings.owner_id, tab, body.cards)
        return await settings_cards()

    @app.delete("/settings/cards/{tab}")
    async def reset_settings_cards(tab: Tab) -> SettingsCards:
        """Back to the tab's own layout."""
        await service.reset_settings_cards(settings.owner_id, tab)
        return await settings_cards()
