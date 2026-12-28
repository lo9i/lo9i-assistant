"""The disk lo9i takes, by category, and cleaning what can go without losing anything (core/disk/)."""

import asyncio
import time
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path

from lo9i.core import disk, housekeeping
from lo9i.core.agent.base import ServiceBase
from lo9i.core.agent_tasks import pruning
from lo9i.core.disk import CATEGORIES, ON_REQUEST, CleanFailure, CleanItem, CleanPlan, DiskCategory, DiskReport
from lo9i.core.disk.places import DATABASE
from lo9i.core.i18n import said
from lo9i.core.mcp import downloads

__all__ = [
    "CleanFailure",
    "CleanItem",
    "CleanPlan",
    "CleanReport",
    "DiskCategory",
    "DiskMixin",
    "DiskReport",
    "UnknownCategoryError",
]


class UnknownCategoryError(Exception):
    """A category to clean that isn't one."""


@dataclass(frozen=True)
class CleanReport:
    freed: int
    removed: list[CleanItem]
    failed: list[CleanFailure]
    # The disk use after it.
    usage: DiskReport


class DiskMixin(ServiceBase):
    async def disk_usage(self) -> DiskReport:
        folders = await downloads.every(self._storage.store, self.secrets)
        now = time.time()
        old_outputs = await self._storage.search.old_tool_outputs(housekeeping.outputs_before(now))
        return await asyncio.to_thread(_report, folders, self.agent_tasks.task_roots(), now, old_outputs)

    async def plan_disk_clean(self, categories: Collection[str] = ()) -> CleanPlan:
        """What `clean_disk` would remove now, removing nothing. The database is compacted only while no run is in
        progress, whose writes would wait for it. Raises UnknownCategoryError."""
        chosen = _chosen(categories)
        busy = _RUNS_IN_PROGRESS if self._open_runs else ""
        return disk.plan_clean((await self.disk_usage()).items, chosen, busy)

    async def clean_disk(self, categories: Collection[str] = (), paths: Collection[str] | None = None) -> CleanReport:
        """Cleans `categories`, or every one but those cleaned only on request when it's empty: what plan_disk_clean
        lists, and of that only `paths` when given (what the user was shown). Raises UnknownCategoryError."""
        plan = await self.plan_disk_clean(categories)
        if paths is not None:
            plan = plan.only(set(paths))
        if any(i.category == DATABASE for i in plan.items):
            # Before compacting, which gives back what they took.
            await self._storage.search.forget_tool_outputs(housekeeping.outputs_before(time.time()))
        cleaned = await asyncio.to_thread(disk.clean, disk.from_settings(), plan.items)
        return CleanReport(cleaned.freed, cleaned.removed, [*cleaned.failed, *plan.waiting], await self.disk_usage())


_RUNS_IN_PROGRESS = said("Replies are running, so the database wasn't compacted: clean it again once they end.")


def _chosen(categories: Collection[str]) -> set[str]:
    if unknown := set(categories) - set(CATEGORIES):
        raise UnknownCategoryError(said("There's no category {names} to clean.", names=", ".join(sorted(unknown))))
    return set(categories) or {c for c in CATEGORIES if c not in ON_REQUEST}


def _report(
    folders: list[downloads.DownloadsFolder], task_roots: list[Path], now: float, old_outputs: int
) -> DiskReport:
    files = [path for folder in folders for path in folder.finished()]
    old_tasks = pruning.old_ended(task_roots, now)
    return disk.build(disk.from_settings(), files, [f.folder for f in folders], now, old_tasks, old_outputs)
