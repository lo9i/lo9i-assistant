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

Tools that change things are declared apart (format 11), so what a plugin may change is plain to read in its
server.yaml: the trips plugin keeps the trips the user turned that on for in their calendar.

    changes:
      calendar: [create_event, update_event, delete_event]

Those run without asking, since no conversation is there to ask in: the plugin calls them only for what the user turned
on in it. A tool that asks first even on a trusted server (`approve:`) and one only lo9i calls are refused all the
same, and each change is logged. `lo9i: [send_email]` is one of lo9i's own tools, held to its own limits
(own_tools.py).

A daemon that didn't know `calls:` would run the plugin without them, so its page would fail; format 9 keeps it from
being installed there."""

import asyncio
import logging
import re
from dataclasses import dataclass
from typing import Any, Protocol

from langgraph.store.base import BaseStore
from mcp.shared.exceptions import MCPError
from mcp.types import CallToolResult

from lo9i.core.i18n import message, said
from lo9i.core.integrations.email.errors import EmailError
from lo9i.core.mcp import own_tools, servers
from lo9i.core.mcp.connection import ConnectionLostError, NotConnectedError
from lo9i.core.mcp.servers import McpServer, McpServerError
from lo9i.core.secret_store import SecretBox

logger = logging.getLogger(__name__)

# How long a call may take: a page waits for it.
CALL_SECONDS = 60
_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,23}$")
_TOOL = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_SHAPE = said("its calls must map plugin names to lists of tool names")
_CHANGES_SHAPE = said("its changes must map plugin names to lists of tool names")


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

    def may_change(self, server: str, tool: str) -> bool: ...

    async def call(self, server: str, tool: str, arguments: dict[str, Any]) -> CallToolResult: ...


def parse(value: object) -> dict[str, Any]:
    """The `calls:` section as the server's field; none without one. Raises ValueError for one that can't be used."""
    return {} if value is None else {"calls": _by_plugin(value, _SHAPE)}


def parse_changes(value: object) -> dict[str, Any]:
    """The `changes:` section, as `parse`."""
    return {} if value is None else {"changes": _by_plugin(value, _CHANGES_SHAPE)}


def _by_plugin(value: object, wrong: str) -> dict[str, list[str]]:
    if not isinstance(value, dict) or not value:
        raise ValueError(wrong)
    found: dict[str, list[str]] = {}
    for plugin, tools in value.items():
        if not isinstance(plugin, str) or not _NAME.match(plugin) or not isinstance(tools, list) or not tools:
            raise ValueError(wrong)
        if not all(isinstance(t, str) and _TOOL.match(t) for t in tools):
            raise ValueError(wrong)
        found[plugin] = list(dict.fromkeys(tools))
    return found


def declared(server: McpServer, plugin: str, tool: str) -> bool:
    """Whether the server's plugin declared it calls this tool of that plugin."""
    return tool in server.calls.get(plugin, [])


def declared_change(server: McpServer, plugin: str, tool: str) -> bool:
    """Whether it declared it changes things with this tool of that plugin."""
    return tool in server.changes.get(plugin, [])


class PluginCalls:
    def __init__(self, store: BaseStore, tools: Tools, secrets: SecretBox) -> None:
        self._store = store
        self._secrets = secrets
        self._tools = tools

    async def call(self, caller: str, plugin: str, tool: str, arguments: dict[str, Any]) -> CallResult:
        """Raises CallRefusedError when `caller` may not make it, CallUnavailableError when it can't be made now, and
        TimeoutError past `CALL_SECONDS`."""
        if plugin == own_tools.LO9I:
            return await self._own(caller, tool, arguments)
        await self._check(caller, plugin, tool, arguments)
        try:
            async with asyncio.timeout(CALL_SECONDS):
                result = await self._tools.call(plugin, tool, arguments)
        except (NotConnectedError, ConnectionLostError) as e:
            raise CallUnavailableError(message(e)) from e
        except MCPError as e:
            return CallResult(True, e.error.message, None)
        return _result(result)

    async def _own(self, caller: str, tool: str, arguments: dict[str, Any]) -> CallResult:
        calling = await _enabled(self._store, caller)
        if calling is None or tool != own_tools.SEND_EMAIL or not declared_change(calling, own_tools.LO9I, tool):
            raise CallRefusedError(
                said(
                    "{caller} doesn't declare it calls {plugin}'s {tool}.",
                    caller=caller,
                    plugin=own_tools.LO9I,
                    tool=tool,
                )
            )
        logger.info("%s sends an email", caller)
        try:
            async with asyncio.timeout(CALL_SECONDS):
                return CallResult(
                    False, await own_tools.send_email(self._store, self._secrets, caller, arguments), None
                )
        except EmailError as e:
            return CallResult(True, message(e), None)

    async def _check(self, caller: str, plugin: str, tool: str, arguments: dict[str, Any]) -> None:
        calling = await _enabled(self._store, caller)
        changing = calling is not None and declared_change(calling, plugin, tool)
        if calling is None or not (changing or declared(calling, plugin, tool)):
            raise CallRefusedError(
                said("{caller} doesn't declare it calls {plugin}'s {tool}.", caller=caller, plugin=plugin, tool=tool)
            )
        if await _enabled(self._store, plugin) is None:
            raise CallUnavailableError(said("{plugin} isn't installed, or is off.", plugin=plugin))
        if changing:
            if not self._tools.may_change(plugin, tool):
                raise CallRefusedError(
                    said("{plugin}'s {tool} asks the user first, or isn't known yet.", plugin=plugin, tool=tool)
                )
            logger.info("%s changes things with %s's %s", caller, plugin, tool)
            return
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
