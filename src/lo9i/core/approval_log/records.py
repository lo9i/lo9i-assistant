"""What an approval's record holds, and the words its source and status are kept as."""

from dataclasses import dataclass, field
from typing import Any, Literal

# In a request: the user can't approve its tool for the session (a tainted run's), so the apps don't offer it.
TAINTED = "tainted"

Status = Literal["pending", "approved", "approved_for_session", "denied", "expired", "auto_approved"]
PENDING: Status = "pending"
APPROVED: Status = "approved"
FOR_SESSION: Status = "approved_for_session"
DENIED: Status = "denied"
# Nobody answered in time (a scheduled job's, a device's).
EXPIRED: Status = "expired"
# Not asked: the user had approved its tool for the rest of the conversation.
BY_SESSION: Status = "auto_approved"
STATUSES: tuple[Status, ...] = (PENDING, APPROVED, FOR_SESSION, DENIED, EXPIRED, BY_SESSION)

SourceKind = Literal["conversation", "job", "coding_task", "plugin_install", "other"]
CONVERSATION: SourceKind = "conversation"
JOB: SourceKind = "job"
CODING_TASK: SourceKind = "coding_task"
PLUGIN_INSTALL: SourceKind = "plugin_install"
OTHER: SourceKind = "other"


@dataclass(frozen=True)
class Source:
    """Where a request came from: `id` is the conversation's, the job's name, the task's or the device's;
    `thread_id` the conversation to open for it, "" when there's none."""

    kind: SourceKind
    id: str = ""
    title: str = ""
    thread_id: str = ""


@dataclass
class Approval:
    id: str
    created_at: str
    source: Source
    # The tool or action asked about (bash, a coding agent, "the local MCP server x").
    tool: str
    # The call in a line: what the apps show above its details.
    summary: str
    # Its details as asked: the command or the call's arguments, cut short.
    command: str
    # Why lo9i asked, in English.
    reason: str
    # Where it was shown: the app or channel the run is on, and the chat channels it was forwarded to.
    sent_to: list[str] = field(default_factory=list)
    tainted: bool = False
    status: Status = PENDING
    responded_at: str = ""
    # The app or chat channel it was answered on.
    responded_on: str = ""
    # The reason given with a rejection.
    note: str = ""


def status_of(decision: dict[str, Any], tainted: bool) -> Status:
    """What an answer makes of the request: approved for the session only where the apps could offer it."""
    if not decision.get("approved"):
        return DENIED
    return FOR_SESSION if decision.get("session") and not tainted else APPROVED


def is_approval(request: dict[str, Any]) -> bool:
    """A request with a `kind` is a question, a plugin's offer or setup, or a server's form: not an approval."""
    return not request.get("kind")
