"""Telling the apps that something waits for the user's answer, wherever it was asked: a run of a conversation
(daemon/runs.py), a scheduled job's run, which asks on the chat channels (daemon/scheduler.py), a background
subagent (core/background_subagents/runner.py), or a paired device's request to run code here, which the owner
approves on a chat channel (core/mcp/owner_approval.py). An `asking` event, which the web app shows as the browser's
notification while its page is behind, opening `thread_id` ("" when no conversation asks); `job` or `device` names
who asks where no conversation does, and `chat_only` says it's answered only on a chat channel."""

from typing import Any

from lo9i.core.bus import EventBus

KIND = "asking"


def publish(
    bus: EventBus | None,
    thread_id: str,
    interrupt_id: str,
    request: dict[str, Any],
    *,
    job: str = "",
    device: str = "",
    chat_only: bool = False,
) -> None:
    if bus is not None:
        bus.publish(
            KIND,
            thread_id=thread_id,
            interrupt_id=interrupt_id,
            request=request,
            job=job,
            device=device,
            chat_only=chat_only,
        )
