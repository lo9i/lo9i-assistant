"""A conversation as clients show it: what the user wrote, what the assistant answered, and which
tools it used, each call with its arguments on one line and the start of its output: the whole call loads
when the user opens it (`tool_call`), and each step inside it when that's opened (`tool_call_step`). Turn
headers are left out; a quick exchange the inbox carried to the
conversation shows before the message that followed it up (core/conversation/carried.py). A reply of an
agent the conversation was handed to shows its steps as they were shown live: its thinking, its text, each
tool call with its output, and the messages the user sent it while it worked (core/agent_tasks/steps.py). A
delegate call shows the subagent's tool calls inside it, as they streamed live (core/subagent_steps.py)."""

import json
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.messages.tool import ToolCall

from lo9i.core import subagent_steps, untrusted
from lo9i.core.agent_tasks.steps import (
    STEPS,
    TAKEN,
    UNANSWERED,
    WITHDRAWN,
    Upload,
    args_of,
    files_of,
    parse,
    waiting,
)
from lo9i.core.conversation import briefs, called_at, carried, ended, failed, own_model, resent
from lo9i.core.conversation.dispatched import DISPATCH_ID, REPLACES_LINE
from lo9i.core.conversation.turn_header import channel_of, is_header, written_at
from lo9i.core.events import REJECTED
from lo9i.core.subagent_steps import SubagentStatus
from lo9i.core.tools.summary import PURPOSE
from lo9i.core.voice import spoken

# The most of a call's arguments and of its output history sends: enough to tell what the call was, without
# sending every page or file it read each time a conversation is shown.
_DETAIL = 120
_OUTPUT = 200
# A handed-off agent's tool call is named after its reply and its place among the reply's calls (`_agent_id`).
_AGENT = "agent~"


@dataclass
class ShownStep:
    """A tool call inside a delegate call (its subagent's), a task_status call (the task's) or a handed-off
    agent's call (its own subagent's): its arguments and the start of its output, `partial` when they leave
    something out, so the whole step is worth loading (`tool_call_step`)."""

    name: str
    args: dict[str, Any]
    output: str
    partial: bool = False
    # When it started, as ISO 8601; "" when not known.
    at: str = field(default="", compare=False)


@dataclass
class ShownMessage:
    # user | assistant | tool | thinking | carried (Markdown of a quick exchange from the inbox) | notice
    # (background work that ended, which the assistant followed up on unasked) | error (what a run that failed
    # ended with, conversation/failed.py) | brief (a coding task the assistant wrote for the agent it handed the
    # conversation to, conversation/briefs.py; `agent` names it) | model (the user changed the conversation's model to
    # the one `text` names, conversation/own_model.py)
    role: str
    # A tool's name for a tool.
    text: str
    # A handed-off agent's tool call: what it was about (a command, a file), and its output. A delegate call:
    # its task and the subagent's answer. Any other call of the assistant's: its arguments on one line and the
    # start of its output.
    detail: str = ""
    output: str = ""
    # A delegate call's, or a handed-off agent's call that started a subagent of its own: the subagent's tool
    # calls.
    steps: list[ShownStep] = field(default_factory=list)
    # The inbox's record of a message it sent on: the message's id, to move it (core/conversation/dispatched.py).
    dispatch_id: str = ""
    # A tool call: its id (a handed-off agent's is made up, `_agent_id`), and whether `detail` (its arguments on
    # one line) and `output` leave something out, so the whole call is worth loading (`tool_call`).
    call_id: str = ""
    partial: bool = False
    # A brief: the agent it's for.
    agent: str = ""
    # What the user sent while an update installed, kept until lo9i is back on it (core/conversation/held.py): the
    # id its run is announced with (`held` in its `run` event) once it runs.
    held: str = ""
    # A message the user sent a handed-off agent while it worked that it never got to: the run was stopped or failed,
    # and it went to the agent as the next message (`resent` there, core/conversation/resent.py).
    untaken: bool = False
    resent: bool = False
    # A live voice call's (core/voice/): "said" in it, by the user or the voice, or "asked", the voice's request to the
    # assistant.
    voice: str = ""
    # When it was written, as ISO 8601: a tool call when it started, a user message by its turn header, a reply when
    # the model answered with it; "" when that isn't known (kept from before).
    at: str = ""
    # A user message: its id, to read it as the model received it (conversation/received.py).
    message_id: str = ""
    # A delegate call: how its subagent did (its status line); None for any other call, or one kept before.
    subagent: SubagentStatus | None = None
    # A tool call the user rejected when it asked for approval.
    denied: bool = False


