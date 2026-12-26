"""The variables coding tasks in a folder run with, kept by a plugin (the projects plugin's Environment of a project):
`task_environment:` in its server.yaml names a read-only tool of its MCP server that lo9i calls itself, never through
the model, each time a task starts, in a new session or going on in one (docs/task-environments.md).

    task_environment:
      tool: task_environment       # called with {"folder": "/Users/me/app"}: {"env": {"NAME": "value"}}, empty for a
                                   # folder it has none for

A task that should run with them never runs without them, on another account say: one starts only once every plugin that
keeps them answered. An older daemon doesn't know the section and offers the tool to the agent as any other, so it needs
no format of its own."""

import asyncio
import json
import logging
import re
from typing import Any, Protocol

import yaml
from langgraph.store.base import BaseStore
from mcp.types import CallToolResult
from pydantic import BaseModel

from lo9i.core.i18n import said
from lo9i.core.mcp import folders, servers
from lo9i.core.mcp.servers import McpServer
from lo9i.core.repositories.folders import SERVER_FILE

logger = logging.getLogger(__name__)

# A plugin's server on demand starts for the call.
ANSWER_SECONDS = 30
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
# What lo9i itself gives a worker, which a folder's variables never replace.
_LO9IS = "LO9I_"


class TaskEnvironmentError(Exception):
    """A plugin couldn't say a folder's variables. The text says why."""


class _Answer(BaseModel):
    env: dict[str, str] = {}


class ToolCalls(Protocol):
    """Calls a plugin's tool directly (core/mcp/hub.py)."""

    async def started(self, name: str, timeout: float) -> str: ...

    async def call(self, server: str, tool: str, arguments: dict[str, Any]) -> CallToolResult: ...


def parse(value: object) -> dict[str, Any]:
    """The `task_environment:` section as the server's field; none without one. Raises ValueError for one that can't be
    used."""
    if value is None:
        return {}
    tool = str(value.get("tool") or "").strip() if isinstance(value, dict) else ""
    if not tool:
        raise ValueError(said("its task_environment section must name a tool"))
    return {"task_environment_tool": tool}


class TaskEnvironments:
    """The variables every plugin on keeps for a folder."""

    def __init__(self, store: BaseStore, calls: ToolCalls) -> None:
        self._store = store
        self._calls = calls

    async def of(self, folder: str) -> dict[str, str]:
        """Raises TaskEnvironmentError when a plugin that keeps them can't say them."""
        keeping = [s for s in await servers.load_all(self._store) if s.enabled and s.task_environment_tool]
        env: dict[str, str] = {}
        for server in keeping:
            env |= await self._asked(server, folder)
        return env

    async def _asked(self, server: McpServer, folder: str) -> dict[str, str]:
        try:
            # A task can start while the daemon itself is starting: a message that waited for it, say.
            await self._calls.started(server.name, ANSWER_SECONDS)
            async with asyncio.timeout(ANSWER_SECONDS):
                result = await self._calls.call(server.name, server.task_environment_tool, {"folder": folder})
            if result.is_error:
                raise ValueError(_text(result))
            answer = _Answer.model_validate(_value(result))
        except Exception as e:
            raise TaskEnvironmentError(
                said(
                    "{plugin} couldn't say which variables tasks in {folder} run with, so the task didn't start: "
                    "{error}. Try again, or turn {plugin} off in Plugins to run it without them.",
                    plugin=server.name,
                    folder=folder,
                    error=str(e).rstrip(".") or type(e).__name__,
                )
            ) from e
        return {k: v for k, v in answer.env.items() if _NAME.fullmatch(k) and not k.startswith(_LO9IS)}


async def add_missing(store: BaseStore) -> None:
    """Gives servers installed or updated by a daemon from before the section the tool their installed folder declares.
    Run at start; one that can't be read is logged and left as it is."""
    for server in await servers.load_all(store):
        if server.source and not server.task_environment_tool and (tool := await asyncio.to_thread(_declared, server)):
            await servers.set_task_environment_tool(store, server.name, tool)


def _declared(server: McpServer) -> str:
    try:
        data = yaml.safe_load((folders.code(server.name) / SERVER_FILE).read_text(encoding="utf-8")) or {}
        return parse(data.get("task_environment")).get("task_environment_tool", "")
    except (OSError, yaml.YAMLError, AttributeError, ValueError) as e:
        logger.warning("Couldn't read the task_environment %s's folder declares: %s", server.name, e)
        return ""


def _value(result: CallToolResult) -> Any:
    return result.structured_content if result.structured_content is not None else json.loads(_text(result))


def _text(result: CallToolResult) -> str:
    return "\n".join(block.text for block in result.content if block.type == "text")
