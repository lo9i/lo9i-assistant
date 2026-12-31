"""SQLite storage: the LangGraph checkpointer (conversations) and store (long-term records).

Only the daemon opens the database, so a single file is enough. WAL mode lets the checkpointer,
the store, the usage log, the message search index, the memory vectors and the approvals' record each keep their own
connection. All but the checkpointer's and the store's are read without a lock while other tasks write on them, so
always with core/reading.py, which leaves no read open between two steps.
"""

from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

import aiosqlite
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.store.base import Op, PutOp, Result
from langgraph.store.sqlite.aio import AsyncSqliteStore

from lo9i.core import private_home
from lo9i.core.approval_log.log import ApprovalLog
from lo9i.core.bus import EventBus
from lo9i.core.conversation.search import MessageIndex
from lo9i.core.memory.vectors import MemoryVectors
from lo9i.core.usage.log import UsageLog

# Store namespaces, by their first part, and the event a change to them publishes.
_CHANGE_EVENTS = {
    "profile": "memory",
    "facts": "memory",
    "episodes": "memory",
    # The order the apps show the profile's sections in (core/memory/profile_order.py).
    "profile_order": "memory",
    # Archived parts of conversations waiting for the memory writer (core/conversation/memory_writer.py).
    "memory_pending": "memory_pending",
    "integrations": "integrations",
    # Connected accounts (core/accounts.py) are integrations' settings too.
    "accounts": "integrations",
    "jobs": "jobs",
    "threads": "threads",
    "settings": "settings",
    # How Settings' cards are laid out (core/settings_cards.py): no setting, so nothing else reads again.
    "settings_cards": "settings_cards",
    "conversations": "conversations",
    "anonymous_conversations": "conversations",
    # Each conversation's latest running summary (core/conversation/summaries.py), which routing embeds.
    "conversation_summaries": "conversation_summaries",
    # The files each conversation refers to (core/conversation/file_index.py), which the Files lists show.
    "conversation_files": "conversations",
    # Job results and background work that ended (core/notifications.py).
    "notifications": "notifications",
    # Messages waiting to be sent in a conversation (core/conversation/queued.py), for the daemon to send.
    "queued_messages": "queued_messages",
    # Checks the assistant scheduled for itself in a conversation (core/conversation/checks.py).
    "follow_up_checks": "follow_up_checks",
    "ran_follow_up_checks": "follow_up_checks",
    # MCP servers' background work, by conversation (core/mcp/works.py).
    "background_work": "background_work",
    # Home's sections and their last results (core/home/).
    "home": "home",
    # The health checks' reports and the causes marked as known noise (core/doctor/).
    "doctor": "doctor",
    # The briefing, reviews, open loops and their settings (core/proactive/).
    "proactive": "proactive",
    # Skills pinned to a conversation (core/conversation/pinned.py).
    "pinned_skills": "pinned_skills",
    # Conversations handed to a plugin's agent (core/conversation/handoffs.py).
    "handoffs": "handoffs",
    # Tasks whose end is still to be told (core/agent_tasks/reports.py), for the daemon to follow.
    "agent_task_reports": "agent_task_reports",
    # The coding tasks started from each conversation, shown beside it (core/agent_tasks/beside_records.py).
    "tasks_beside": "tasks_beside",
    "devices": "devices",
    # Passkeys show with the devices they belong to (core/passkeys.py).
    "passkeys": "devices",
    "mcp_servers": "mcp",
    # Failures of MCP servers and skills (core/health.py), shown with them.
    "mcp_health": "mcp",
    "skill_health": "skills",
    # What the extras offer, kept between downloads (core/repositories/cache.py).
    "repository_listings": "plugins",
    # Removed plugins' kept keys (core/mcp/keys.py), which Settings lists.
    "plugin_keys": "plugins",
}


class NotifyingStore(AsyncSqliteStore):
    """The Store, publishing a bus event after every write, so clients learn about changes made
    in the background (archiving, scheduled jobs, pairing) without polling."""

    bus: EventBus

    @asynccontextmanager
    async def _cursor(self, *, transaction: bool = True) -> AsyncIterator[aiosqlite.Cursor]:
        """The library's, with two changes. Its transaction is a plain BEGIN that reads, then writes: in WAL
        mode, another connection committing in between fails the write at once with "database is locked",
        whatever the busy timeout. BEGIN IMMEDIATE takes the write lock first, waiting the busy timeout for it.
        And a batch that fails is rolled back instead of committed halfway."""
        if not self.is_setup:
            await self.setup()
        async with self.lock, self.conn.cursor() as cur:
            if not transaction:
                yield cur
                return
            await self.conn.execute("BEGIN IMMEDIATE")
            try:
                yield cur
            except BaseException:
                await self.conn.execute("ROLLBACK")
                raise
            await self.conn.execute("COMMIT")

    async def abatch(self, ops) -> list[Result]:
        ops = list(ops)
        results = await super().abatch(ops)
        for kind in sorted({k for op in ops if (k := _change_event(op))}):
            self.bus.publish(kind)
        return results


def _change_event(op: Op) -> str | None:
    if not isinstance(op, PutOp):
        return None
    return _CHANGE_EVENTS.get(op.namespace[0])


@dataclass
class Storage:
    checkpointer: AsyncSqliteSaver
    store: AsyncSqliteStore
    usage: UsageLog
    search: MessageIndex
    vectors: MemoryVectors
    # Every approval asked of the owner and its answer (core/approval_log/).
    approvals: ApprovalLog


@asynccontextmanager
async def open_storage(path: str, bus: EventBus) -> AsyncIterator[Storage]:
    db = Path(path).expanduser()
    private_home.make_database(db)
    async with AsyncExitStack() as stack:
        checkpointer = AsyncSqliteSaver(await stack.enter_async_context(_connect(db)))
        store = NotifyingStore(await stack.enter_async_context(_connect(db)))
        store.bus = bus
        usage = UsageLog(await stack.enter_async_context(_connect(db)))
        search = MessageIndex(await stack.enter_async_context(_connect(db)))
        vectors = MemoryVectors(await stack.enter_async_context(_connect(db)))
        approvals = ApprovalLog(await stack.enter_async_context(_connect(db)), store, bus)
        await checkpointer.setup()
        await store.setup()
        await usage.setup()
        await search.setup()
        await vectors.setup()
        await approvals.setup()
        try:
            yield Storage(checkpointer, store, usage, search, vectors, approvals)
        finally:
            await approvals.until_written()


@asynccontextmanager
async def _connect(db: Path) -> AsyncIterator[aiosqlite.Connection]:
    async with aiosqlite.connect(db, isolation_level=None) as conn:
        await conn.execute("PRAGMA journal_mode=WAL")
        await conn.execute("PRAGMA busy_timeout=5000")
        yield conn
