"""The approvals table in lo9i.db: a row per request, written as it's asked and again as it's answered, the first
answer winning (a scheduled run's request answered on a chat channel is then resumed by the scheduler, which says
nothing new). Every request and answer is a line in the daemon's log too, and an `approvals` event tells the apps."""

import asyncio
import logging
import uuid
from collections.abc import Collection, Coroutine
from datetime import UTC, datetime
from typing import Any

import aiosqlite
from langgraph.store.base import BaseStore

from lo9i.core.anonymous import is_anonymous
from lo9i.core.approval_log import sources
from lo9i.core.approval_log.records import (
    DENIED,
    EXPIRED,
    PENDING,
    TAINTED,
    Approval,
    Source,
    Status,
    is_approval,
    status_of,
)
from lo9i.core.bus import EventBus
from lo9i.core.config import settings

logger = logging.getLogger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS approvals (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    source_kind TEXT NOT NULL,
    source_id TEXT NOT NULL,
    source_title TEXT NOT NULL,
    thread_id TEXT NOT NULL,
    tool TEXT NOT NULL,
    summary TEXT NOT NULL,
    command TEXT NOT NULL,
    reason TEXT NOT NULL,
    sent_to TEXT NOT NULL,
    tainted INTEGER NOT NULL,
    status TEXT NOT NULL,
    responded_at TEXT NOT NULL,
    responded_on TEXT NOT NULL,
    note TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS approvals_created ON approvals (created_at);
"""

_COLUMNS = (
    "id, created_at, source_kind, source_id, source_title, thread_id, tool, summary, command, reason, sent_to, "
    "tainted, status, responded_at, responded_on, note"
)
# The newest kept; older ones go as new ones come.
KEPT = 2000
_COMMAND_CHARS = 4000
_NOTE_CHARS = 300


class ApprovalLog:
    def __init__(self, conn: aiosqlite.Connection, store: BaseStore, bus: EventBus | None = None) -> None:
        self._conn = conn
        self._store = store
        self._bus = bus
        # Writes started from code that can't wait for them (core/tools/approval.py is synchronous), kept until done.
        self._writing: set[asyncio.Task[Any]] = set()

    async def setup(self) -> None:
        await self._conn.executescript(_SCHEMA)

    async def asked(
        self,
        interrupt_id: str,
        request: dict[str, Any],
        thread_id: str,
        sent_to: Collection[str] = (),
        source: Source | None = None,
    ) -> bool:
        """Records a request the first time it's asked; False when it was already (a run that stopped for several
        surfaces those not answered again) or it isn't an approval. `source` is read from `thread_id` unless given."""
        if not is_approval(request):
            return False
        found = source or await sources.source(self._store, settings.owner_id, thread_id, request)
        approval = _approval(interrupt_id, request, found, list(sent_to))
        cursor = await self._conn.execute(
            f"INSERT OR IGNORE INTO approvals ({_COLUMNS}) VALUES ({', '.join('?' * 16)})", _row(approval)
        )
        if not cursor.rowcount:
            return False
        await self._keep_latest()
        _log_asked(approval)
        self._changed(interrupt_id, PENDING)
        return True

    async def sent(self, interrupt_id: str, channel: str) -> None:
        """It was forwarded to a chat channel too (core/approvals.py)."""
        row = await self._fetch("SELECT sent_to FROM approvals WHERE id = ?", (interrupt_id,))
        if row is None or channel in (shown := _channels(row[0])):
            return
        await self._conn.execute(
            "UPDATE approvals SET sent_to = ? WHERE id = ?", (",".join([*shown, channel]), interrupt_id)
        )
        logger.info("Approval %s forwarded to %s.", interrupt_id, channel)
        self._changed(interrupt_id, PENDING)

    async def answered(self, interrupt_id: str, decision: dict[str, Any], channel: str) -> bool:
        """False when it isn't recorded or was answered already."""
        row = await self._fetch("SELECT tainted FROM approvals WHERE id = ? AND status = ?", (interrupt_id, PENDING))
        if row is None:
            return False
        status = status_of(decision, bool(row[0]))
        note = str(decision.get("reason") or "")[:_NOTE_CHARS] if status == DENIED else ""
        return await self._respond(interrupt_id, status, channel, note)

    async def expired(self, interrupt_id: str, note: str) -> bool:
        """Nobody answered in time."""
        return await self._respond(interrupt_id, EXPIRED, "", note)

    def answered_soon(self, interrupt_id: str, decision: dict[str, Any], channel: str) -> None:
        """`answered`, from code that can't wait for it. Started before the answer is passed on, so it's written
        before whatever the answer resumes records it again."""
        self._soon(self.answered(interrupt_id, decision, channel))

    def not_asked_soon(self, request: dict[str, Any], thread_id: str, channel: str, status: Status, note: str) -> None:
        """A request decided without asking (approved for the session, or denied in a run nobody watches), recorded
        from code that can't wait for it."""
        self._soon(self._not_asked(request, thread_id, channel, status, note))

    async def listed(self, limit: int = 50, status: str = "") -> list[Approval]:
        """The newest first, with `status` only when given."""
        where, args = ("WHERE status = ?", (status, limit)) if status else ("", (limit,))
        cursor = await self._conn.execute(
            f"SELECT {_COLUMNS} FROM approvals {where} ORDER BY created_at DESC, rowid DESC LIMIT ?", args
        )
        return [_from_row(tuple(row)) for row in await cursor.fetchall()]

    async def until_written(self) -> None:
        """Returns once the writes started with the `_soon` methods are done."""
        while self._writing:
            await asyncio.gather(*list(self._writing), return_exceptions=True)

    async def forget(self, thread_id: str) -> None:
        """An anonymous conversation ended (core/agent/anonymous.py): its requests go with it."""
        await self.until_written()
        await self._conn.execute("DELETE FROM approvals WHERE thread_id = ?", (thread_id,))
        self._changed("", EXPIRED)

    async def _not_asked(
        self, request: dict[str, Any], thread_id: str, channel: str, status: Status, note: str
    ) -> None:
        interrupt_id = uuid.uuid4().hex
        if await self.asked(interrupt_id, request, thread_id, [channel] if channel else []):
            await self._respond(interrupt_id, status, channel, note)

    async def _respond(self, interrupt_id: str, status: Status, channel: str, note: str) -> bool:
        """Only a pending request is answered: the first answer wins."""
        cursor = await self._conn.execute(
            "UPDATE approvals SET status = ?, responded_at = ?, responded_on = ?, note = ? WHERE id = ? AND status = ?",
            (status, datetime.now(UTC).isoformat(), channel, note, interrupt_id, PENDING),
        )
        if not cursor.rowcount:
            return False
        logger.info("Approval %s %s%s%s.", interrupt_id, status, f" on {channel}" if channel else "", _why(note))
        self._changed(interrupt_id, status)
        return True

    async def _fetch(self, sql: str, args: tuple[Any, ...]) -> Any:
        cursor = await self._conn.execute(sql, args)
        return await cursor.fetchone()

    async def _keep_latest(self) -> None:
        await self._conn.execute(
            "DELETE FROM approvals WHERE rowid NOT IN "
            "(SELECT rowid FROM approvals ORDER BY created_at DESC, rowid DESC LIMIT ?)",
            (KEPT,),
        )

    def _changed(self, interrupt_id: str, status: Status) -> None:
        if self._bus is not None:
            self._bus.publish("approvals", id=interrupt_id, status=status)

    def _soon(self, write: Coroutine[Any, Any, Any]) -> None:
        task = asyncio.get_running_loop().create_task(_logged(write))
        self._writing.add(task)
        task.add_done_callback(self._writing.discard)


