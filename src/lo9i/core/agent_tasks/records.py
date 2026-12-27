"""A task's records, one folder per task under the plugin's data folder:

- task.json: what was asked. The daemon writes it once, when the task starts.
- pid: the worker's process id. The worker writes it when it starts.
- progress.log: what the agent is doing, one JSON step per line (docs/agent-plugins.md), with the words
  of its text and thinking as they're written. The worker appends to it.
- result.json: how it ended. The worker writes it last.
- context.json: how full the agent's context is, when the worker can say. The worker writes it whole as it
  works, and again just before result.json.
- usage.json: the tokens the agent's model calls took and how many it made, the whole task's, when the worker can
  say. Written as context.json is.
- stopped: the user stopped it. The daemon writes it.
- conversation: the conversation handed to the agent that the task answers in (AgentTasks.converse). The
  daemon writes it before the worker starts.
- inbox/: what the user sends the task while it works. The worker makes the folder once it takes them;
  the daemon writes each message in it as a file of its own, then wakes the worker (workers.wake).
- withdraws: the worker takes back a message the user withdraws before the agent gets to it. The worker
  writes it with inbox/.
- sent_on: the messages it ended without taking went to the agent next (AgentTasks.take_waiting). The daemon
  writes it.
- worker.log: the worker's output, for finding out why one failed.

Every file has one writer, so the daemon and the worker never race on one. A task's state comes from
which of them exist and whether its worker is still alive. These run blocking file calls: async code
calls them in a thread.
"""

import contextlib
import json
import logging
import os
import shutil
import subprocess
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from lo9i.core.agent_tasks.steps import TAKEN, WITHDRAWN, parse, streamed, waiting
from lo9i.core.i18n import said

logger = logging.getLogger(__name__)

Status = Literal["running", "done", "failed", "stopped"]

_TASK = "task.json"
_PID = "pid"
_PROGRESS = "progress.log"
_RESULT = "result.json"
_CONTEXT = "context.json"
_USAGE = "usage.json"
_STOPPED = "stopped"
_CONVERSATION = "conversation"
_INBOX = "inbox"
_WITHDRAWS = "withdraws"
_SENT_ON = "sent_on"
# How long a task may go without its worker's pid before it counts as a worker that never started.
_START_SECONDS = 60


class TaskNotFoundError(Exception):
    pass


@dataclass(frozen=True)
class Task:
    id: str
    repository: str
    prompt: str
    # The agent's session: a follow-up continues its earlier task's session.
    session: str
    # The task this one follows up on; "" for a new session.
    follow_up_of: str
    started_at: str


@dataclass(frozen=True)
class Outcome:
    ok: bool
    # The agent's final answer, or what went wrong.
    text: str
    finished_at: str = ""
    cost_usd: float | None = None


@dataclass(frozen=True)
class Context:
    """How full the agent's context is: `tokens` in it, of the model's `window`; the `model`, "" when the worker
    doesn't say."""

    tokens: int
    window: int
    model: str = ""


@dataclass(frozen=True)
class Usage:
    """The tokens a task's model calls took and how many it made, counted as a conversation's are (core/usage/):
    `input_tokens` with the cache's reads and writes, `cache_read_tokens` the part read from it."""

    input_tokens: int = 0
    cache_read_tokens: int = 0
    output_tokens: int = 0
    model_calls: int = 0


@dataclass(frozen=True)
class TaskState:
    task: Task
    status: Status
    # Set once it's done or failed.
    outcome: Outcome | None
    # The last steps in progress.log, as written, without the words streamed before their whole block.
    progress: list[str]
    # When it ended (ISO 8601): as its worker said, else when it was stopped or its result written; "" while it runs
    # and for one whose worker ended without a trace.
    ended_at: str = ""


@dataclass(frozen=True)
class Untaken:
    """A message sent to a task that its agent didn't take, as the daemon wrote it in the inbox."""

    message: dict[str, Any]
    # Its id in the inbox.
    id: str
    # Its worker passed it on, so a `user` step shows it; the agent hadn't got to it.
    passed_on: bool


class TaskStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def create(self, repository: str, prompt: str, session: str = "", follow_up_of: str = "") -> Task:
        task = Task(
            id=uuid.uuid4().hex[:8],
            repository=repository,
            prompt=prompt,
            session=session or str(uuid.uuid4()),
            follow_up_of=follow_up_of,
            started_at=_now(),
        )
        folder = self.folder(task.id)
        folder.mkdir(parents=True)
        _write_json(folder / _TASK, asdict(task))
        return task

    def folder(self, task_id: str) -> Path:
        return self.root / task_id

    def has(self, task_id: str) -> bool:
        return task_id.isalnum() and (self.folder(task_id) / _TASK).is_file()

    def get(self, task_id: str) -> Task:
        if not self.has(task_id):
            raise TaskNotFoundError(said("No task {task_id}.", task_id=task_id))
        return Task(**json.loads((self.folder(task_id) / _TASK).read_text()))

    def recent(self, limit: int = 20) -> list[Task]:
        """Newest first, by when their record was written: `started_at` is only to the second."""
        records = sorted(self.root.glob(f"*/{_TASK}"), key=lambda p: p.stat().st_mtime_ns, reverse=True)
        return [self.get(record.parent.name) for record in records[:limit]]

    def state(self, task_id: str, progress_lines: int = 30) -> TaskState:
        task = self.get(task_id)
        folder = self.folder(task_id)
        outcome, alive = self._ended(task)
        progress: list[str] = []
        if progress_lines:
            steps = [line for line in _tail(folder / _PROGRESS, None) if not streamed(line)]
            progress = steps[-progress_lines:]
        status = self._status(task, outcome, alive)
        ended_at = "" if status == "running" else self._ended_at(task_id, outcome)
        return TaskState(task, status, outcome, progress, ended_at)

    def context(self, task_id: str) -> Context | None:
        """How full the agent's context is as the task last said, while it runs too; before it says, as the
        task it follows up on last did. None when the worker didn't say."""
        task = self.get(task_id)
        for answered in (task.id, task.follow_up_of):
            if answered and (context := _read_context(self.folder(answered) / _CONTEXT)) is not None:
                return context
        return None

    def usage(self, task_id: str) -> Usage:
        """What the task's model calls took so far, while it runs too; nothing when the worker doesn't say."""
        return _read_usage(self.folder(task_id) / _USAGE) or Usage()

    def figures_written(self, task_id: str) -> int:
        """When the task last said how full the agent's context is or what its calls took (the later of their files'
        mtimes in ns); 0 before it did."""
        return max(_written(self.folder(task_id) / name) for name in (_CONTEXT, _USAGE))

    def pid(self, task_id: str) -> int | None:
        """None until the worker wrote it: the file may be there and still empty, as it's being written."""
        path = self.folder(task_id) / _PID
        with contextlib.suppress(FileNotFoundError):
            if (written := path.read_text().strip()).isdigit():
                return int(written)
        return None

    def mark_stopped(self, task_id: str) -> None:
        (self.folder(task_id) / _STOPPED).write_text(_now())

    def mark_conversation(self, task_id: str, thread_id: str) -> None:
        (self.folder(task_id) / _CONVERSATION).write_text(thread_id)

    def conversation(self, task_id: str) -> str:
        """The conversation the task answers in; "" for one it doesn't (start_task)."""
        path = self.folder(task_id) / _CONVERSATION
        return path.read_text() if path.is_file() else ""

    def of_conversation(self, thread_id: str) -> list[str]:
        """The tasks that answer in the conversation."""
        found = [path.parent.name for path in self.root.glob(f"*/{_CONVERSATION}")]
        return [task_id for task_id in found if self.conversation(task_id) == thread_id]

    def delete(self, task_id: str) -> None:
        """All the task kept. Its worker has ended."""
        shutil.rmtree(self.folder(task_id))

    def takes_messages(self, task_id: str) -> bool:
        """Its worker takes messages while it works: it made the inbox."""
        return (self.folder(task_id) / _INBOX).is_dir()

    def withdraws(self, task_id: str) -> bool:
        """Its worker takes back a message the user withdraws before the agent gets to it."""
        return (self.folder(task_id) / _WITHDRAWS).is_file()

    def withdrawal(self, task_id: str, message_id: str) -> bool | None:
        """What became of the message sent under `message_id`, as the worker's steps say: True once it took it back
        (a `withdrawn` step), False once the agent took it (a `taken` step, or a `user` step not marked `waiting`),
        None while neither has been written."""
        for step in (parse(line) for line in _tail(self.folder(task_id) / _PROGRESS, None)):
            if step.get("id") != message_id:
                continue
            if step.get("kind") == WITHDRAWN:
                return True
            if step.get("kind") == TAKEN or (step.get("kind") == "user" and not waiting(step)):
                return False
        return None

    def add_message(self, task_id: str, message: dict[str, Any]) -> str:
        """A message for the worker (docs/agent-plugins.md), named so it sorts after the ones before. Returns its
        id, which the worker's `user` step for it carries."""
        message_id = f"{time.time_ns()}-{uuid.uuid4().hex[:6]}"
        _write_json(self.folder(task_id) / _INBOX / f"{message_id}.json", message)
        return message_id

    def message(self, task_id: str, message_id: str) -> dict[str, Any] | None:
        """The message sent to it under that id (a `user` step's), or None when there's none."""
        path = self.folder(task_id) / _INBOX / f"{message_id}.json"
        if Path(message_id).name != message_id or not path.is_file():
            return None
        return json.loads(path.read_text())

    def untaken(self, task_id: str) -> list[Untaken]:
        """The messages sent to it that its agent didn't take, oldest first: those its worker never passed on, and
        those it passed on while the agent was working that it hadn't got to (a `user` step marked `waiting` with
        no `taken` step after). Not those the user withdrew."""
        folder = self.folder(task_id)
        steps = [parse(line) for line in _tail(folder / _PROGRESS, None)]
        passed = {step.get("id"): waiting(step) for step in steps if step.get("kind") == "user"}
        settled = {step.get("id") for step in steps if step.get("kind") in (TAKEN, WITHDRAWN)}
        left = [
            Untaken(json.loads(path.read_text()), path.stem, path.stem in passed)
            for path in sorted((folder / _INBOX).glob("*.json"))
            if passed.get(path.stem, True) and path.stem not in settled
        ]
        return [untaken for untaken in left if untaken.message.get("kind") == "message"]

    def mark_sent_on(self, task_id: str) -> None:
        (self.folder(task_id) / _SENT_ON).write_text(_now())

    def sent_on(self, task_id: str) -> bool:
        """The messages it didn't take went to the agent next already (`mark_sent_on`)."""
        return (self.folder(task_id) / _SENT_ON).exists()

    def progress_after(self, task_id: str, seen: int) -> list[str]:
        """The task's progress lines after the first `seen`, for following it as it goes."""
        return _tail(self.folder(task_id) / _PROGRESS, None)[seen:]

    def _ended(self, task: Task) -> tuple[Outcome | None, bool]:
        """Its result, and whether its worker still runs. A worker writes its result just before it exits, so
        the result is read again after the worker is found gone: the first read can come just before it was
        written, and a task that ended well would read as lost."""
        path = self.folder(task.id) / _RESULT
        if (outcome := _read_outcome(path)) is not None:
            return outcome, False
        if self._alive(task):
            return None, True
        return _read_outcome(path), False

    def _ended_at(self, task_id: str, outcome: Outcome | None) -> str:
        if outcome is not None and outcome.finished_at:
            return outcome.finished_at
        folder = self.folder(task_id)
        with contextlib.suppress(FileNotFoundError):
            return (folder / _STOPPED).read_text().strip()
        with contextlib.suppress(FileNotFoundError):
            return datetime.fromtimestamp((folder / _RESULT).stat().st_mtime, UTC).isoformat(timespec="seconds")
        return ""

    def _status(self, task: Task, outcome: Outcome | None, alive: bool) -> Status:
        if (self.folder(task.id) / _STOPPED).exists():
            return "stopped"
        if outcome is not None:
            return "done" if outcome.ok else "failed"
        return "running" if alive else "failed"

    def _alive(self, task: Task) -> bool:
        """Its worker is running: the process with its pid is the one started for this task's folder,
        not another that got the same pid after a restart. Without a pid yet, it's starting, for a while."""
        pid = self.pid(task.id)
        if pid is None:
            age = datetime.now(UTC) - datetime.fromisoformat(task.started_at)
            return age.total_seconds() < _START_SECONDS
        return str(self.folder(task.id)) in _command_of(pid)


