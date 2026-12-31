"""Approval messages with Approve / Reject buttons. Button data is `a:<interrupt id>`, `as:<interrupt id>`
(approved for the rest of the conversation, core/session_approvals.py) or `r:<interrupt id>` for the chat's own
conversation, `ja:` or `jr:` for a scheduled job's run (core/approvals.py)."""

from typing import Any, cast

from lo9i.core.channels.chat.port import Buttons
from lo9i.core.i18n import Texts, translatable
from lo9i.core.mcp.described import ASKS_FIRST
from lo9i.core.tools.approval import TAINTED
from lo9i.core.tools.summary import PURPOSE, SUMMARY, TOOL

_APPROVE, _APPROVE_SESSION, _REJECT = "a", "as", "r"
_JOB_APPROVE, _JOB_REJECT = "ja", "jr"


def approval_text(t: Texts, request: dict[str, Any]) -> str:
    """The call in plain words: an MCP tool's (core/mcp/described.py), else its summary (core/tools/summary.py); a
    request with neither shows its command."""
    call, summary = request.get("call"), request.get(SUMMARY)
    if isinstance(call, dict):
        return _call_text(t, cast(dict[str, Any], call))
    if isinstance(summary, dict):
        return _summary_text(t, cast(dict[str, Any], summary))
    asked = t("Approve {tool}? ({reason})", tool=request.get("tool"), reason=request.get("reason"))
    return f"{asked}\n\n{request.get('command', request)}"


def _summary_text(t: Texts, summary: dict[str, Any]) -> str:
    action = _ACTIONS.get(str(summary.get("action")), _ACTIONS[TOOL])
    lines = [_line(t, one) for one in summary.get("lines") or []]
    about = [t(_ABOUT[name])] if (name := str(summary.get("action"))) in _ABOUT else []
    return "\n".join([t(action, subject=summary.get("subject") or ""), *about, *_why(t, summary), *lines])


def _why(t: Texts, summary: dict[str, Any]) -> list[str]:
    """What the call is for, in the model's words, and why lo9i asks, each when the summary says."""
    purpose = [t(_PURPOSE, purpose=summary[PURPOSE])] if summary.get(PURPOSE) else []
    return purpose + ([_flagged(t, summary)] if summary.get("flagged") else [])


def _flagged(t: Texts, summary: dict[str, Any]) -> str:
    """Why lo9i asks, with the part of the command it's for when the summary says."""
    if matched := summary.get("matched"):
        return t(_FLAGGED_PART, reason=summary["flagged"], part=matched["text"])
    return t(_FLAGGED, reason=summary["flagged"])


def _line(t: Texts, line: dict[str, str]) -> str:
    label = _LABELS.get(line.get("label", ""))
    name = t(label) if label else str(line.get("name", "")).replace("_", " ").capitalize()
    return f"• {name}: {line.get('value', '')}"


# Titles and labels of the summaries (core/tools/summary.py), in English; the web and terminal apps have their own.
_ACTIONS = {
    "start_task": translatable("Start a {subject} task?"),
    "stop_task": translatable("Stop a coding task?"),
    "restart_daemon": translatable("Restart lo9i to load the changes?"),
    "bash": translatable("Run a command on this computer?"),
    "send_email": translatable("Send an email?"),
    "send_message": translatable("Send a message?"),
    "save_skill": translatable("Save the skill {subject}?"),
    "delete_skill": translatable("Delete the skill {subject}?"),
    "import_skills": translatable("Import skills?"),
    "sampling": translatable("Let {subject} write text with the model?"),
    "remember": translatable("Save to memory?"),
    "forget": translatable("Forget a saved fact?"),
    "update_profile": translatable("Update your profile ({subject})?"),
    TOOL: translatable("Use {subject}?"),
}
# What an action does, for one whose title doesn't say it all.
_ABOUT = {"restart_daemon": translatable("It waits for the runs in progress to end, this reply included.")}
_LABELS = {
    "where": translatable("Where"),
    "title": translatable("Title"),
    "what": translatable("What it'll do"),
    "continues": translatable("Continues task"),
    "task": translatable("Task"),
    "command": translatable("Command"),
    "from": translatable("From"),
    "to": translatable("To"),
    "subject": translatable("Subject"),
    "message": translatable("Message"),
    "attachments": translatable("Attachments"),
    "description": translatable("Description"),
    "skills": translatable("Skills to import"),
    "text": translatable("Text"),
    "fact": translatable("Fact"),
    "items": translatable("Items"),
}
_PURPOSE = translatable("What for: {purpose}")
_FLAGGED = translatable("Why it asks: {reason}")
_FLAGGED_PART = translatable("Why it asks: {reason}: `{part}`")


