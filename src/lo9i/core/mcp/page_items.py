"""What a plugin's page holds, listed under it in the web app's sidebar as the open conversations are under Chat (the
hosts plugin's hosts): `items:` under `page:` in its server.yaml names a read-only tool of its MCP server that gives
them. lo9i calls it itself, never through the model, when the sidebar asks (`GET /mcp/servers/<name>/page-items`). The
agent never gets the tool: its other tools read the same things. What a plugin writes is in docs/page-items.md.

    page:
      command: "{bin}/my-page"
      items: page_items            # called with no arguments

It answers `{"items": [{"id": "pi", "name": "pi", "path": "open/pi", "about": "me@pi.local", "used_at":
"2026-11-04T10:00:00+00:00"}]}` (as its structured result, or as its text): lo9i lists the last used first. The plugin
keeps when each was used. The sidebar asks again when the event `page_items` says the list may have changed: a call of
one of the plugin's tools (using an item may only read it) or a change made on its page, where the page says the user
opened one."""

import asyncio
import json
import logging
import re
from dataclasses import dataclass
from typing import Any, Protocol

from langgraph.store.base import BaseStore
from mcp.types import CallToolResult
from pydantic import AwareDatetime, BaseModel, Field, field_validator

from lo9i.core.i18n import said
from lo9i.core.mcp import servers
from lo9i.core.mcp.servers import McpServer, McpServerError

logger = logging.getLogger(__name__)

# A plugin's server on demand starts for the call.
ANSWER_SECONDS = 15
# What tells the apps a plugin's items, or their order, may have changed.
EVENT = "page_items"
# More than anyone looks through in a sidebar, which shows a few and links to the page for the rest.
_MOST = 500
# As a Home item's page_path (core/home/model.py): the web app opens no other.
_PATH = re.compile(r"[A-Za-z0-9][A-Za-z0-9_\-./]{0,199}")


class _Item(BaseModel):
    id: str = Field(min_length=1, max_length=200)
    name: str = Field(min_length=1)
    path: str
    about: str = ""
    used_at: AwareDatetime | None = None

    @field_validator("path")
    @classmethod
    def _a_place(cls, value: str) -> str:
        if not _PATH.fullmatch(value) or ".." in value.split("/"):
            raise ValueError(f"{value!r} isn't a path on a plugin's page")
        return value


class _Answer(BaseModel):
    items: list[_Item] = []


@dataclass
class PageItem:
    # What the page calls it when it says which one it shows (`lo9i:item`, clients/web lib/pages.ts).
    id: str
    name: str
    # Its place on the page (/pages/<plugin>?path=).
    path: str
    # A few words on it for its tooltip (a host's address, a project's folder); "" for none.
    about: str = ""


class PageItemsError(McpServerError):
    """The plugin couldn't list its page's items. The text says why."""


class ToolCalls(Protocol):
    """Calls a plugin's tool directly (core/mcp/hub.py)."""

    async def started(self, name: str, timeout: float) -> str: ...

    async def call(self, server: str, tool: str, arguments: dict[str, Any]) -> CallToolResult: ...


def parse(value: object) -> str:
    """The tool `items:` under `page:` names; "" without one. Raises ValueError for one that can't be used."""
    if value is None:
        return ""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(said("its page's items must name a tool"))
    return value.strip()


def relists_after(server: McpServer, tool: str) -> bool:
    """Whether a call of `tool` may have changed the server's items or used one: any the agent may call, one that only
    reads too, and the one asked as a coding task starts in a folder; never those lo9i calls to show something, the
    list's own among them, which would have it listed forever."""
    if not server.page_items_tool:
        return False
    return tool == server.task_environment_tool or not server.only_lo9i_calls(tool)


class PageItems:
    """A plugin's items, for the web app's sidebar."""

    def __init__(self, store: BaseStore, calls: ToolCalls) -> None:
        self._store = store
        self._calls = calls

    async def of(self, name: str) -> list[PageItem]:
        """The last used first, then those never used in the plugin's order; none for a plugin that's off or lists
        none. Raises PageItemsError when it can't say them, so the apps keep those they show, and McpServerError
        for an unknown one."""
        server = await servers.load(self._store, name)
        if not server.enabled or not server.page_items_tool:
            return []
        items = (await self._asked(server)).items[:_MOST]
        items.sort(key=lambda i: i.used_at.timestamp() if i.used_at else 0.0, reverse=True)
        return [PageItem(i.id, i.name, i.path, i.about.strip()) for i in items]

    async def _asked(self, server: McpServer) -> _Answer:
        try:
            async with asyncio.timeout(ANSWER_SECONDS):
                # The web app may ask while the daemon itself is starting.
                await self._calls.started(server.name, ANSWER_SECONDS)
                result = await self._calls.call(server.name, server.page_items_tool, {})
            if result.is_error:
                raise ValueError(_text(result))
            return _Answer.model_validate(_value(result))
        except Exception as e:
            logger.info("%s couldn't list its page's items: %s", server.name, e)
            why = str(e) or type(e).__name__
            raise PageItemsError(
                said("{plugin} couldn't list its page's items: {error}", plugin=server.name, error=why)
            ) from e


def _value(result: CallToolResult) -> Any:
    return result.structured_content if result.structured_content is not None else json.loads(_text(result))


def _text(result: CallToolResult) -> str:
    return "\n".join(block.text for block in result.content if block.type == "text")
