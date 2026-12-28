"""Checks the assistant scheduled for itself in a conversation (the follow_up tool, core/tools/follow_ups.py, or
a reply that still asked the user to come back later, core/conversation/come_back.py): at its time the daemon runs a
turn there with no message from the user, which says it's an automatic check and what to look at
(core/agent/checks.py, daemon/checks.py). Kept in the Store, so a restart doesn't lose one and a check due while the
daemon was down runs when it starts. A chain of checks, each scheduling the next, stops at MAX_CHAIN."""

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import uuid4

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langgraph.store.base import BaseStore

from lo9i.core import inbox
from lo9i.core.context import Context
from lo9i.core.conversation import come_back

MAX_CHAIN = 6
MAX_MINUTES = 7 * 24 * 60
# The key, in the additional_kwargs of the message a check runs with, of its place in its chain (1 for the first).
CHAIN = "lo9i_check_chain"
_SCAN_LIMIT = 1000


@dataclass(frozen=True)
class Check:
    id: str
    thread_id: str
    # The channel the conversation was on when it was scheduled: the check runs from it.
    channel: str
    # UTC, ISO.
    due_at: str
    # For the assistant: what to look at then.
    what: str
    # Its place in its chain: 1 when the user's turn scheduled it.
    chain: int
    # For the user, in their language: the few words the apps show for its turn ("checking the update after the
    # restart"). "" for one lo9i scheduled itself, which shows only as an automatic check: `what` is never shown.
    label: str = ""


# The checks that ran a conversation keeps, the newest.
KEPT_RAN = 20


@dataclass(frozen=True)
class RanCheck:
    """A check that ran, or runs now: how its turn went, for the apps."""

    id: str
    thread_id: str
    label: str
    started_at: str
    # failed: its turn did; stopped: the user stopped it, or the daemon did.
    status: Literal["running", "done", "failed", "stopped"] = "running"
    ended_at: str = ""
    # What went wrong when it failed.
    error: str = ""


def _namespace(user_id: str) -> tuple[str, ...]:
    return ("follow_up_checks", user_id)


def _ran_namespace(user_id: str, thread_id: str) -> tuple[str, ...]:
    return ("ran_follow_up_checks", user_id, thread_id)


def chain_of(message: BaseMessage | None) -> int:
    """The place in its chain of the check `message` runs, 0 for any other message."""
    if not isinstance(message, HumanMessage):
        return 0
    chain = message.additional_kwargs.get(CHAIN)
    return chain if isinstance(chain, int) else 0


def last_human(messages: Sequence[BaseMessage]) -> HumanMessage | None:
    return next((m for m in reversed(messages) if isinstance(m, HumanMessage)), None)


async def schedule(
    store: BaseStore,
    user_id: str,
    thread_id: str,
    channel: str,
    due: datetime,
    what: str,
    chain: int,
    label: str = "",
) -> Check:
    check = Check(uuid4().hex[:12], thread_id, channel, due.astimezone(UTC).isoformat(), what, chain, label.strip())
    await store.aput(_namespace(user_id), check.id, asdict(check))
    return check


def due_in(minutes: int, now: datetime) -> datetime:
    return now + timedelta(minutes=minutes)


async def every(store: BaseStore, user_id: str) -> list[Check]:
    """Every check scheduled, soonest first."""
    items = await store.asearch(_namespace(user_id), limit=_SCAN_LIMIT)
    return sorted((Check(**item.value) for item in items), key=lambda check: check.due_at)


async def of_thread(store: BaseStore, user_id: str, thread_id: str) -> list[Check]:
    return [check for check in await every(store, user_id) if check.thread_id == thread_id]


async def due(store: BaseStore, user_id: str, now: datetime) -> list[Check]:
    return [check for check in await every(store, user_id) if datetime.fromisoformat(check.due_at) <= now]


async def remove(store: BaseStore, user_id: str, check_id: str) -> Check | None:
    item = await store.aget(_namespace(user_id), check_id)
    if item is None:
        return None
    await store.adelete(_namespace(user_id), check_id)
    return Check(**item.value)


