"""Downloads a page and turns it into text. Every redirect hop passes the same checks."""

import asyncio
import re

import httpx
import trafilatura
from lxml.html import HtmlElement
from trafilatura.utils import load_html

from lo9i.core.internet.results import Page
from lo9i.core.internet.url_safety import check_url

_TIMEOUT = 20
_MAX_REDIRECTS = 5
_MAX_BYTES = 5_000_000
_USER_AGENT = "Mozilla/5.0 (compatible; lo9i-assistant/0.1)"
_TEXT_TYPES = ("text/plain", "text/markdown", "application/json", "text/csv")
_SHOWN_TEXT = ".//text()[not(ancestor::script or ancestor::style or ancestor::svg)]"
NO_TEXT = "(no readable text found on the page)"


class FetchError(Exception):
    pass


async def fetch_page(url: str) -> Page:
    async with httpx.AsyncClient(
        timeout=_TIMEOUT, follow_redirects=False, headers={"User-Agent": _USER_AGENT}
    ) as client:
        for _ in range(_MAX_REDIRECTS + 1):
            await check_url(url)
            async with client.stream("GET", url) as response:
                if response.is_redirect and response.next_request is not None:
                    url = str(response.next_request.url)
                    continue
                if response.is_error:
                    raise FetchError(f"HTTP {response.status_code} for {url}")
                return await _to_page(url, response.headers.get("content-type", ""), await _read(response))
    raise FetchError(f"Too many redirects for {url}")


async def _read(response: httpx.Response) -> bytes:
    body = bytearray()
    async for chunk in response.aiter_bytes():
        body.extend(chunk)
        if len(body) > _MAX_BYTES:
            break
    return bytes(body[:_MAX_BYTES])


async def _to_page(url: str, content_type: str, body: bytes) -> Page:
    text = body.decode(errors="replace")
    if "html" in content_type:
        return Page(url, html_title(text), await asyncio.to_thread(html_to_markdown, text, url))
    if content_type.startswith(_TEXT_TYPES):
        return Page(url, "", text)
    raise FetchError(f"Unsupported content type {content_type or 'unknown'} for {url}")


def html_to_markdown(html: str, url: str) -> str:
    """The page's main text, its links absolute. `url` is the address the page ended at, "" when it has none."""
    tree = load_html(html)
    if not isinstance(tree, HtmlElement):
        return NO_TEXT
    if url:
        _make_links_absolute(tree, url)
    _drop_links_without_text(tree)
    text = trafilatura.extract(tree, url=url, output_format="markdown", include_links=True, include_tables=True)
    return text or NO_TEXT


def _make_links_absolute(tree: HtmlElement, url: str) -> None:
    """trafilatura joins relative links to the site's root (`#note` became `https://site#note`), so they're joined
    to the page's own address first, or to its <base href>, as a browser does."""
    tree.make_links_absolute(url, resolve_base_href=True, handle_failures="ignore")


def _drop_links_without_text(tree: HtmlElement) -> None:
    """A link around only an icon or an image (a heading's # anchor) has nothing to show as text, and trafilatura
    breaks the heading it's in, or links the words after it in a table's cell, and warns about each one."""
    for link in tree.findall(".//a"):
        if not "".join(link.xpath(_SHOWN_TEXT)).strip():
            link.drop_tree()  # what follows the link stays


def html_title(html: str) -> str:
    match = re.search(r"<title[^>]*>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
    return " ".join(match.group(1).split()) if match else ""