@dataclass
class ShownCall:
    """A tool call of the assistant's in full, loaded when the user opens it."""

    name: str
    args: dict[str, Any]
    output: str
    # Its output is data from outside (core/untrusted.py), which reading it again keeps marked, and whether it
    # taints the run that reads it.
    outside: bool = False
    taints: bool = False


def _shown_call(name: str, args: dict[str, Any], output: str) -> ShownCall:
    """Its output without the markers the model reads, which `outside` keeps."""
    return ShownCall(name, args, untrusted.shown(output), untrusted.holds(output), untrusted.taints(output))


def shown(messages: Sequence[BaseMessage]) -> list[ShownMessage]:
    results = {m.tool_call_id: m for m in messages if isinstance(m, ToolMessage)}
    replaced = {
        _dispatch_id(m) for m in messages if isinstance(m, AIMessage) and m.response_metadata.get(REPLACES_LINE)
    }
    kept = [m for m in messages if not (_dispatch_id(m) in replaced and not m.response_metadata.get(REPLACES_LINE))]
    return [m for message in kept for m in _shown(message, results)]


def _dispatch_id(message: BaseMessage) -> str | None:
    """The id of the message an inbox line is about; None for any other message."""
    return message.response_metadata.get(DISPATCH_ID) if isinstance(message, AIMessage) else None


def _shown(message: BaseMessage, results: dict[str, ToolMessage]) -> list[ShownMessage]:
    if isinstance(message, HumanMessage) and (notice := ended.follow_up_notice(message)):
        return [ShownMessage("notice", notice)]
    if isinstance(message, HumanMessage) and (agent := briefs.agent_of(message)):
        return [ShownMessage("brief", _text(message.content, skip_header=True), agent=agent)]
    if isinstance(message, HumanMessage):
        exchange = carried.of(message)
        before = [ShownMessage("carried", carried.shown(exchange))] if exchange else []
        text = _text(message.content, skip_header=True)
        written = written_at(message)
        said = ShownMessage(
            "user", text, resent=resent.of(message), voice=_voice(message), message_id=message.id or "", at=written
        )
        return [*before, said]
    if (mark := failed.of(message)) is not None:
        return [ShownMessage("error", str(mark.get("error", "")))]
    if (changed := own_model.of(message)) is not None:
        return [ShownMessage("model", str(changed.get("name", "")))]
    if isinstance(message, AIMessage) and (steps := message.response_metadata.get(STEPS)):
        unanswered = bool(message.response_metadata.get(UNANSWERED))
        return [_cut(m) for m in _agent_reply(steps, _text(message.content), message.id or "", unanswered)]
    if isinstance(message, AIMessage):
        text = _text(message.content)
        at = called_at.of(message)
        calls = [replace(_call(call, results.get(call["id"] or "")), at=at) for call in message.tool_calls]
        dispatch_id = message.response_metadata.get(DISPATCH_ID, "")
        said = ShownMessage("assistant", text, dispatch_id=dispatch_id, voice=_voice(message), at=at)
        return [*([said] if text else []), *calls]
    return []


def _voice(message: BaseMessage) -> str:
    if spoken.is_spoken(message):
        return "said"
    return "asked" if channel_of(message) == spoken.VOICE_CHANNEL else ""


