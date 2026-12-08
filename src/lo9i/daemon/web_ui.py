"""Serves the web UI, a single-page app built from `clients/web/` into this package, at /app/. The page is
served from the API's own origin, so its requests need no CORS and carry the client header like
any other client's. The root sends a browser there, so the daemon's address alone opens the app."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.types import Scope

from lo9i.daemon import origins

PREFIX = "/app"
# Where `npm run build` in clients/web/ writes the page.
BUILD_DIR = Path(__file__).parent / "webui"
# The build's own files (its scripts, styles, version.json), each a file or missing, never the page.
_BUILD_FILES = "_app/"
# Those named after their content: a new build names them anew, so a browser keeps them as long as it likes.
_IMMUTABLE = "_app/immutable/"
_KEEP = "public, max-age=31536000, immutable"
# Everything else (the page, version.json) is asked again each time, so a reload always gets the build served now.
_ASK_AGAIN = "no-cache"
# Where a reply's interactive app runs, framed by the page (clients/web/src/lib/htmlApp.ts): the one file it may frame.
_APP_FRAME = f"{PREFIX}/html-app.html"
# The Ask card plugins' pages show (docs/ask-card.md): framed by them, on their own origin (daemon/pages.py).
_ASK_CARD = f"{PREFIX}/ask-card"


def add_web_ui(app: FastAPI, directory: Path) -> None:
    @app.get("/", include_in_schema=False)
    async def root() -> RedirectResponse:
        return RedirectResponse(f"{PREFIX}/")

    if (directory / "index.html").is_file():
        app.mount(PREFIX, _SinglePageApp(directory=directory, html=True), name="web-ui")
    else:
        _add_not_built(app)


def is_web_ui(path: str) -> bool:
    """The page and the root that sends a browser to it, which load without the client header or a device."""
    return path in ("/", PREFIX) or path.startswith(f"{PREFIX}/")


def frame_ancestors(path: str) -> str:
    """Who may show a file of the web UI in a frame: the page itself for its apps' frame, plugins' pages shown in the
    web app for the Ask card, no one for the rest."""
    if path == _APP_FRAME:
        return "'self'"
    if path.rstrip("/") == _ASK_CARD:
        # Every ancestor must be allowed, not only the parent: the card is framed by a plugin's page (the pages'
        # origin), itself framed by the web app (its own).
        return " ".join([*origins.web_app(), *origins.pages()])
    return "'none'"


class _SinglePageApp(StaticFiles):
    """Answers paths that aren't files (the page's own routes, like /app/jobs) with index.html, so
    reloading a page or opening a link to it works."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await self._file_or_page(path, scope)
        response.headers["cache-control"] = _KEEP if path.startswith(_IMMUTABLE) else _ASK_AGAIN
        return response

    async def _file_or_page(self, path: str, scope: Scope) -> Response:
        try:
            return await super().get_response(path, scope)
        except HTTPException as e:
            # A tab on an older build asks for that build's files, which a new build removed: a 404 tells it so
            # (SvelteKit then loads the new build), where the page would be run as a script.
            if e.status_code != 404 or path.startswith(_BUILD_FILES):
                raise
            return await super().get_response("index.html", scope)


def _add_not_built(app: FastAPI) -> None:
    @app.get(PREFIX + "/{path:path}", include_in_schema=False)
    async def not_built(path: str) -> PlainTextResponse:
        return PlainTextResponse("The web UI isn't built. lo9i (or scripts/run.sh) builds it.", status_code=404)
