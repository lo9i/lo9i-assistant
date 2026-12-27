"""Where a request came from, read from the thread its run is on and the request itself, and the call in a line."""

import re
from typing import Any

from langgraph.store.base import BaseStore

from lo9i.core import conversations, inbox
from lo9i.core.approval_log.records import CODING_TASK, CONVERSATION, JOB, OTHER, Source
from lo9i.core.jobs import store as jobs
from lo9i.core.tools.summary import SUMMARY

# A scheduled run's thread (daemon/scheduler.py): job:<name>:<when it started>.
_JOB_THREAD = re.compile(r"^job:(?P<name>.+):\d{4}-\d{2}-\d{2}T[\d:]+$")
# The coding agents' task tools (core/agent_tasks/tools.py), by their summary's action.
_TASK_ACTIONS = frozenset({"start_task", "stop_task"})
_SUMMARY_CHARS = 300
_INBOX = "Inbox"


async def source(store: BaseStore, user_id: str, thread_id: str, request: dict[str, Any]) -> Source:
    if job := _JOB_THREAD.match(thread_id):
        found = await jobs.load(store, user_id, job["name"])
        return Source(JOB, job["name"], found.label if found else job["name"])
    if not thread_id:
        return Source(OTHER)
    title = await _title(store, user_id, thread_id)
    summary = request.get(SUMMARY) or {}
    if summary.get("action") in _TASK_ACTIONS:
        return Source(CODING_TASK, _line(summary, "task"), title, thread_id)
    return Source(CONVERSATION, thread_id, title, thread_id)


async def _title(store: BaseStore, user_id: str, thread_id: str) -> str:
    if thread_id == await inbox.current(store, user_id):
        return _INBOX
    found = await conversations.load(store, user_id, thread_id)
    return found.title if found else ""


def summary_line(request: dict[str, Any]) -> str:
    """The plain-words summary the apps show (core/tools/summary.py) on one line, else the start of its command."""
    summary = request.get(SUMMARY) or {}
    if not summary:
        return _cut(" ".join(str(request.get("command") or "").split()))
    head = " ".join(str(summary.get(k) or "") for k in ("action", "subject")).strip()
    lines = [f"{one.get('label') or one.get('name')}: {one.get('value')}" for one in summary.get("lines", [])]
    return _cut("; ".join([head, *lines]) if lines else head)


def _line(summary: dict[str, Any], label: str) -> str:
    return next((str(one.get("value")) for one in summary.get("lines", []) if one.get("label") == label), "")


def _cut(text: str) -> str:
    return text if len(text) <= _SUMMARY_CHARS else text[: _SUMMARY_CHARS - 1] + "…"