async def cancel(store: BaseStore, user_id: str, thread_id: str, check_id: str) -> Check | None:
    """Takes back a check still to run in the conversation, whoever asks (the user in the apps, the assistant with
    cancel_follow_up); the store's `follow_up_checks` event tells the apps. None when the conversation has no such
    check: it ran or was cancelled already, or is another conversation's."""
    if not any(check.id == check_id for check in await of_thread(store, user_id, thread_id)):
        return None
    return await remove(store, user_id, check_id)


async def forget(store: BaseStore, user_id: str, thread_id: str) -> None:
    """For a deleted conversation."""
    for check in await of_thread(store, user_id, thread_id):
        await store.adelete(_namespace(user_id), check.id)
    for ran in await ran_in(store, user_id, thread_id):
        await store.adelete(_ran_namespace(user_id, thread_id), ran.id)


async def record_ran(store: BaseStore, user_id: str, ran: RanCheck) -> None:
    namespace = _ran_namespace(user_id, ran.thread_id)
    await store.aput(namespace, ran.id, asdict(ran))
    for old in (await ran_in(store, user_id, ran.thread_id))[KEPT_RAN:]:
        await store.adelete(namespace, old.id)


async def ran_in(store: BaseStore, user_id: str, thread_id: str) -> list[RanCheck]:
    """The conversation's checks that ran, the latest first."""
    items = await store.asearch(_ran_namespace(user_id, thread_id), limit=_SCAN_LIMIT)
    return sorted((RanCheck(**item.value) for item in items), key=lambda ran: ran.started_at, reverse=True)


async def instead_of_coming_back(
    store: BaseStore, context: Context, thread_id: str, messages: Sequence[BaseMessage], reply: AIMessage
) -> AIMessage:
    """`reply`, when it's the turn's last and still asks the user to come back later to check something, without
    that sentence (unless it says nothing else), a check scheduled for that time instead; else `reply` as it is.
    Not when the turn scheduled one already, in a scheduled run or the inbox (no conversation to come back to), nor
    past the chain's end."""
    if reply.tool_calls or context.unattended or _scheduled_this_turn(messages):
        return reply
    asked = next((come_back.found(text) for text in _texts(reply) if come_back.found(text)), None)
    chain = chain_of(last_human(messages)) + 1
    if asked is None or chain > MAX_CHAIN or thread_id == await inbox.current(store, context.user_id):
        return reply
    what = _ASKED_TO_COME_BACK.format(minutes=asked.minutes, reply=_cut(reply.text, _REPLY_CHARS))
    due = due_in(min(asked.minutes, MAX_MINUTES), datetime.now(UTC))
    await schedule(store, context.user_id, thread_id, context.channel, due, what, chain)
    left = reply.model_copy(update={"content": _without(reply.content, asked.sentence)})
    # A reply that was only that sentence stays: a blank one says nothing.
    return left if left.text.strip() else reply


_REPLY_CHARS = 1500
_ASKED_TO_COME_BACK = (
    "Your reply asked the user to come back in {minutes} minutes to check something; lo9i scheduled this check "
    "instead. Check it now and report here. That reply was:\n\n{reply}"
)


def _scheduled_this_turn(messages: Sequence[BaseMessage]) -> bool:
    start = next((i for i in reversed(range(len(messages))) if isinstance(messages[i], HumanMessage)), 0)
    turn = messages[start:]
    return any(call["name"] == "follow_up" for m in turn if isinstance(m, AIMessage) for call in m.tool_calls)


def _texts(reply: AIMessage) -> list[str]:
    if isinstance(reply.content, str):
        return [reply.content]
    return [str(b.get("text", "")) for b in reply.content if isinstance(b, dict) and b.get("type") == "text"]


def _without(content: str | list[str | dict], sentence: str) -> str | list[str | dict]:
    if isinstance(content, str):
        return come_back.without(content, sentence)
    return [
        {**block, "text": come_back.without(str(block["text"]), sentence)}
        if isinstance(block, dict) and block.get("type") == "text" and sentence in str(block.get("text", ""))
        else block
        for block in content
    ]


def _cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit].rstrip() + "…"
