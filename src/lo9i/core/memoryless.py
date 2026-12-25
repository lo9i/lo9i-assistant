"""What an anonymous conversation's model can call (core/anonymous.py): everything but the tools that read or change
what lo9i remembers (core/tools/registry.py::uses_memory). They're left out of its requests and of what it can load, and
one called anyway, by it or by a subagent working for it, is refused."""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Any

from langchain_core.messages import ToolMessage
from langchain_core.tools import BaseTool
from langgraph.prebuilt.tool_node import AsyncToolCallWrapper, ToolCallRequest

from lo9i.core.anonymous import is_anonymous
from lo9i.core.context import thread_of
from lo9i.core.tools.registry import memory_groups, uses_memory

REFUSED = "[not run: this conversation is anonymous. Nothing you remember is read or changed in it.]"


def offered(tools: Sequence[BaseTool], thread_id: str) -> list[BaseTool]:
    """Those of `tools` the conversation's requests offer."""
    return [tool for tool in tools if not (is_anonymous(thread_id) and uses_memory(tool.name))]


def loadable(catalog: Mapping[str, list[str]], thread_id: str) -> dict[str, list[str]]:
    """The plugins and groups of tools the conversation can load (core/plugin_loading.py)."""
    left_out = memory_groups() if is_anonymous(thread_id) else set()
    return {name: tools for name, tools in catalog.items() if name not in left_out}


def without_memory(execute_call: AsyncToolCallWrapper) -> AsyncToolCallWrapper:
    """Wraps a tool node's calls so that in an anonymous conversation those that use memory don't run."""

    async def _wrap(request: ToolCallRequest, execute: Callable[[ToolCallRequest], Awaitable[Any]]) -> Any:
        call = request.tool_call
        if uses_memory(call["name"]) and is_anonymous(thread_of(request.runtime.config)):
            return ToolMessage(REFUSED, tool_call_id=call["id"], name=call["name"], status="error")
        return await execute_call(request, execute)

    return _wrap
