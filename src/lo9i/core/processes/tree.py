"""lo9i's processes as a tree: the daemon and its descendants, then each coding agent's worker that isn't one of them
(started detached) and its descendants. Reads psutil, so it blocks: async code calls it in a thread."""

import contextlib
import os
import shlex
import time
from collections.abc import Iterator
from dataclasses import dataclass

import psutil

from lo9i.core.processes.labels import Label, Labels, ProcessKind

__all__ = ["ProcessKind", "ProcessRow", "ProcessSampler", "ProcessTree", "pids"]

# CPU use is measured between two readings of a process: a process not read before is read again after this long.
_FIRST_READING_SECONDS = 0.3


@dataclass(frozen=True)
class ProcessRow:
    pid: int
    # Its parent in the tree; None for a root (the daemon, a coding agent's worker).
    parent: int | None
    # How deep it is in the tree, 0 for a root: the rows come in the tree's order, each after its parent.
    depth: int
    kind: ProcessKind
    # What it is: the plugin's or the coding agent's name, else its command's name.
    label: str
    # What else lo9i knows of it; "" when nothing.
    detail: str
    # Its command line, whole.
    command: str
    # Percent of one core since the last reading, as top shows it (over 100 on several cores).
    cpu_percent: float
    # Resident memory, in bytes.
    rss: int
    # When it started, seconds since the epoch: with the pid, which process it is (`end` checks it).
    started_at: float
    running_seconds: int
    # Anything but the daemon may be ended.
    killable: bool


@dataclass(frozen=True)
class ProcessTree:
    processes: list[ProcessRow]
    # Their CPU and memory together.
    cpu_percent: float
    rss: int


class ProcessSampler:
    """Reads lo9i's processes, keeping each one read so the next reading's CPU use is since this one."""

    def __init__(self, daemon: int | None = None) -> None:
        self.daemon = daemon or os.getpid()
        self._read: dict[tuple[int, float], psutil.Process] = {}

    def tree(self, labels: Labels) -> ProcessTree:
        found = list(_walk(self.daemon, labels))
        processes = self._kept([process for process, _, _ in found])
        rows = [
            row
            for (_, parent, depth), process in zip(found, processes, strict=True)
            if (row := self._row(process, parent, depth, labels)) is not None
        ]
        return ProcessTree(rows, sum(r.cpu_percent for r in rows), sum(r.rss for r in rows))

    def _kept(self, found: list[psutil.Process]) -> list[psutil.Process]:
        """The processes as read before where they were, so their CPU use is since then; the others read once now and
        again after a moment."""
        kept = {_key(p): self._read.get(_key(p), p) for p in found}
        new = [p for p in found if _key(p) not in self._read]
        for process in new:
            with contextlib.suppress(psutil.Error):
                process.cpu_percent(None)
        if new:
            time.sleep(_FIRST_READING_SECONDS)
        self._read = kept
        return [kept[_key(p)] for p in found]

    def _row(self, process: psutil.Process, parent: int | None, depth: int, labels: Labels) -> ProcessRow | None:
        try:
            with process.oneshot():
                command = process.cmdline()
                label = self._label(process, command, labels)
                return ProcessRow(
                    pid=process.pid,
                    parent=parent,
                    depth=depth,
                    kind=label.kind,
                    label=label.label,
                    detail=label.detail,
                    command=shlex.join(command) if command else process.name(),
                    cpu_percent=round(process.cpu_percent(None), 1),
                    rss=process.memory_info().rss,
                    started_at=process.create_time(),
                    running_seconds=max(0, int(time.time() - process.create_time())),
                    killable=process.pid != self.daemon,
                )
        except psutil.Error:
            # It ended while being read, or became a zombie: nothing to show or end.
            return None

    def _label(self, process: psutil.Process, command: list[str], labels: Labels) -> Label:
        if process.pid == self.daemon:
            return Label("daemon", "lo9i daemon")
        return labels.of(process.pid, process.name(), command, _cwd(process))


def pids(daemon: int, labels: Labels) -> dict[int, float]:
    """Every process of lo9i's now, by pid, with when it started."""
    found: dict[int, float] = {}
    for process, _, _ in _walk(daemon, labels):
        with contextlib.suppress(psutil.Error):
            found[process.pid] = process.create_time()
    return found


def _walk(daemon: int, labels: Labels) -> Iterator[tuple[psutil.Process, int | None, int]]:
    """Each process with its parent and depth, in the tree's order: the daemon's tree, then each worker's that isn't
    in it."""
    seen: set[int] = set()
    for root in [daemon, *labels.worker_pids]:
        if root in seen or (process := _root(root, daemon, labels)) is None:
            continue
        for found in _descend(process, None, 0):
            seen.add(found[0].pid)
            yield found


def _root(pid: int, daemon: int, labels: Labels) -> psutil.Process | None:
    try:
        process = psutil.Process(pid)
        if pid != daemon and labels.worker(pid, process.cmdline()) is None:
            return None
        return process
    except psutil.Error:
        return None


def _descend(
    process: psutil.Process, parent: int | None, depth: int
) -> Iterator[tuple[psutil.Process, int | None, int]]:
    yield process, parent, depth
    for child in sorted(_children(process), key=_started):
        yield from _descend(child, process.pid, depth + 1)


def _children(process: psutil.Process) -> list[psutil.Process]:
    try:
        return process.children()
    except psutil.Error:
        return []


def _started(process: psutil.Process) -> float:
    try:
        return process.create_time()
    except psutil.Error:
        return 0.0


def _cwd(process: psutil.Process) -> str:
    try:
        return process.cwd()
    except psutil.Error:
        return ""


def _key(process: psutil.Process) -> tuple[int, float]:
    return process.pid, _started(process)
