"""Tool registry. Tool modules register themselves at import time; `tools_for` discovers them. Tools in a group
aren't offered until a conversation loads the group, like a plugin's (core/plugin_loading.py): their definitions
would be in every request otherwise, for tools most conversations never use."""

import importlib
import pkgutil
from collections.abc import Callable, Iterable, Mapping
from typing import Any

from langchain_core.tools import BaseTool

_REGISTRY: dict[str, tuple[str, BaseTool]] = {}
# Tools a subagent gets (core/subagent.py): ones that read or work on this computer. Tools that talk
# to the user, change memory, schedule or send are left to the main agent, so a new tool is left out
# unless it says otherwise.
_FOR_SUBAGENTS: set[str] = set()
# The group each tool loaded on demand belongs to, by tool name.
_GROUPS: dict[str, str] = {}
# The toolset whose tools read or change what lo9i remembers, and the others that read past conversations.
_MEMORY_TOOLSET = "memory"
_READS_PAST: set[str] = set()
# Whether a tool's call, by its arguments, only reads.
OnlyReads = Callable[[Mapping[str, Any]], bool]
# In a tool's metadata: a run that read content from outside calls it without asking (core/untrusted.py), always or
# for the calls that only read.
_FREE_WHEN_TAINTED = "lo9i_free_when_tainted"
# Whether a tool's call, by its arguments, sends text out of this computer.
SendsOut = Callable[[Mapping[str, Any]], bool]
# In a tool's metadata: a run that read content from outside and this computer's files asks before calling it, though
# it's free when tainted.
_SENDS_OUT = "lo9i_sends_out"

# Tool modules live next to this one.
_PACKAGE = __name__.rpartition(".")[0]


def register(
    toolset: str,
    *,
    subagents: bool = False,
    group: str = "",
    free_when_tainted: bool | OnlyReads = False,
    sends_out: SendsOut | None = None,
    reads_past: bool = False,
) -> Callable[[BaseTool], BaseTool]:
    """Add a tool to the registry under a toolset name. With `subagents`, subagents get it too. With `group`, a
    conversation gets it once it loads the group; subagents, which load nothing, get it all the same. Without
    `free_when_tainted`, for a tool that only reads or asks the user anyway, a run that read content from outside
    asks the user before calling it (core/untrusted.py), so a new tool asks unless it says otherwise;
    a function there says it of each call, by its arguments. `sends_out`, for one free then, says which of its calls
    send what they're given out of this computer (a page's address, a search): they ask once the run may have read
    this computer's files too.
    `reads_past`, for a tool outside the memory toolset that tells of other conversations: an anonymous one doesn't get
    it (core/memoryless.py)."""

    def _decorator(tool: BaseTool) -> BaseTool:
        if tool.name in _REGISTRY:
            raise ValueError(f"Tool already registered: {tool.name}")
        _REGISTRY[tool.name] = (toolset, tool)
        if subagents:
            _FOR_SUBAGENTS.add(tool.name)
        if group:
            _GROUPS[tool.name] = group
        if reads_past:
            _READS_PAST.add(tool.name)
        if sends_out is not None:
            tool.metadata = {**(tool.metadata or {}), _SENDS_OUT: sends_out}
        return free(tool, free_when_tainted) if free_when_tainted else tool

    return _decorator


def free(tool: BaseTool, when: bool | OnlyReads = True) -> BaseTool:
    """Marks a tool a run that read content from outside calls without asking, or does `when` its arguments say."""
    tool.metadata = {**(tool.metadata or {}), _FREE_WHEN_TAINTED: when}
    return tool


def is_free_when_tainted(tool: BaseTool, arguments: Mapping[str, Any] | None = None) -> bool:
    free = (tool.metadata or {}).get(_FREE_WHEN_TAINTED, False)
    return bool(free(arguments or {}) if callable(free) else free)


def sends_out(tool: BaseTool, arguments: Mapping[str, Any]) -> bool:
    sends = (tool.metadata or {}).get(_SENDS_OUT)
    return bool(sends(arguments)) if callable(sends) else False


def uses_memory(name: str) -> bool:
    """The tool reads or changes what lo9i remembers, which an anonymous conversation doesn't (core/memoryless.py)."""
    return name in _READS_PAST or (name in _REGISTRY and _REGISTRY[name][0] == _MEMORY_TOOLSET)


def memory_groups() -> set[str]:
    """The groups loaded on demand whose tools use memory."""
    return {group for name, group in _GROUPS.items() if uses_memory(name)}


def tools_for(toolsets: Iterable[str]) -> list[BaseTool]:
    """Tools in the given toolsets, sorted by name so the tool list is stable across calls."""
    _discover()
    wanted = set(toolsets)
    _check_known(wanted)
    return [tool for name, (toolset, tool) in sorted(_REGISTRY.items()) if toolset in wanted]


def offered_tools(toolsets: Iterable[str]) -> list[BaseTool]:
    """The tools of `tools_for` every request offers: those in no group."""
    return [tool for tool in tools_for(toolsets) if tool.name not in _GROUPS]


def tool_groups(toolsets: Iterable[str]) -> dict[str, list[BaseTool]]:
    """The tools of `tools_for` loaded on demand, by group."""
    groups: dict[str, list[BaseTool]] = {}
    for tool in tools_for(toolsets):
        if group := _GROUPS.get(tool.name):
            groups.setdefault(group, []).append(tool)
    return groups


def subagent_tools(toolsets: Iterable[str]) -> list[BaseTool]:
    """The tools of `tools_for` that subagents get."""
    return [tool for tool in tools_for(toolsets) if tool.name in _FOR_SUBAGENTS]


def _discover() -> None:
    package = importlib.import_module(_PACKAGE)
    for module in pkgutil.iter_modules(package.__path__):
        importlib.import_module(f"{_PACKAGE}.{module.name}")


def _check_known(toolsets: set[str]) -> None:
    unknown = toolsets - {toolset for toolset, _ in _REGISTRY.values()}
    if unknown:
        raise ValueError(f"Unknown toolsets: {sorted(unknown)}")
