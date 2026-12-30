"""The layout the user gave the cards of the app's pages and Settings' tabs (core/settings_cards.py)."""

from lo9i.core import settings_cards
from lo9i.core.agent.base import ServiceBase
from lo9i.core.mcp.page_cards import PageCard


class SettingsCardsMixin(ServiceBase):
    async def settings_cards(self, user_id: str) -> dict[str, list[PageCard]]:
        """By tab; one that isn't there has its own layout."""
        return await settings_cards.load(self._storage.store, user_id)

    async def save_settings_cards(self, user_id: str, tab: str, cards: list[PageCard]) -> None:
        await settings_cards.save(self._storage.store, user_id, tab, cards)

    async def reset_settings_cards(self, user_id: str, tab: str) -> None:
        await settings_cards.reset(self._storage.store, user_id, tab)
