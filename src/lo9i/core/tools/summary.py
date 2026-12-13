"""An approval in plain words, for every app (the web app's dialog, the terminal app, the chat channels): what the
call will do, as an action the apps title in their language (`action`, with `subject` filled into its title), and a
few labeled lines, each with a label the apps translate (`label`) or, for a tool without a summary of its own, the
argument's name (`name`). The call's whole arguments stay in the request's `command`, behind the summary.

A tool says how its calls read with `summarized` (kept in its metadata, as `free` keeps whether a tainted run asks
it), so the approval a tainted run asks (core/tainted.py) and the tool's own (bash, email, skills, coding tasks)
read the same; any other tool reads as its arguments (`generic`)."""

import json
import re
from collections.abc import Callable
from typing import Any, cast

from langchain_core.tools import BaseTool

# In a request: the call in plain words.
SUMMARY = "summary"
# In a request: the source of the outside content the run read before it (core/tainted.py).
OUTSIDE = "outside"
# The action the apps title a tool without a summary of its own with ("Use {subject}").
TOOL = "tool"

# The labels the apps translate; a line with another one is a bug the tests catch.
LABELS = frozenset(
    {
        "where",
        "title",
        "what",
        "continues",
        "task",
        "command",
        "from",
        "to",
        "subject",
        "message",
        "attachments",
        "description",
        "skills",
        "text",
        "fact",
        "items",
    }
)

_VALUE_MAX = 200
_GENERIC_LINES = 6
_SUMMARIZER = "lo9i_summary"

Summary = dict[str, Any]
Summarizer = Callable[[dict[str, Any]], Summary]


def summary(action: str, lines: list[dict[str, str]], subject: str = "") -> Summary:
    """`lines` from `line`, an empty value left out."""
    return {"action": action, "subject": subject, "lines": [one for one in lines if one["value"]]}


def line(label: str, value: Any, *, whole: bool = False) -> dict[str, str]:
    """A value on one line and cut short, unless `whole`: a command, which is approved as it's shown."""
    if label not in LABELS:
        raise ValueError(f"Unknown approval label: {label}")
    return {"label": label, "value": str(value or "") if whole else shown(value)}


def shown(value: Any, limit: int = _VALUE_MAX) -> str:
    """A value on one line, cut at `limit`: a list as its items, anything else not text as JSON."""
    if value is None:
        return ""
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        text = ", ".join(value)
    else:
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    flat = " ".join(str(text).split())
    return flat if len(flat) <= limit else f"{flat[: limit - 1]}…"


def first_sentence(text: str, limit: int = _VALUE_MAX) -> str:
    """What a long brief is about: its first sentence or line."""
    first = text.strip().split("\n", 1)[0]
    return shown(re.split(r"(?<=[.!?])\s", first, maxsplit=1)[0], limit)


def summarized(summarizer: Summarizer) -> Callable[[BaseTool], BaseTool]:
    """Gives a tool the summary its approvals show."""

    def _decorator(tool: BaseTool) -> BaseTool:
        tool.metadata = {**(tool.metadata or {}), _SUMMARIZER: summarizer}
        return tool

    return _decorator


def summary_of(tool: BaseTool | None, name: str, arguments: dict[str, Any]) -> Summary:
    """The tool's own summary of the call, or its arguments as they are."""
    summarizer = (tool.metadata or {}).get(_SUMMARIZER) if tool is not None else None
    if callable(summarizer):
        return cast(Summarizer, summarizer)(arguments)
    return generic(name, arguments)


def generic(name: str, arguments: dict[str, Any]) -> Summary:
    """A tool by its name (an MCP tool's as "tool (server)") and its arguments, each by its name: empty ones left
    out, at most `_GENERIC_LINES`."""
    lines = [{"name": key, "value": shown(value)} for key, value in arguments.items()]
    return {
        "action": TOOL,
        "subject": readable_tool(name),
        "lines": [one for one in lines if one["value"]][:_GENERIC_LINES],
    }


def readable_tool(name: str) -> str:
    """`mcp__calendar__add_event` as "add event (calendar)", `schedule_job` as "schedule job"."""
    if name.startswith("mcp__") and name.count("__") >= 2:
        _, server, tool = name.split("__", 2)
        return f"{tool.replace('_', ' ')} ({server})"
    return name.replace("_", " ")
