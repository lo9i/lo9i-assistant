"""Runs the checks the assistant scheduled for itself (core/conversation/checks.py) when they're due: each goes to
its conversation's queue, which the daemon sends once nothing else runs there (daemon/queued.py). Ticks read the wall
clock, so a computer waking from sleep, or a daemon started after a check was due, runs it within a tick."""

import asyncio
import contextlib
from datetime import UTC, datetime

from lo9i.core.agent import AssistantService
from lo9i.core.config import settings

_TICK_SECONDS = 20


class FollowUpChecks:
    name = "follow-up checks"

    def __init__(self, service: AssistantService) -> None:
        self._service = service

    async def run(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            await self._service.queue_due_checks(settings.owner_id, datetime.now(UTC))
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=_TICK_SECONDS)
