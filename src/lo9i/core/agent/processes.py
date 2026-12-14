"""lo9i's processes, for Settings → System's Processes (core/processes/): the tree with what each is, and ending one."""

import asyncio

from lo9i.core.agent.base import ServiceBase
from lo9i.core.background import short
from lo9i.core.processes import (
    DaemonProcessError,
    Ended,
    Labels,
    NotOursError,
    ProcessRow,
    ProcessTree,
    Worker,
    end,
    pids,
)

__all__ = ["DaemonProcessError", "Ended", "NotOursError", "ProcessRow", "ProcessTree", "ProcessesMixin"]

# How much of what a coding agent's task was asked its worker's row shows.
_ASKED = 80


class ProcessesMixin(ServiceBase):
    async def processes(self) -> ProcessTree:
        labels = await self._process_labels()
        return await asyncio.to_thread(self._process_sampler.tree, labels)

    async def end_process(self, pid: int, started_at: float) -> Ended:
        """Raises DaemonProcessError for the daemon, NotOursError for a process that isn't lo9i's now (`started_at`
        tells a pid reused since apart)."""
        labels = await self._process_labels()
        daemon = self._process_sampler.daemon
        ours = await asyncio.to_thread(pids, daemon, labels)
        return await asyncio.to_thread(end, pid, started_at, ours, daemon)

    async def _process_labels(self) -> Labels:
        running = await self.agent_tasks.workers()
        workers = [
            Worker(
                w.pid,
                w.found.agent.name,
                w.found.state.task.id,
                short(w.found.state.task.prompt, _ASKED),
                str(w.folder),
            )
            for w in running
        ]
        return Labels(workers)
