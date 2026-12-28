"""The layout the user gave the cards of a plugin's web page (core/mcp/page_cards.py)."""

from lo9i.core.agent.base import ServiceBase
from lo9i.core.i18n import said
from lo9i.core.mcp import page_cards, servers
from lo9i.core.mcp.page_cards import PageCard

__all__ = ["PageCardsError", "PageCardsMixin"]


class PageCardsError(Exception):
    """The plugin has no page to lay out."""


class PageCardsMixin(ServiceBase):
    async def page_cards(self, user_id: str, plugin: str, key: str) -> list[PageCard] | None:
        """None while the page has its own layout."""
        return await page_cards.load(self._storage.store, user_id, plugin, key)

    async def save_page_cards(self, user_id: str, plugin: str, key: str, cards: list[PageCard]) -> None:
        """Raises PageCardsError for a plugin without a page."""
        try:
            server = await servers.load(self._storage.store, plugin)
        except servers.McpServerError as e:
            raise PageCardsError(said("No plugin named {name}.", name=plugin)) from e
        if not server.page_command:
            raise PageCardsError(said("{name} has no page.", name=plugin))
        await page_cards.save(self._storage.store, user_id, plugin, key, cards)

    async def reset_page_cards(self, user_id: str, plugin: str, key: str) -> None:
        await page_cards.reset(self._storage.store, user_id, plugin, key)