def lost(state: TaskState) -> bool:
    """It failed without a result: its worker was killed (a restart, out of memory) before it finished."""
    return state.status == "failed" and state.outcome is None


def _command_of(pid: int) -> str:
    found = subprocess.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True, text=True, check=False)
    return found.stdout


def _read_context(path: Path) -> Context | None:
    """None when the worker wrote none. It's optional (docs/agent-plugins.md), so one that can't be read counts
    as none: logged, it never breaks what asks how full the context is."""
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return Context(int(data["tokens"]), int(data["window"]), str(data.get("model") or ""))
    except (OSError, ValueError, KeyError, TypeError) as e:
        logger.warning("Can't read %s, left out: %s", path, e)
        return None


def _read_usage(path: Path) -> Usage | None:
    """None when the worker wrote none; one that can't be read counts as none, as a context does."""
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return Usage(*(int(data.get(name) or 0) for name in Usage.__dataclass_fields__))
    except (OSError, ValueError, TypeError, AttributeError) as e:
        logger.warning("Can't read %s, left out: %s", path, e)
        return None


def _written(path: Path) -> int:
    with contextlib.suppress(FileNotFoundError):
        return path.stat().st_mtime_ns
    return 0


def _read_outcome(path: Path) -> Outcome | None:
    return Outcome(**json.loads(path.read_text())) if path.is_file() else None


def _tail(path: Path, lines: int | None) -> list[str]:
    """The last `lines` lines, or all of them for None."""
    if not path.is_file():
        return []
    every = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return every if lines is None else every[-lines:]


def _write_json(path: Path, data: dict) -> None:
    """Written whole and then renamed, so a reader never sees half of it."""
    partial = path.with_suffix(".partial")
    partial.write_text(json.dumps(data, indent=2))
    os.replace(partial, path)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
