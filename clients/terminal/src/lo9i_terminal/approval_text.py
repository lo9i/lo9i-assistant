"""An approval request in words, for the approval screen and the plain REPL. An MCP tool's call comes with what it
does and what it's given (`call`, the daemon's core/mcp/described.py); any other call with a summary in plain words
(`summary`, core/tools/summary.py): an action titled here, what it's for and why it asks, and a few labeled lines. A
request from a run that read outside content says whose (`outside`). The exact arguments stay in `command`, shown
folded."""

from typing import Any, cast

from lo9i_terminal.i18n import t, translatable

_UNTRUSTED = translatable("{server} isn't trusted, and this tool can change things.")
_ASKS_FIRST = translatable("{server} asks before each use of this tool.")
_PURPOSE = translatable("What for: {purpose}")
_FLAGGED = translatable("Why it asks: {reason}")
_OUTSIDE = translatable("⚠ This was written after reading output from {source}. Check it's what you asked for.")

_TOOL = "tool"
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
    _TOOL: translatable("Use {subject}?"),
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


def call_of(request: dict[str, Any]) -> dict[str, Any] | None:
    call = request.get("call")
    return cast(dict[str, Any], call) if isinstance(call, dict) else None


def summary_of(request: dict[str, Any]) -> dict[str, Any] | None:
    summary = request.get("summary")
    return cast(dict[str, Any], summary) if isinstance(summary, dict) else None


def approval_title(request: dict[str, Any]) -> str:
    if (call := call_of(request)) is not None:
        return t("Approve {tool} from {server}?", tool=call.get("tool"), server=call.get("server"))
    if (summary := summary_of(request)) is not None:
        action = _ACTIONS.get(str(summary.get("action")), _ACTIONS[_TOOL])
        return t(action, subject=summary.get("subject") or "")
    return t("Approve {tool}?", tool=request.get("tool"))


def approval_why(request: dict[str, Any]) -> str:
    """Why an MCP tool's call asks; a request with a summary what its action does when the title doesn't say it
    all, one with neither its reason."""
    if (call := call_of(request)) is not None:
        return t(_ASKS_FIRST if call.get("why") == "asks_first" else _UNTRUSTED, server=call.get("server"))
    if (summary := summary_of(request)) is not None:
        about = _ABOUT.get(str(summary.get("action")))
        return t(about) if about else ""
    return str(request.get("reason") or "")


def outside_note(request: dict[str, Any]) -> str:
    """The warning of a request a run that read outside content asks; "" for any other."""
    source = request.get("outside")
    return t(_OUTSIDE, source=source) if source else ""


def summary_lines(request: dict[str, Any]) -> list[str]:
    """What an MCP tool's call does and is given, or the summary's lines; none for a request with neither."""
    if (call := call_of(request)) is not None:
        return call_lines(call)
    summary = summary_of(request)
    return [*_why(summary), *(_line(one) for one in summary.get("lines") or [])] if summary else []


def _why(summary: dict[str, Any]) -> list[str]:
    """What the call is for, in the model's words, and why lo9i asks, each when the summary says."""
    purpose = [t(_PURPOSE, purpose=summary["purpose"])] if summary.get("purpose") else []
    return purpose + ([t(_FLAGGED, reason=summary["flagged"])] if summary.get("flagged") else [])


def call_lines(call: dict[str, Any]) -> list[str]:
    """What it does, then each argument it's given with what it is, or that it's given none."""
    does = [str(call["does"])] if call.get("does") else []
    arguments = [_argument(a) for a in call.get("arguments") or []]
    return [*does, *(arguments or [t("No arguments: it runs with its defaults.")])]


def _line(line: dict[str, str]) -> str:
    label = _LABELS.get(line.get("label", ""))
    name = t(label) if label else str(line.get("name", "")).replace("_", " ").capitalize()
    return f"• {name}: {line.get('value', '')}"


def _argument(argument: dict[str, str]) -> str:
    about = f" ({argument['about']})" if argument.get("about") else ""
    return f"• {argument.get('name')}: {argument.get('value')}{about}"
