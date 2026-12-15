"""A plugin calling another plugin's read-only tools through lo9i (docs/plugin-calls.md): the projects page lists a
project's GitHub issues and Jira tickets with the github and jira plugins' tools, which have the user's tokens; the
projects plugin never sees those. It declares what it calls in its server.yaml (format 9):

    calls:
      github: [my_issues, search, get_issue]
      jira: [search_issues, get_issue]

Its processes (its MCP server, its page) get lo9i's address and the plugin's token (plugin_token.py) and call
`POST /plugins/<name>/calls` with the plugin, the tool and its arguments (daemon/plugin_calls.py). lo9i calls it only
when the plugin declared it, the other plugin is installed and on, and the tool only reads with those arguments
(`McpHub.reads_only`: its read-only hint, never one that asks first or that only lo9i calls); anything else is refused.
The call is lo9i's, not the model's: no approval and no selection apply, as for a badge (badges.py), and its result
goes back to the plugin as it came, data from outside that the plugin shows as such (escaped, never run).

A daemon that didn't know `calls:` would run the plugin without them, so its page would fail; format 9 keeps it from
being installed there."""

import asyncio
import re
from dataclasses import dataclass
from typing import Any, Protocol

from langgraph.store.base import BaseStore
from mcp.shared.exceptions import MCPError
from mcp.types import CallToolResult

from lo9i.core.i18n import message, said
from lo9i.core.mcp import servers
from lo9i.core.mcp.connection import ConnectionLostError, NotConnectedError
from lo9i.core.mcp.servers import McpServer, McpServerError

# How long a call may take: a page waits for it.
CALL_SECONDS = 60
_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,23}$")
_TOOL = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_SHAPE = said("its calls must map plugin names to lists of tool names")


class CallRefusedError(Exception):
    """The plugin may not make this call. The text says why."""


class CallUnavailableError(Exception):
    """The call may be made, but not now: the other plugin is off, missing or not running. The text says why."""


@dataclass(frozen=True)
class CallResult:
    is_error: bool
    # Its text blocks, joined; "" when it has none.
    text: str
    # Its structured result, when the tool gives one.
    structured: dict[str, Any] | None


class Tools(Protocol):
    """The tools of the plugins running (core/mcp/hub.py)."""

    def reads_only(self, server: str, tool: str, arguments: dict[str, Any]) -> bool: ...

    async def call(self, server: str, tool: str, arguments: dict[str, Any]) -> CallToolResult: ...


def parse(value: object) -> dict[str, Any]:
    """The `calls:` section as the server's field; none without one. Raises ValueError for one that can't be used."""
    if value is None:
        return {}
    if not isinstance(value, dict) or not value:
        raise ValueError(_SHAPE)
    calls: dict[str, list[str]] = {}
    for plugin, tools in value.items():
        if not isinstance(plugin, str) or not _NAME.match(plugin) or not isinstance(tools, list) or not tools:
            raise ValueError(_SHAPE)
        if not all(isinstance(t, str) and _TOOL.match(t) for t in tools):
            raise ValueError(_SHAPE)
        calls[plugin] = list(dict.fromkeys(tools))
    return {"calls": calls}


def declared(server: McpServer, plugin: str, tool: str) -> bool:
    """Whether the server's plugin declared it calls this tool of that plugin."""
    return tool in server.calls.get(plugin, [])


class PluginCalls:
    def __init__(self, store: BaseStore, tools: Tools) -> None:
        self._store = store
        self._tools = tools

    async def call(self, caller: str, plugin: str, tool: str, arguments: dict[str, Any]) -> CallResult:
        """Raises CallRefusedError when `caller` may not make it, CallUnavailableError when it can't be made now, and
        TimeoutError past `CALL_SECONDS`."""
        await self._check(caller, plugin, tool, arguments)
        try:
            async with asyncio.timeout(CALL_SECONDS):
                result = await self._tools.call(plugin, tool, arguments)
        except (NotConnectedError, ConnectionLostError) as e:
            raise CallUnavailableError(message(e)) from e
        except MCPError as e:
            return CallResult(True, e.error.message, None)
        return _result(result)

    async def _check(self, caller: str, plugin: str, tool: str, arguments: dict[str, Any]) -> None:
        calling = await _enabled(self._store, caller)
        if calling is None or not declared(calling, plugin, tool):
            raise CallRefusedError(
                said("{caller} doesn't declare it calls {plugin}'s {tool}.", caller=caller, plugin=plugin, tool=tool)
            )
        if await _enabled(self._store, plugin) is None:
            raise CallUnavailableError(said("{plugin} isn't installed, or is off.", plugin=plugin))
        if not self._tools.reads_only(plugin, tool, arguments):
            raise CallRefusedError(
                said("{plugin}'s {tool} doesn't only read, or isn't known yet.", plugin=plugin, tool=tool)
            )


async def _enabled(store: BaseStore, name: str) -> McpServer | None:
    try:
        server = await servers.load(store, name)
    except McpServerError:
        return None
    return server if server.enabled else None


def _result(result: CallToolResult) -> CallResult:
    text = "\n".join(block.text for block in result.content if block.type == "text")
    return CallResult(result.is_error, text, result.structured_content)
