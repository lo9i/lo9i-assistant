"""Ending one of lo9i's processes from Settings → System's Processes: SIGTERM, then SIGKILL for it and what it started
when it's still there a few seconds later, so what it started never outlives it outside lo9i's tree. Only one of lo9i's
processes, never the daemon: the request names the process by its pid and when it started, so a pid taken by another
process since the list was shown is refused. Blocks: async code calls it in a thread."""

import contextlib
import time
from dataclasses import dataclass
from typing import Literal

import psutil

from lo9i.core.i18n import said

# How long a process has to end on SIGTERM before it and what it started get SIGKILL.
GRACE_SECONDS = 3.0
# How often it's looked at meanwhile: a process that isn't the daemon's child can't be waited for.
_LOOK_SECONDS = 0.1
# A process's start time read again is the same; the request's went through JSON.
_SAME_START = 0.01


class NotOursError(Exception):
    """Not one of lo9i's processes now: never was, ended, or its pid is another process's now."""


class DaemonProcessError(Exception):
    """The daemon itself: restarting or stopping it is the Assistant card's."""


@dataclass(frozen=True)
class Ended:
    pid: int
    # terminated: it ended on SIGTERM; killed: it needed SIGKILL.
    how: Literal["terminated", "killed"]


def end(pid: int, started_at: float, ours: dict[int, float], daemon: int) -> Ended:
    """Ends `pid`, one of `ours` (lo9i's processes by pid, with when each started). Raises DaemonProcessError for the
    daemon, NotOursError for any other that isn't one of them."""
    if pid == daemon:
        raise DaemonProcessError(said("The daemon isn't ended from here: restart or stop it from the Assistant card."))
    if pid not in ours or abs(ours[pid] - started_at) > _SAME_START:
        raise NotOursError(said("Process {pid} isn't one of lo9i's processes now.", pid=pid))
    try:
        process = psutil.Process(pid)
        started = _descendants(process)
        process.terminate()
    except psutil.NoSuchProcess:
        return Ended(pid, "terminated")
    if _gone(process, GRACE_SECONDS):
        return Ended(pid, "terminated")
    for left in [process, *started]:
        _kill(left)
    return Ended(pid, "killed")


def _descendants(process: psutil.Process) -> list[psutil.Process]:
    try:
        return process.children(recursive=True)
    except psutil.Error:
        return []


def _gone(process: psutil.Process, seconds: float) -> bool:
    """Whether it ended within `seconds`. Not psutil's wait: for the daemon's own child it would reap it, which is
    asyncio's to do."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not _alive(process):
            return True
        time.sleep(_LOOK_SECONDS)
    return not _alive(process)


def _alive(process: psutil.Process) -> bool:
    try:
        return process.is_running() and process.status() != psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return False


def _kill(process: psutil.Process) -> None:
    with contextlib.suppress(psutil.NoSuchProcess):
        process.kill()
