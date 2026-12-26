"""lo9i's own pages open in the browser plugin: the web app and the plugins' pages, at localhost on the daemon's
ports. What the browser reads there doesn't taint the run (core/untrusted.py), though it's still marked as data."""

import json
import re
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

from lo9i.core.config import settings

# The plugins' pages are on the port after the web app's (daemon/origins.py, which core can't import).
_PAGES_OFFSET = 1
_LOCAL = ("localhost", "127.0.0.1", "::1")
# The browser plugin's tools that tell the address of what they read. Only its: another plugin's `url` may be words
# someone outside wrote (an issue's, a feed's).
_BROWSER = "browser"
_READERS = ("open_page", "read_page", "scroll", "list_tabs")


# Only an address plainly of this computer: a browser and Python may read an odd one (a backslash, a user name) as
# different hosts.
_LOCAL_ADDRESS = re.compile(r"https?://(?:localhost|127\.0\.0\.1|\[::1\])(?::\d+)?(?:[/?#]\S*)?", re.IGNORECASE)


def is_local(url: str) -> bool:
    """Whether opening this address stays on this computer."""
    return _LOCAL_ADDRESS.fullmatch(url) is not None


def opens_local(server: str, tool: str, arguments: Mapping[str, Any]) -> bool:
    """Whether a call has the browser open a page of this computer."""
    return server == _BROWSER and tool == "open_page" and is_local(str(arguments.get("url") or ""))


def is_own(url: str) -> bool:
    try:
        parts = urlsplit(url)
        address = (parts.scheme, parts.port)
    except ValueError:
        return False
    return parts.hostname in _LOCAL and address in _served()


def _served() -> list[tuple[str, int]]:
    ports = [("http", settings.daemon_port)]
    if settings.https_port > 0:
        ports.append(("https", settings.https_port))
    return [(scheme, port + offset) for scheme, port in ports for offset in (0, _PAGES_OFFSET)]


def read_only_own(server: str, tool: str, result: object) -> bool:
    """Whether a result of the browser's holds nothing but lo9i's own pages, by the address each page was at once it
    was read (not the one asked for, which may have led elsewhere)."""
    if server != _BROWSER or tool not in _READERS or not isinstance(result, str):
        return False
    try:
        answer = json.loads(result)
    except ValueError:
        return False
    if not isinstance(answer, dict):
        return False
    return _wordless(answer) if tool == "scroll" else all(is_own(url) for url in _addresses(answer))


def _wordless(answer: dict[str, Any]) -> bool:
    """Where a scroll got to: numbers and yes or no, with none of the page's words."""
    return all(isinstance(value, int | float) for value in answer.values())


def _addresses(answer: dict[str, Any]) -> list[str]:
    """The addresses of the pages in it; one that's no address where there's none."""
    pages = answer.get("tabs", [answer])
    found = [page.get("url") for page in pages if isinstance(page, dict)] if isinstance(pages, list) else []
    return [url if isinstance(url, str) else "" for url in found] or [""]
