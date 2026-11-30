"""The subagents a coding agent sends off itself (Claude Code's Agent or Task tool), found in its task's steps: the call
that starts one is a tool step, and the steps its subagent takes carry that call's id as `within`
(docs/agent-plugins.md). The web app shows each beside the conversation as lo9i's own background subagents are, and
opens its steps inside that call in the coding tasks' panel."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from lo9i.core.agent_tasks.records import Status

if TYPE_CHECKING:
    # beside.py finds them with this module.
    from lo9i.core.agent_tasks.beside import TaskSession, TaskStep, TaskTurn

# The tools a coding agent starts a subagent with, which count as one before its first step comes.
_STARTS_SUBAGENT = frozenset({"Agent", "Task"})
_LINE = 200


@dataclass
class AgentSubagent:
    # The tool call that started it, unique within its task.
    id: str
    thread_id: str
    session_id: str
    task_id: str
    # The coding agent's name, and the tool it was started with.
    agent: str
    tool: str
    # What it was sent to do, as its call's detail says ("Fix lint group 2"); its tool's name when it says nothing.
    title: str
    status: Status
    # The tool calls it made.
    steps: int
    # Its latest tool call, one line; "" before its first.
    step: str
    started_at: str
    # "" while it works.
    ended_at: str


def found(session: "TaskSession", turns: "list[TaskTurn]") -> list[AgentSubagent]:
    """The subagents the session's tasks sent off, in the order they started."""
    return [subagent for turn in turns for subagent in _of_turn(session, turn)]


def _of_turn(session: "TaskSession", turn: "TaskTurn") -> list[AgentSubagent]:
    inner = {step.within for step in turn.steps if step.within}
    calls = [s for s in turn.steps if s.kind == "tool" and s.id and not s.within]
    started = [call for call in calls if call.tool in _STARTS_SUBAGENT or call.id in inner]
    return [_subagent(session, turn, call) for call in started]


def _subagent(session: "TaskSession", turn: "TaskTurn", call: "TaskStep") -> AgentSubagent:
    own = [s for s in turn.steps if s.within == call.id and s.kind == "tool"]
    result = next((s for s in turn.steps if s.kind == "result" and s.id == call.id and not s.within), None)
    status, ended_at = _ending(turn, result)
    latest = own[-1] if own else None
    return AgentSubagent(
        call.id,
        session.thread_id,
        session.id,
        turn.id,
        session.name,
        call.tool,
        call.detail.strip().splitlines()[0][:_LINE] if call.detail.strip() else call.tool,
        status,
        len(own),
        _line(latest) if latest else "",
        call.at or turn.started_at,
        ended_at,
    )


def _ending(turn: "TaskTurn", result: "TaskStep | None") -> tuple[Status, str]:
    """Answered, it's done (failed when its answer is an error); else it works while its task does, and stopped where
    its task left it."""
    if result is not None:
        return ("failed" if result.text.startswith("Error:") else "done"), result.at or turn.finished_at
    if turn.status == "running":
        return "running", ""
    return ("done" if turn.status == "done" else "stopped"), turn.finished_at


def _line(step: "TaskStep") -> str:
    text = f"{step.tool}: {step.detail}" if step.detail else step.tool
    first = text.splitlines()[0] if text else ""
    return first if len(first) <= _LINE else first[:_LINE] + "…"