def tool_call(messages: Sequence[BaseMessage], call_id: str) -> ShownCall | None:
    """The call with that id, with all its arguments and its whole output; "" until it has one."""
    if call_id.startswith(_AGENT):
        agent_call = _agent_call(messages, call_id)
        return None if agent_call is None else ShownCall(agent_call.text, _about(agent_call.detail), agent_call.output)
    call = _assistant_call(messages, call_id)
    if call is None:
        return None
    result = _result(messages, call_id)
    return _shown_call(call["name"], call["args"], result.text if result is not None else "")


def tool_call_step(messages: Sequence[BaseMessage], call_id: str, index: int) -> ShownCall | None:
    """The step at `index` (from 0) inside the call with that id, with all its arguments and its whole output."""
    steps = _whole_steps(messages, call_id)
    if not 0 <= index < len(steps):
        return None
    return _shown_call(steps[index].name, steps[index].args, steps[index].output)


def _whole_steps(messages: Sequence[BaseMessage], call_id: str) -> list[ShownStep]:
    if call_id.startswith(_AGENT):
        agent_call = _agent_call(messages, call_id)
        return agent_call.steps if agent_call is not None else []
    result = _result(messages, call_id) if _assistant_call(messages, call_id) is not None else None
    return (
        [ShownStep(s.name, s.args, s.output, at=s.at) for s in subagent_steps.of(result)] if result is not None else []
    )


def _assistant_call(messages: Sequence[BaseMessage], call_id: str) -> ToolCall | None:
    calls = (call for m in messages if isinstance(m, AIMessage) for call in m.tool_calls if call["id"] == call_id)
    return next(calls, None)


def _result(messages: Sequence[BaseMessage], call_id: str) -> ToolMessage | None:
    return next((m for m in messages if isinstance(m, ToolMessage) and m.tool_call_id == call_id), None)


def _agent_call(messages: Sequence[BaseMessage], call_id: str) -> ShownMessage | None:
    """A handed-off agent's call, whole, from the reply its id names."""
    message_id = call_id.removeprefix(_AGENT).rpartition("~")[0]
    reply = next((m for m in messages if isinstance(m, AIMessage) and m.id == message_id), None)
    if reply is None or not (lines := reply.response_metadata.get(STEPS)):
        return None
    calls = _agent_reply(lines, _text(reply.content), message_id, bool(reply.response_metadata.get(UNANSWERED)))
    return next((m for m in calls if m.call_id == call_id), None)


def _call(call: ToolCall, result: ToolMessage | None) -> ShownMessage:
    """A tool call; a delegate call with its task, the subagent's steps and its answer, and a task_status call
    that waited with the task's steps and its state."""
    if result is None or not (steps := subagent_steps.of(result)):
        return _preview(call, result)
    about = str(call["args"].get("task") or call["args"].get("task_id", ""))
    whole = [ShownStep(s.name, s.args, untrusted.shown(s.output), at=s.at) for s in steps]
    subagent = subagent_steps.status_of(result)
    shown = ShownMessage(
        "tool",
        call["name"],
        detail=about,
        output=untrusted.shown(result.text),
        steps=whole,
        call_id=call["id"] or "",
        subagent=subagent,
    )
    return _cut(shown)


def _cut(message: ShownMessage) -> ShownMessage:
    """A call with steps, or a handed-off agent's, as history sends it: the start of what it was about, of its
    output and of each step's."""
    if message.role != "tool" or not message.call_id:
        return message
    detail, output = _start(message.detail, _DETAIL), _start(message.output, _OUTPUT)
    partial = detail != message.detail or output != message.output
    steps = [_cut_step(step) for step in message.steps]
    return replace(message, detail=detail, output=output, steps=steps, partial=partial)


