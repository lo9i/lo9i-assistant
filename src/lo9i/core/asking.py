"""Telling the apps that something waits for the user's answer, wherever it was asked: a run of a conversation
(daemon/runs.py), a scheduled job's run, which asks on the chat channels (daemon/scheduler.py), or a background
subagent (core/background_subagents/runner.py). An `asking` event, which the web app shows as the browser's
notification while its page is behind, opening `thread_id`."""

from typing import Any

from lo9i.core.bus import EventBus

KIND = "asking"


def publish(bus: EventBus | None, thread_id: str, interrupt_id: str, request: dict[str, Any]) -> None:
    if bus is not None:
        bus.publish(KIND, thread_id=thread_id, interrupt_id=interrupt_id, request=request)