async def _logged(write: Coroutine[Any, Any, Any]) -> None:
    """A record that can't be written is logged: it never fails the approval it records."""
    try:
        await write
    except Exception:
        logger.exception("Couldn't record an approval")


def _approval(interrupt_id: str, request: dict[str, Any], source: Source, sent_to: list[str]) -> Approval:
    return Approval(
        id=interrupt_id,
        created_at=datetime.now(UTC).isoformat(),
        source=source,
        tool=str(request.get("tool") or ""),
        summary=sources.summary_line(request),
        command=str(request.get("command") or "")[:_COMMAND_CHARS],
        reason=str(request.get("reason") or ""),
        sent_to=sent_to,
        tainted=bool(request.get(TAINTED)),
    )


def _row(a: Approval) -> tuple[Any, ...]:
    s = a.source
    return (
        a.id,
        a.created_at,
        s.kind,
        s.id,
        s.title,
        s.thread_id,
        a.tool,
        a.summary,
        a.command,
        a.reason,
        ",".join(a.sent_to),
        int(a.tainted),
        a.status,
        a.responded_at,
        a.responded_on,
        a.note,
    )


def _from_row(row: tuple[Any, ...]) -> Approval:
    (id_, created, kind, source_id, title, thread_id, tool, summary, command, reason, sent_to, tainted, *rest) = row
    status, responded_at, responded_on, note = rest
    source = Source(kind, source_id, title, thread_id)
    return Approval(
        id_,
        created,
        source,
        tool,
        summary,
        command,
        reason,
        _channels(sent_to),
        bool(tainted),
        status,
        responded_at,
        responded_on,
        note,
    )


def _channels(text: str) -> list[str]:
    return [c for c in text.split(",") if c]


def _log_asked(a: Approval) -> None:
    s = a.source
    if is_anonymous(s.thread_id):
        logger.info("Approval %s for %s from an anonymous conversation.", a.id, a.tool or "?")
        return
    where = f"{s.kind} {s.title or s.id}".strip() if s.title or s.id else s.kind
    shown = ", ".join(a.sent_to) or "nobody yet"
    tainted = " (tainted run)" if a.tainted else ""
    logger.info(
        "Approval %s for %s from %s%s, shown on %s: %s. Reason: %s",
        a.id,
        a.tool or "?",
        where,
        tainted,
        shown,
        a.summary,
        a.reason or "none given",
    )


def _why(note: str) -> str:
    return f": {note}" if note else ""
