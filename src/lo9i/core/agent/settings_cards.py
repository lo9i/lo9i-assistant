"""Which of Settings' cards the user collapsed (core/settings_cards.py)."""

from lo9i.core import settings_cards
from lo9i.core.agent.base import ServiceBase


class SettingsCardsMixin(ServiceBase):
    async def collapsed_settings_cards(self, user_id: str) -> list[str]:
        return await settings_cards.collapsed(self._storage.store, user_id)

    async def collapse_settings_card(self, user_id: str, card: str, on: bool) -> None:
        await settings_cards.collapse(self._storage.store, user_id, card, on)
