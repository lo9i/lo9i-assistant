"""The background work MCP servers do for each conversation (background.py), kept in the Store so the apps list it with
the conversation's other background work (core/agent/background_work.py): what runs now and how the latest ended. Only
work whose `work_started` says the conversation it's for (`origin`) is listed; one without it only holds its server. A
local server's work ends with its process, so what it leaves running is marked stopped."""

import asyncio
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from langgraph.store.base import BaseStore

from lo9i.core.background import short
from lo9i.core.context import UNATTENDED_CHANNEL
from lo9i.core.hidden_text import strip_hidden
from lo9i.core.mcp.background import WorkFinished, WorkStarted

_NAMESPACE = ("background_work",)
_LISTED = 10_000
# The ended ones a conversation keeps, the newest.
KEPT_ENDED = 20
_TITLE, _TEXT = 200, 1_000

WorkStatus = Literal["running", "done", "failed", "stopped"]


@dataclass
class Work:
    id: str
    # The plugin doing it, and its own name for it, unique only among its work in progress.
    server: str
    name: str
    user_id: str
    thread_id: str
    # What it is, for the user; the server's name for it when it gives none.
    title: str
    started_at: str
    status: WorkStatus = "running"
    ended_at: str = ""
    # What came of it, or what went wrong, as the server says.
    text: str = ""


class Works:
    def __init__(self, store: BaseStore) -> None:
        self._store = store
        # A server's notifications come one after another, each a read and a write.
        self._lock = asyncio.Lock()

    async def started(self, server: str, started: WorkStarted) -> None:
        """Said again for work in progress, it only gives its title."""
        origin = started.origin
        if origin is None or origin.channel == UNATTENDED_CHANNEL:
            return
        title = short(strip_hidden(started.title or started.work), _TITLE)
        async with self._lock:
            work = await self._running(server, started.work)
            if work is None:
                work = Work(uuid4().hex[:12], server, started.work, origin.user_id, origin.thread_id, title, _now())
            elif started.title:
                work.title = title
            await self._save(work)

    async def finished(self, server: str, finished: WorkFinished) -> None:
        async with self._lock:
            work = await self._running(server, finished.work)
            if work is not None:
                text = short(strip_hidden(finished.text), _TEXT)
                await self._end(work, "done" if finished.ok else "failed", text)

    async def interrupted(self, server: str = "") -> None:
        """The server's process ended, or, without `server`, the daemon just started: nothing of it runs any more."""
        async with self._lock:
            for work in await self._all():
                if work.status == "running" and server in ("", work.server):
                    await self._end(work, "stopped", "")

    async def of_thread(self, user_id: str, thread_id: str) -> list[Work]:
        """The conversation's, the newest first."""
        found = [w for w in await self._all() if (w.user_id, w.thread_id) == (user_id, thread_id)]
        return sorted(found, key=lambda w: w.started_at, reverse=True)

    async def forget(self, user_id: str, thread_id: str) -> None:
        """For a deleted conversation."""
        async with self._lock:
            for work in await self.of_thread(user_id, thread_id):
                await self._store.adelete(_NAMESPACE, work.id)

    async def _end(self, work: Work, status: WorkStatus, text: str) -> None:
        work.status, work.text, work.ended_at = status, text, _now()
        await self._save(work)
        ended = [w for w in await self.of_thread(work.user_id, work.thread_id) if w.status != "running"]
        for old in ended[KEPT_ENDED:]:
            await self._store.adelete(_NAMESPACE, old.id)

    async def _running(self, server: str, name: str) -> Work | None:
        running = [w for w in await self._all() if w.status == "running"]
        return next((w for w in running if (w.server, w.name) == (server, name)), None)

    async def _all(self) -> list[Work]:
        return [Work(**item.value) for item in await self._store.asearch(_NAMESPACE, limit=_LISTED)]

    async def _save(self, work: Work) -> None:
        await self._store.aput(_NAMESPACE, work.id, asdict(work))


def _now() -> str:
    return datetime.now(UTC).isoformat()
