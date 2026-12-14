"""What each of lo9i's processes is, as far as lo9i knows: a coding agent's worker by its task, a plugin's process by
the folder its command or working folder is in (its code under `mcp_dir`, its data under `mcp_data_dir`), the pages'
browser by `browsers_dir`; anything else by its command's name."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from lo9i.core.config import settings

ProcessKind = Literal["daemon", "agent", "plugin", "browser", "command"]


@dataclass(frozen=True)
class Worker:
    """A coding agent's task worker that lo9i started (core/agent_tasks/)."""

    pid: int
    # The coding agent's name (Claude Code).
    agent: str
    task_id: str
    # The start of what the task was asked.
    asked: str
    # The task's folder, the last argument of the worker's command: a process with the pid but without it is another
    # that got the same pid after the worker ended.
    folder: str


@dataclass(frozen=True)
class Label:
    kind: ProcessKind
    label: str
    # What else lo9i knows of it (a task's id and what it was asked); "" when nothing.
    detail: str = ""


class Labels:
    def __init__(self, workers: list[Worker], plugins: Path | None = None, data: Path | None = None) -> None:
        self._workers = {w.pid: w for w in workers}
        self._plugins = plugins or Path(settings.mcp_dir).expanduser()
        self._data = data or Path(settings.mcp_data_dir).expanduser()
        self._browsers = Path(settings.browsers_dir).expanduser()

    def worker(self, pid: int, command: list[str]) -> Worker | None:
        """The worker with `pid`, when its command still names its task's folder."""
        found = self._workers.get(pid)
        return found if found is not None and found.folder in command else None

    @property
    def worker_pids(self) -> list[int]:
        return list(self._workers)

    def of(self, pid: int, name: str, command: list[str], cwd: str) -> Label:
        if (worker := self.worker(pid, command)) is not None:
            return Label("agent", worker.agent, f"{worker.task_id} · {worker.asked}")
        places = [*command, cwd]
        if plugin := _plugin_in(self._plugins, places) or _plugin_in(self._data, places):
            return Label("plugin", plugin)
        if any(_under(self._browsers, place) for place in places):
            return Label("browser", name)
        return Label("command", name)


def _plugin_in(root: Path, places: list[str]) -> str:
    """The plugin whose folder under `root` one of `places` names, also inside an argument (`--directory=...`); ""
    for none."""
    prefix = f"{root}/"
    for place in places:
        if (start := place.find(prefix)) >= 0 and (name := place[start + len(prefix) :].split("/")[0]):
            return name
    return ""


def _under(root: Path, place: str) -> bool:
    return f"{root}/" in place