def _cut_step(step: ShownStep) -> ShownStep:
    output = _start(step.output, _OUTPUT)
    line = _one_line(step.args)
    args = step.args if len(line) <= _DETAIL else {"detail": _start(line, _DETAIL)}
    return ShownStep(step.name, args, output, partial=output != step.output or args is not step.args, at=step.at)


def _about(detail: str) -> dict[str, Any]:
    return {"detail": detail} if detail else {}


def _preview(call: ToolCall, result: ToolMessage | None) -> ShownMessage:
    """A call with its arguments on one line, as live cards show a lone one (a command, a file), and the start
    of its output."""
    output = untrusted.shown(result.text) if result is not None else ""
    detail, start = _start(_one_line(_shown_inline(call["args"])), _DETAIL), _start(output, _OUTPUT)
    # Cards show `detail` as the arguments themselves only when they're one text or number on one line.
    exact = _alone(call["args"]) if call["args"] else ""
    whole = detail == exact and start == output
    denied = output.startswith(REJECTED)
    return ShownMessage("tool", call["name"], detail, start, call_id=call["id"] or "", partial=not whole, denied=denied)


def _shown_inline(args: dict[str, Any]) -> dict[str, Any]:
    """The arguments a card shows by its name: a call's `purpose` says what it's for, not what it does, so a bash
    call shows its command alone, as before it had one. Opened, the call shows them all."""
    return {name: value for name, value in args.items() if name != PURPOSE}


def _one_line(args: dict[str, Any]) -> str:
    if (alone := _alone(args)) is not None:
        return " ".join(alone.split())
    return ", ".join(f"{name}: {' '.join(_value(value).split())}" for name, value in args.items())


def _alone(args: dict[str, Any]) -> str | None:
    """The call's one argument when it's text or a number, which live cards show as it is."""
    values = list(args.values())
    if len(values) == 1 and isinstance(values[0], str | int | float) and not isinstance(values[0], bool):
        return str(values[0])
    return None


