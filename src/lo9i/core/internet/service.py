"""Web search and extraction with caching. Searches try providers in order until one answers: the
Brave Search API when the user set a key, the public engines, then services with free endpoints
(core/internet/keyless.py). A page is downloaded first, which checks every redirect and says what it is; an HTML
page is then read in Obscura, after its scripts ran (core/internet/obscura.py), and when that fails or finds
almost nothing, the download's text stands, rendered in Playwright when it's thin (core/internet/browser.py)."""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass

from lo9i.core.config import settings
from lo9i.core.internet import browser, obscura
from lo9i.core.internet.cache import TtlCache
from lo9i.core.internet.fetch import fetch_page
from lo9i.core.internet.keyless import ExaProvider, KeenableProvider, ParallelProvider
from lo9i.core.internet.providers import BraveProvider, MetasearchProvider, SearchError, SearchProvider
from lo9i.core.internet.results import Page, SearchResult
from lo9i.core.internet.truncate import fit

logger = logging.getLogger(__name__)

# A page Obscura read with less than this share of the plain download's text lost something (a consent wall, a
# script that failed): the download's text is kept instead.
_DOWNLOAD_SHARE = 0.5


@dataclass
class SearchOutcome:
    results: list[SearchResult]
    provider: str
    note: str = ""


class WebService:
    def __init__(
        self,
        keyless: list[SearchProvider] | None = None,
        brave: Callable[[str], SearchProvider] = BraveProvider,
    ) -> None:
        self._keyless = keyless or [MetasearchProvider(), ExaProvider(), ParallelProvider(), KeenableProvider()]
        self._brave = brave
        self._searches = TtlCache()
        self._pages = TtlCache()
        self._renderer = browser.BrowserRenderer()

    async def search(self, query: str, limit: int, brave_key: str = "") -> SearchOutcome:
        """With `brave_key`, Brave first. Raises SearchError when no provider found anything."""
        key = (query.strip().lower(), limit, bool(brave_key))
        cached = self._searches.get(key)
        if cached is None:
            cached = await self._search_uncached(query, limit, brave_key)
            self._searches.put(key, cached)
        return cached

    async def extract(self, url: str) -> str:
        """Page text, shortened when long. Raises FetchError, UnsafeUrlError or BlockedDomainError."""
        cached = self._pages.get(url)
        if cached is None:
            page = await self._read(url)
            cached = await asyncio.to_thread(fit, page)
            self._pages.put(url, cached)
        return cached

    async def _read(self, url: str) -> Page:
        page = await fetch_page(url)
        if not page.html:
            return page
        rendered = await _in_obscura(page.url)
        if rendered is not None and _enough(rendered, page):
            return rendered
        fallback = await self._render_if_thin(page)
        return rendered if rendered is not None and len(rendered.text) > len(fallback.text) else fallback

    async def _render_if_thin(self, page: Page) -> Page:
        """Pages built by JavaScript download with almost no text; render those in the browser."""
        if not settings.web_render or len(page.text) >= settings.web_render_min_chars or not browser.installed():
            return page
        try:
            rendered = await self._renderer.render(page.url)
        except browser.RenderError:
            return page
        return rendered if len(rendered.text) > len(page.text) else page

    async def _search_uncached(self, query: str, limit: int, brave_key: str) -> SearchOutcome:
        providers = ([self._brave(brave_key)] if brave_key else []) + self._keyless
        failures: list[str] = []
        for provider in providers:
            try:
                results = await provider.search(query, limit)
            except SearchError as e:
                failures.append(str(e))
                continue
            if results:
                return SearchOutcome(results, provider.name, note="; ".join(failures))
            failures.append(f"{provider.name}: no results")
        raise SearchError("; ".join(failures))


async def _in_obscura(url: str) -> Page | None:
    if not obscura.usable():
        return None
    try:
        return await obscura.render(url)
    except (obscura.ObscuraError, OSError) as e:
        logger.info("Obscura couldn't read %s, reading it without: %s", url, e)
        return None


def _enough(rendered: Page, downloaded: Page) -> bool:
    """Not almost empty: past the rendering threshold and not much less than the download found."""
    length = len(rendered.text)
    return length >= settings.web_render_min_chars and length >= len(downloaded.text) * _DOWNLOAD_SHARE
