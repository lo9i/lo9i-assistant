"""Which of Settings' cards are collapsed to their title bar, kept so they stay so in every browser."""

from typing import Annotated

from fastapi import FastAPI, Path
from pydantic import BaseModel

from lo9i.core.agent import AssistantService
from lo9i.core.config import settings
from lo9i.core.mcp.page_cards import NAME

Card = Annotated[str, Path(pattern=NAME)]


class SettingsCards(BaseModel):
    """The collapsed cards' ids; every other card is expanded."""

    collapsed: list[str]


class SettingsCardChange(BaseModel):
    collapsed: bool


def add_settings_card_routes(app: FastAPI, service: AssistantService) -> None:
    @app.get("/settings/cards")
    async def settings_cards() -> SettingsCards:
        return SettingsCards(collapsed=await service.collapsed_settings_cards(settings.owner_id))

    @app.put("/settings/cards/{card}")
    async def collapse_settings_card(card: Card, body: SettingsCardChange) -> SettingsCards:
        await service.collapse_settings_card(settings.owner_id, card, body.collapsed)
        return await settings_cards()