def _value(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def _start(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit].rstrip() + "…"


def _agent_reply(lines: list[str], reply: str, message_id: str, unanswered: bool = False) -> list[ShownMessage]:
    """Its steps, with its own subagents' tool calls inside the call that started them (their words aren't
    shown, as live); the reply after them unless its last text, after the user's last message to it, already
    said it. Its thinking reads as what it says, as it was shown live (core/agent_tasks/steps.py). Each tool
    call is named after the reply (`message_id`) and its place, to load it whole. When it ended `unanswered`,
    the reply is the note saying how, always shown on its own after the steps, and the messages the user sent it
    that it never got to say so. A message the agent got to only later shows where it got to it; one the user took
    back doesn't show."""
    shown: list[ShownMessage] = []
    calls: dict[str, ShownMessage] = {}
    steps = [parse(line) for line in lines]
    taken = {step.get("id") for step in steps if step.get("kind") == TAKEN}
    withdrawn = {step.get("id") for step in steps if step.get("kind") == WITHDRAWN}
    # The messages that waited for the agent, shown where it took them, as live.
    held: dict[str, ShownMessage] = {}
    for line, step in zip(lines, steps, strict=True):
        kind, message = step.get("kind"), step.get("id", "")
        if within := step.get("within"):
            _add_inner(calls.get(within), step)
        elif kind == TAKEN and message in held:
            shown.append(held.pop(message))
        elif kind == "user" and message not in withdrawn:
            # An answered turn's agent took every message: steps kept before `taken` steps were don't say so.
            untaken = unanswered and waiting(step) and message not in taken
            text = _with_attachments(step.get("text", ""), files_of(line))
            user = ShownMessage("user", text, untaken=untaken, at=step.get("at", ""))
            if waiting(step) and message in taken:
                held[message] = user
            else:
                shown.append(user)
        elif kind not in (TAKEN, WITHDRAWN, "user"):
            _add_step(shown, step, calls)
    # The reply has no time of its own: the agent's last step's.
    last_at = next((step["at"] for step in reversed(steps) if step.get("at")), "")
    if unanswered:
        shown.append(ShownMessage("assistant", reply, at=last_at))
    elif not _said_after_last_message(steps):
        _add_step(shown, {"kind": "text", "text": reply, "at": last_at}, calls)
    return _named(shown, message_id)


def agent_tool_calls(message: AIMessage) -> list[ShownMessage]:
    """A handed-off agent's tool calls in its reply, whole: their outputs and their own subagents' steps uncut."""
    if not (lines := message.response_metadata.get(STEPS)):
        return []
    return [m for m in _agent_reply(lines, _text(message.content), message.id or "") if m.role == "tool"]


def _said_after_last_message(steps: list[dict[str, str]]) -> bool:
    own = [step for step in steps if not step.get("within")]
    last_message = max((i for i, step in enumerate(own) if step.get("kind") == "user"), default=-1)
    return any(step.get("kind") == "text" for step in own[last_message + 1 :])


def _named(shown: list[ShownMessage], message_id: str) -> list[ShownMessage]:
    """Its tool calls with an id each: the reply's and their place among its calls. A note has nothing to load."""
    calls = [m for m in shown if m.role == "tool" and (m.output or m.detail or m.steps)]
    for place, call in enumerate(calls):
        call.call_id = f"{_AGENT}{message_id}~{place}" if message_id else ""
    return shown


def _add_step(shown: list[ShownMessage], step: dict[str, str], calls: dict[str, ShownMessage]) -> None:
    kind, text = step.get("kind"), step.get("text", "")
    if kind in ("text", "thinking") and shown and shown[-1].role == "assistant":
        shown[-1].text += f"\n\n{text}"
        shown[-1].at = step.get("at", "") or shown[-1].at
    elif kind in ("text", "thinking"):
        shown.append(ShownMessage("assistant", text, at=step.get("at", "")))
    elif kind == "tool":
        shown.append(
            call := ShownMessage("tool", step.get("tool", ""), detail=step.get("detail", ""), at=step.get("at", ""))
        )
        calls[step.get("id") or f"#{len(calls)}"] = call
    elif kind == "result":
        _finish(shown, step.get("tool", ""), text)
    else:
        shown.append(ShownMessage("tool", text, at=step.get("at", "")))


def _with_attachments(text: str, files: list[Upload]) -> str:
    """A message the user sent an agent at work, its files named as a message's are (`_block_text`)."""
    return "\n".join(filter(None, [text, *(f"[attachment {f['name']}]" for f in files)]))


def _add_inner(call: ShownMessage | None, step: dict[str, str]) -> None:
    """A step of the agent's own subagent: its tool calls go inside the call that started it."""
    if call is None:
        return
    name = step.get("tool", "")
    if step.get("kind") == "tool":
        call.steps.append(ShownStep(name, args_of(step), "", at=step.get("at", "")))
    elif step.get("kind") == "result":
        index = next((i for i, s in enumerate(call.steps) if s.name == name and not s.output), None)
        if index is not None:
            kept = call.steps[index]
            call.steps[index] = replace(kept, output=step.get("text", "") or "(no output)")


def _finish(shown: list[ShownMessage], tool: str, output: str) -> None:
    """Results carry only the tool's name: they finish its first call still without one."""
    call = next((m for m in shown if m.role == "tool" and m.text == tool and not m.output), None)
    if call is not None:
        call.output = output or "(no output)"


def _text(content: Any, skip_header: bool = False) -> str:
    if isinstance(content, str):
        return content
    blocks = [b for b in content if not (skip_header and is_header(b))]
    return "\n".join(filter(None, map(_block_text, blocks))).strip()


def _block_text(block: Any) -> str:
    if isinstance(block, str):
        return block
    if not isinstance(block, dict):
        return ""
    if block.get("type") == "text":
        return block.get("text", "")
    upload = block.get("value", {}).get("upload") if block.get("type") == "non_standard" else None
    return f"[attachment {upload['name']}]" if upload else ""
