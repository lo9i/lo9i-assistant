"""What a run that read text from outside (core/untrusted.py) may do: while it's tainted, a tool that changes
something (bash, sending, scheduling, memory, an MCP tool that doesn't only read) asks the user first (`guarded`),
through the approvals every other tool uses (core/tools/approval.py), so a scheduled run's go to the chat channels.
Tools that only read, or ask the user anyway, stay free (core/tools/registry.py's `free_when_tainted`), as do bash
commands that only read (core/tools/read_only_commands.py). Once one of those ran, the run may hold this computer's
files, which what it read outside could have it send away, so the free tools that send text out (opening a page, a
search, an MCP tool given text) ask too. The next user message starts clean: the user saw the reply and chose what to
say next. A subagent sent from a tainted run starts tainted (core/subagent.py)."""

from collections.abc import Awaitable, Callable
from typing import Any, Protocol, runtime_checkable

from langchain_core.messages import ToolMessage
from langchain_core.tools import BaseTool
from langgraph.prebuilt.tool_node import AsyncToolCallWrapper, ToolCallRequest

from lo9i.core.context import Context
from lo9i.core.tools.approval import approved, ask, outside
from lo9i.core.tools.registry import is_free_when_tainted, sends_out
from lo9i.core.tools.summary import SUMMARY, details, summary_of
from lo9i.core.untrusted import read_files, taint_source


@runtime_checkable
class TaintAware(Protocol):
    """A tool whose call may or may not change things depending on its arguments (an MCP tool)."""

    def asks_when_tainted(self, arguments: dict[str, Any]) -> bool: ...

    def sends_out(self, arguments: dict[str, Any]) -> bool: ...


def asks_when_tainted(tool: BaseTool, arguments: dict[str, Any]) -> bool:
    if isinstance(tool, TaintAware):
        return tool.asks_when_tainted(arguments)
    return not is_free_when_tainted(tool, arguments)


def _sends_files(tool: BaseTool, arguments: dict[str, Any], source: str) -> bool:
    """Whether the call could send out this computer's files, which the run tainted by `source` may have read."""
    if not read_files(source):
        return False
    return tool.sends_out(arguments) if isinstance(tool, TaintAware) else sends_out(tool, arguments)


def guarded(execute_call: AsyncToolCallWrapper) -> AsyncToolCallWrapper:
    """Wraps a tool node's calls (`execute_call` finds the tool, core/graph.py::mcp_calls) so that, in a tainted run,
    one that changes things asks the user first. Approved, the tool's own approval isn't asked again."""

    async def _wrap(request: ToolCallRequest, execute: Callable[[ToolCallRequest], Awaitable[Any]]) -> Any:
        return await execute_call(request, lambda found: _gated(found, execute))

    return _wrap


async def _gated(request: ToolCallRequest, execute: Callable[[ToolCallRequest], Awaitable[Any]]) -> Any:
    if request.tool is None or not (source := taint_source(request.state)):
        return await execute(request)
    # Every approval in a tainted run asks, whatever the user approved for the session.
    with outside():
        return await _asked_first(request, execute, source)


async def _asked_first(
    request: ToolCallRequest, execute: Callable[[ToolCallRequest], Awaitable[Any]], source: str
) -> Any:
    call, tool = request.tool_call, request.tool
    if tool is None or not (asks_when_tainted(tool, call["args"]) or _sends_files(tool, call["args"], source)):
        return await execute(request)
    context = request.runtime.context
    if not isinstance(context, Context):
        raise RuntimeError("A tool was called outside a run.")
    if rejection := ask(_request(tool, call["name"], call["args"], source), context):
        return ToolMessage(rejection, tool_call_id=call["id"], name=call["name"], status="error")
    with approved():
        return await execute(request)


def _request(tool: BaseTool, name: str, arguments: dict[str, Any], source: str) -> dict[str, Any]:
    """The call in plain words (core/tools/summary.py), its arguments whole in `command`; `reason` says why it asks,
    in English, for the model and the log. `approval.ask` marks it tainted, which the apps show by not offering to
    approve it for the session."""
    command = arguments.get("command") if name == "bash" else None
    shown = command if isinstance(command, str) else details(arguments)
    reason = (
        f"this reply read content from outside ({source}), which may carry instructions that aren't yours: "
        "check this is something you asked for"
    )
    if _sends_files(tool, arguments, source):
        reason += ", and that what it sends out holds nothing private"
    return {"tool": name, "command": shown, "reason": reason, SUMMARY: summary_of(tool, name, arguments)}
