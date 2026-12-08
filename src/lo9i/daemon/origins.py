"""The web app's origins and its plugins' pages' (daemon/pages.py): the daemon's port, and the next one for the pages,
on localhost and, when configured, over HTTPS."""

from lo9i.core.config import settings
from lo9i.daemon import https

# The web app finds pages at its own port plus this (clients/web/src/lib/pages.ts).
PAGES_PORT_OFFSET = 1


def web_app() -> list[str]:
    return _at(0)


def pages() -> list[str]:
    return _at(PAGES_PORT_OFFSET)


def _at(offset: int) -> list[str]:
    port = settings.daemon_port + offset
    found = [f"http://127.0.0.1:{port}", f"http://localhost:{port}"]
    if https.enabled():
        found += [f"https://{host}:{settings.https_port + offset}" for host in settings.https_hosts]
    return found
