"""Web search and extraction with caching. Searches try providers in order until one answers: the
Brave Search API when the user set a key, the public engines, then services with free endpoints
(core/internet/keyless.py). A page is read in Obscura, after its scripts ran (core/internet/obscura.py); when
Obscura isn't there, fails, or finds almost nothing (a PDF or JSON among them, which it leaves out), the page is
downloaded instead (core/internet/fetch.py) and rendered in Playwright when that's thin too
(core/internet/browser.py)."""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass

from lo9i.core.config import settings
from lo9i.core.internet import browser, obscura
from lo9i.core.internet.cache import TtlCache
from lo9i.core.internet.fetch import FetchError, fetch_page
from lo9i.core.internet.keyless import ExaProvider, KeenableProvider, ParallelProvider
from lo9i.core.internet.providers import BraveProvider, MetasearchProvider, SearchError, SearchProvider
from lo9i.core.internet.results import Page, SearchResult
from lo9i.core.internet.truncate import fit
from lo9i.core.internet.url_safety import check_url

logger = logging.getLogger(__name__)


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
        """Page text, shortened when long. Raises FetchError or UnsafeUrlError."""
        cached = self._pages.get(url)
        if cached is None:
            page = await self._read(url)
            cached = await asyncio.to_thread(fit, page)
            self._pages.put(url, cached)
        return cached

    async def _read(self, url: str) -> Page:
        await check_url(url)
        rendered = await _in_obscura(url)
        if rendered is not None and len(rendered.text) >= settings.web_render_min_chars:
            return rendered
        try:
            downloaded = await self._render_if_thin(await fetch_page(url))
        except FetchError:
            # What Obscura read, however little, says more than an error.
            if rendered is None:
                raise
            return rendered
        return rendered if rendered is not None and len(rendered.text) > len(downloaded.text) else downloaded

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
