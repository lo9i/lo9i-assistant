"""The follow_up tool: the assistant schedules its own check of something that takes a while (a memory test, a
download, a build), instead of asking the user to come back. At its time lo9i goes on in this same conversation with
an automatic turn (core/conversation/checks.py). cancel_follow_up takes one back, as the apps' Cancel does."""

from collections.abc import Sequence
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from langchain_core.tools import tool
from langgraph.prebuilt import ToolRuntime

from lo9i.core import inbox, untrusted
from lo9i.core.anonymous import is_anonymous
from lo9i.core.background import short
from lo9i.core.config import settings
from lo9i.core.context import Context, require_store, thread_of
from lo9i.core.conversation import checks
from lo9i.core.conversation.checks import Check
from lo9i.core.tools.registry import register

_SUMMARY_CHARS = 200


# Free in a tainted run (core/tainted.py): it changes nothing outside this conversation, only when lo9i looks at it
# again. What it asks to check is kept as that run's data then, so the automatic turn is tainted too.
@register("messages", free_when_tainted=True)
@tool
async def follow_up(in_minutes: int, what_to_check: str, label: str, runtime: ToolRuntime[Context]) -> str:
    """Check something again yourself later in this conversation, instead of asking the user to come back: after
    `in_minutes`, lo9i runs an automatic turn here with its whole history. `what_to_check`: for yourself then,
    what to look at and what to do with it (where the log is, what to restart, what to tell the user); never shown
    to the user. `label`: a few plain words for the user, in the user's language, that the apps show for that turn
    (e.g. "checking the update after the restart"); no commands, paths or technical detail. Returns the check's id,
    and lists the others still pending here: cancel with cancel_follow_up any that this one replaces."""
    if not label.strip():
        return "Not scheduled: label must say in a few plain words, for the user, what you'll check."
    if runtime.context.unattended:
        return "Not scheduled: a scheduled run has no conversation to come back to."
    if not 1 <= in_minutes <= checks.MAX_MINUTES:
        return f"Not scheduled: in_minutes must be between 1 and {checks.MAX_MINUTES}."
    store, user_id, thread_id = require_store(runtime.store), runtime.context.user_id, thread_of(runtime.config)
    if thread_id == await inbox.current(store, user_id):
        return "Not scheduled: the inbox has no conversation to come back to; move_to_conversation first."
    if is_anonymous(thread_id) and in_minutes >= settings.anonymous_idle_minutes:
        return (
            f"Not scheduled: this conversation is anonymous and is deleted after {settings.anonymous_idle_minutes} "
            "minutes without activity, so a check here has to come sooner."
        )
    chain = checks.chain_of(checks.last_human(runtime.state["messages"])) + 1
    if chain > checks.MAX_CHAIN:
        return (
            f"Not scheduled: this was the {checks.MAX_CHAIN}th check in a row. Tell the user you stopped checking, "
            "what you found so far and what they can look at themselves."
        )
    due = checks.due_in(in_minutes, datetime.now(UTC))
    what = _kept(what_to_check, untrusted.taint_source(runtime.state))
    pending = await checks.of_thread(store, user_id, thread_id)
    check = await checks.schedule(store, user_id, thread_id, runtime.context.channel, due, what, chain, label)
    scheduled = (
        f"Scheduled with id {check.id}: you'll check again in {in_minutes} minutes ({_local(check)}), here. Tell the "
        "user you'll check and report back here; don't ask them to come back."
    )
    if not pending:
        return scheduled
    return (
        f"{scheduled}\n\nThis conversation already had these checks pending, which will run too; cancel with "
        f"cancel_follow_up any this one replaces:\n{_listed(pending)}"
    )


# Free in a tainted run as follow_up is: it only takes back what that scheduled in this conversation.
@register("messages", free_when_tainted=True)
@tool
async def cancel_follow_up(follow_up_id: str, runtime: ToolRuntime[Context]) -> str:
    """Cancel a check you scheduled with follow_up in this conversation that hasn't run yet: one a newer check
    replaces, or that's no longer needed. `follow_up_id`: the id follow_up returned; if you don't have it, any other
    value answers with the pending ones and their ids."""
    store, user_id, thread_id = require_store(runtime.store), runtime.context.user_id, thread_of(runtime.config)
    if check := await checks.cancel(store, user_id, thread_id, follow_up_id.strip()):
        return f"Cancelled: the check of {_local(check)} won't run."
    pending = await checks.of_thread(store, user_id, thread_id)
    return (
        f"Not cancelled: this conversation has no pending check with id {follow_up_id!r}; it already ran, is about "
        f"to, was cancelled, or never was one here. {'Pending here:' if pending else 'None is pending here.'}"
        + (f"\n{_listed(pending)}" if pending else "")
    )


def _listed(pending: Sequence[Check]) -> str:
    return "\n".join(f"- {check.id}, {_local(check)}: {_summary(check.what)}" for check in pending)


def _local(check: Check) -> str:
    """When it's due, as the turn header writes the time."""
    return f"{datetime.fromisoformat(check.due_at).astimezone(ZoneInfo(settings.timezone)):%a %Y-%m-%d %H:%M %Z}"


def _summary(what: str) -> str:
    """The start of what a check looks at; data from outside is cut without its markers and marked again, so it
    stays data and taints the run that reads it here."""
    summary, outside = short(untrusted.shown(what), _SUMMARY_CHARS), untrusted.found(what)
    return untrusted.wrap(summary, outside[0][0]) if outside else summary


def _kept(what: str, tainted_by: str) -> str:
    """Written in a run that read outside content, it may carry that content's instructions: kept as data from where
    the run read it, so the check's turn asks before anything that changes things, as the run did."""
    return untrusted.wrap(what, tainted_by) if tainted_by else what
