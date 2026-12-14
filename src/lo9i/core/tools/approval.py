"""Asking the user before a risky action. In unattended runs (scheduled jobs) the request goes to
the user's connected chat channels (core/approvals.py); otherwise nobody can answer, so the
action is denied and the denial is marked, so the job is recorded as needing attention.

A request asked is recorded where its run surfaces it (core/agent/runs.py); one decided here without asking (approved
for the session, denied in a run nobody watches) is recorded here (core/approval_log/)."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from langgraph.config import get_config
from langgraph.types import interrupt

from lo9i.core.approval_log.records import BY_SESSION, DENIED, Status
from lo9i.core.approval_log.records import TAINTED as TAINTED
from lo9i.core.context import Context, thread_of
from lo9i.core.events import MOVED_ON, REJECTED

# Appears in the tool result of every automatic denial; the scheduler looks for it.
UNATTENDED_DENIAL = "[denied: unattended run]"
# In a request: the tool call it's asked for, so the apps show it waiting on that call's card.
CALL_ID = "call_id"

# The tool call running, set around each call of the tool nodes (core/graph.py::asking_for_calls).
_call: ContextVar[str] = ContextVar("call", default="")

# Set while a tool runs whose call the user already approved (core/untrusted.py): its own first ask passes.
_approved: ContextVar[bool] = ContextVar("approved", default=False)


# Set while a tool runs in a run tainted by outside content (core/tainted.py): its approvals always ask.
_outside: ContextVar[bool] = ContextVar("outside", default=False)


@contextmanager
def outside() -> Iterator[None]:
    """The call made inside runs in a tainted run: its approvals ask each time and aren't approved for the session."""
    token = _outside.set(True)
    try:
        yield
    finally:
        _outside.reset(token)


@contextmanager
def for_call(call_id: str) -> Iterator[None]:
    """What `ask` asks inside is asked for the tool call `call_id`."""
    token = _call.set(call_id)
    try:
        yield
    finally:
        _call.reset(token)


@contextmanager
def approved() -> Iterator[None]:
    """The call made inside was approved: the first `ask` it makes isn't asked again. Later ones are (a server asking
    for text mid-call is another matter)."""
    token = _approved.set(True)
    try:
        yield
    finally:
        _approved.reset(token)


def ask(request: dict[str, Any], context: Context) -> str | None:
    """Pause for approval. Returns None if approved, or a message for the model if not."""
    if _approved.get():
        _approved.set(False)
        return None
    if context.unattended and not context.forwards_approvals:
        _not_asked(request, context, DENIED, "no chat channel connected to ask on")
        return (
            f"{UNATTENDED_DENIAL} Nobody is watching this scheduled run and no chat channel is connected, "
            f"so actions that need approval are denied: {request.get('reason')}."
        )
    if call_id := _call.get():
        request = request | {CALL_ID: call_id}
    if _outside.get():
        request = request | {TAINTED: True}
    elif _granted(request, context):
        _not_asked(request, context, BY_SESSION, "its tool was approved for this conversation's session")
        return None
    decision = interrupt(request)
    if decision.get("approved"):
        if decision.get("session") and not request.get(TAINTED):
            _grant(request, context)
        return None
    return _rejected(decision.get("reason") or "no reason given")


def _granted(request: dict[str, Any], context: Context) -> bool:
    """The user approved this tool for the rest of the conversation ("Approve for this session")."""
    approvals, tool = context.session_approvals, request.get("tool")
    return approvals is not None and bool(tool) and approvals.granted(thread_of(get_config()), str(tool))


def _grant(request: dict[str, Any], context: Context) -> None:
    if context.session_approvals is not None and request.get("tool"):
        context.session_approvals.grant(thread_of(get_config()), str(request["tool"]))


def _not_asked(request: dict[str, Any], context: Context, status: Status, note: str) -> None:
    if context.approval_log is not None:
        thread = thread_of(get_config())
        context.approval_log.not_asked_soon(request, thread, context.channel, status, note)


def _rejected(reason: str) -> str:
    """What the model reads when the user said no: left at that, it went on with another way of doing the same."""
    if reason == MOVED_ON:
        return (
            f"{REJECTED} ({reason}). Don't do it or anything else toward that request: answer their "
            "new message, and ask before doing more for the request."
        )
    return (
        f"{REJECTED} ({reason}). Stop: don't try it another way or take any other action toward this "
        "request. Ask the user how they want to go on, and wait for their answer."
    )
