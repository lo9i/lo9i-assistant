"""Reading the record of the approvals lo9i asked the owner for (core/approval_log/): the list_approvals tool, so the
assistant can say where a request came from and how it was answered."""

from langchain_core.tools import tool
from langgraph.prebuilt import ToolRuntime

from lo9i.core.approval_log.records import Approval, Status
from lo9i.core.context import Context
from lo9i.core.tools.registry import register

_MAX = 100


@register("messages", free_when_tainted=True, reads_past=True)
@tool
async def list_approvals(runtime: ToolRuntime[Context], limit: int = 20, status: Status | None = None) -> str:
    """List the approval requests lo9i sent the user, newest first: when, where each came from (a conversation, a
    scheduled job, a coding task, a device installing a plugin), what it asked to do and why, where it was shown,
    and how it was answered. Use it when the user asks about approval requests they got. `status` keeps only
    pending, approved, approved_for_session, denied, expired or auto_approved (approved without asking, its tool
    approved for the session)."""
    log = runtime.context.approval_log
    if log is None:
        return "The record of approvals isn't available in this run."
    found = await log.listed(max(1, min(limit, _MAX)), status or "")
    if not found:
        return "No approval requests recorded" + (f" with status {status}." if status else ".")
    return "\n\n".join(_described(a) for a in found)


def _described(a: Approval) -> str:
    s = a.source
    source = f"{s.kind} {s.title or s.id}".strip()
    if s.thread_id and s.thread_id != s.id:
        source += f" (conversation {s.thread_id})"
    elif s.kind == "conversation":
        source += f" (id {s.id})"
    lines = [
        f"- {a.created_at} {a.status}{' on ' + a.responded_on if a.responded_on else ''}"
        f"{' at ' + a.responded_at if a.responded_at else ''}",
        f"  from: {source}{' (run had read outside content)' if a.tainted else ''}",
        f"  tool: {a.tool}",
        f"  asked: {a.summary or a.command[:200]}",
        f"  reason: {a.reason}",
        f"  shown on: {', '.join(a.sent_to) or 'nowhere'}",
    ]
    if a.note:
        lines.append(f"  note: {a.note}")
    return "\n".join(lines)