def _call_text(t: Texts, call: dict[str, Any]) -> str:
    """An MCP tool's call in words (core/mcp/described.py): what it does and what it's given."""
    server = call.get("server")
    why = t(_ASKS_FIRST if call.get("why") == ASKS_FIRST else _UNTRUSTED, server=server)
    lines = [t("Approve {tool} from {server}?", tool=call.get("tool"), server=server), why]
    if call.get("does"):
        lines.append(f"\n{call['does']}")
    arguments = call.get("arguments") or []
    lines.append("")
    lines.extend([_argument(a) for a in arguments] or [t("No arguments: it runs with its defaults.")])
    return "\n".join(lines)


def _argument(argument: dict[str, str]) -> str:
    about = f" ({argument['about']})" if argument.get("about") else ""
    return f"• {argument.get('name')}: {argument.get('value')}{about}"


_UNTRUSTED = translatable("{server} isn't trusted, and this tool can change things.")
_ASKS_FIRST = translatable("{server} asks before each use of this tool.")


def approval_buttons(t: Texts, interrupt_id: str) -> Buttons:
    return [(t("✅ Approve"), f"{_APPROVE}:{interrupt_id}"), (t("❌ Reject"), f"{_REJECT}:{interrupt_id}")]


def tool_approval_buttons(t: Texts, interrupt_id: str, request: dict[str, Any]) -> Buttons:
    """A tool's approval: also approving that tool for the rest of the conversation, unless a tainted run asks it
    (core/tainted.py), which asks each time."""
    approve, reject = approval_buttons(t, interrupt_id)
    if request.get(TAINTED):
        return [approve, reject]
    return [approve, (t("✅ For this session"), f"{_APPROVE_SESSION}:{interrupt_id}"), reject]


def parse_decision(data: str, place: str) -> tuple[str, dict[str, Any]] | None:
    """(interrupt id, decision) from button data, or None if it isn't an approval button. `place`
    names where a rejection happened, for example "Telegram"."""
    # A tainted request offers no session button; one pressed anyway is ignored by approval.ask.
    if (decision := _parse(data, _APPROVE_SESSION, _REJECT, place)) and decision[1]["approved"]:
        return decision[0], decision[1] | {"session": True}
    return _parse(data, _APPROVE, _REJECT, place)


def job_approval_text(t: Texts, title: str, request: dict[str, Any]) -> str:
    return f"{t('{title} is waiting for you.', title=title)}\n\n{approval_text(t, request)}"


def job_approval_buttons(t: Texts, interrupt_id: str) -> Buttons:
    return [(t("✅ Approve"), f"{_JOB_APPROVE}:{interrupt_id}"), (t("❌ Reject"), f"{_JOB_REJECT}:{interrupt_id}")]


def parse_job_decision(data: str, place: str) -> tuple[str, dict[str, Any]] | None:
    """Like `parse_decision`, for the buttons of a scheduled job's request."""
    return _parse(data, _JOB_APPROVE, _JOB_REJECT, place)


def _parse(data: str, approve: str, reject: str, place: str) -> tuple[str, dict[str, Any]] | None:
    action, _, interrupt_id = data.partition(":")
    if action not in (approve, reject) or not interrupt_id:
        return None
    approved = action == approve
    return interrupt_id, {"approved": approved, "reason": "" if approved else f"rejected in {place}"}
