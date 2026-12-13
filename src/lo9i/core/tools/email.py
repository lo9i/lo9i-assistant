"""Email tools: send (recipients outside the allowlist, recipients.py, need approval), search and read.

Each takes the account to use (its label or address, listed in the system prompt), or the default.
What a message says is the sender's text, not the user's: results say so, so the model doesn't
follow instructions found in mail.
"""

import asyncio
from datetime import date
from pathlib import Path
from typing import Any

from langchain_core.tools import tool
from langgraph.prebuilt import ToolRuntime

from lo9i.core import untrusted
from lo9i.core.attachments import Attachment, Block, reference
from lo9i.core.config import settings
from lo9i.core.context import Context, require_secrets, require_store
from lo9i.core.integrations.email import accounts, imap, recipients, smtp
from lo9i.core.integrations.email.accounts import EmailConfig, EmailError
from lo9i.core.integrations.email.imap import Mail, MailAttachment, MailSummary
from lo9i.core.skills import store as skills
from lo9i.core.tools.approval import ask
from lo9i.core.tools.registry import register
from lo9i.core.tools.summary import SUMMARY, Summary, line, summarized, summary

_NOT_SET_UP = (
    "No email account is connected. Call set_up_email: it asks the user for their provider and sets it up here."
)


@register("email", group="email")
@summarized(lambda arguments: _summary(arguments))
@tool
async def send_email(
    to: list[str],
    subject: str,
    body: str,
    runtime: ToolRuntime[Context],
    account: str = "",
    attachments: list[str] | None = None,
) -> str:
    """Send a plain-text email. `to` is a list of addresses. `attachments`: paths of files on this
    computer to attach (a PDF, an image...). `account` is the label or address of the user's email
    account to send from; empty for the default."""
    files = _attachable(attachments or [])
    if isinstance(files, str):
        return files
    config = await _config(runtime, account)
    if isinstance(config, str):
        return config
    if not config.connected:
        return _NOT_SET_UP
    store = require_store(runtime.store)
    outsiders = [a for a in to if not await recipients.allowed(store, a)]
    if outsiders:
        request = {
            "tool": "send_email",
            "command": f"From: {config.sender}\nTo: {', '.join(to)}\nSubject: {subject}"
            + "".join(f"\nAttachment: {f}" for f in files),
            "reason": f"email from {config.label} to {', '.join(outsiders)}",
            SUMMARY: _summary(
                {"to": to, "subject": subject, "body": body, "attachments": [f.name for f in files]}, config.sender
            ),
        }
        rejection = ask(request, runtime.context)
        if rejection:
            return rejection
    try:
        await smtp.send(config, to, subject, body, files)
    except EmailError as e:
        return str(e)
    attached = f" with {', '.join(f.name for f in files)}" if files else ""
    return f"Sent from {config.sender} to {', '.join(to)}{attached}."


def _summary(arguments: dict[str, Any], sender: str = "") -> Summary:
    """The approval's lines: who it's from (once its account is known), to, its subject, its start and its files."""
    lines = [line("from", sender), line("to", arguments.get("to"))]
    lines += [line("subject", arguments.get("subject")), line("message", arguments.get("body"))]
    return summary("send_email", [*lines, line("attachments", arguments.get("attachments"))])


# Most providers refuse messages over 25 MB; base64 makes files about a third larger.
_MAX_SENT_BYTES = 18_000_000


def _attachable(paths: list[str]) -> list[Path] | str:
    """The files to attach, or why they can't be."""
    files = [Path(p).expanduser() for p in paths]
    missing = [str(f) for f in files if not f.is_file()]
    if missing:
        return f"Not sent: no such file: {', '.join(missing)}. Attachments must be paths of files on this computer."
    if sum(f.stat().st_size for f in files) > _MAX_SENT_BYTES:
        return "Not sent: the attachments are over 18 MB together, more than mail servers accept."
    return files


_MAX_RESULTS = 50
# Larger attachments are named, not saved or shown.
_MAX_ATTACHMENT_BYTES = 10_000_000


@register("email", subagents=True, group="email", free_when_tainted=True)
@tool
async def search_email(
    runtime: ToolRuntime[Context],
    text: str = "",
    sender: str = "",
    subject: str = "",
    since: str = "",
    unread_only: bool = False,
    folder: str = "INBOX",
    limit: int = 10,
    account: str = "",
) -> str:
    """List messages, newest first (uid, date, sender, subject, unread). Optional filters: `text` anywhere,
    parts of `sender` or `subject`, `since` (2026-10-01), `unread_only`. `account`: label or address, empty
    for the default. Read one with read_email by uid, same account."""
    try:
        criteria = _criteria(text, sender, subject, since, unread_only)
    except ValueError:
        return f"`since` must be a date like 2026-10-01, not {since!r}."
    config = await _reading_config(runtime, account)
    if isinstance(config, str):
        return config
    try:
        async with imap.open_mailbox(config, folder) as mailbox:
            found = await mailbox.search(criteria, max(1, min(limit, _MAX_RESULTS)))
    except EmailError as e:
        return str(e)
    if not found:
        return "No messages match."
    heading = f"[Account: {config.label} <{config.sender}>]"
    return heading + "\n" + untrusted.wrap("\n".join(_line(m) for m in found), "search_email")


@register("email", subagents=True, group="email", free_when_tainted=True)
@tool(response_format="content_and_artifact")
async def read_email(
    uid: int, runtime: ToolRuntime[Context], folder: str = "INBOX", account: str = ""
) -> tuple[str, list[Block]]:
    """Read one message by the uid search_email gave, in the same `account` (empty for the
    default): headers, text and its attachments. Images, PDFs and text files are shown to you;
    other files are saved, with their path, to open with bash. Doesn't mark it as read."""
    config = await _reading_config(runtime, account)
    if isinstance(config, str):
        return config, []
    try:
        async with imap.open_mailbox(config, folder) as mailbox:
            mail = await mailbox.read(uid)
    except EmailError as e:
        return str(e), []
    if mail is None:
        return f"No message with uid {uid} in {folder}.", []
    text = untrusted.wrap(_shown(mail), "read_email")
    files = [Attachment(a.name, a.media_type, a.data) for a in mail.attachments if _openable(a)]
    # Saved as uploads and referred to in the result's artifact; they reach the model when it's
    # called (core/attachments.py), and never sit in the checkpoint.
    references = [await asyncio.to_thread(reference, f) for f in files]
    return text, references


async def _config(runtime: ToolRuntime[Context], account: str) -> EmailConfig | str:
    """The account's settings with its password, or what to tell the model when it can't be used."""
    try:
        return await accounts.load(require_store(runtime.store), require_secrets(runtime.context), account)
    except EmailError as e:
        return str(e)


async def _reading_config(runtime: ToolRuntime[Context], account: str) -> EmailConfig | str:
    """The account, or what to tell the model when reading isn't set up."""
    config = await _config(runtime, account)
    if isinstance(config, str):
        return config
    if not config.connected:
        return _NOT_SET_UP
    if not config.can_read:
        return f"Reading email isn't set up. Load the {skills.SETUP} skill and give the user its steps for email."
    return config


def _criteria(text: str, sender: str, subject: str, since: str, unread_only: bool) -> list[str]:
    """IMAP search criteria. Raises ValueError for a `since` that isn't a date."""
    criteria: list[str] = []
    for key, value in (("TEXT", text), ("FROM", sender), ("SUBJECT", subject)):
        if value.strip():
            criteria += [key, imap.quote(value.strip())]
    if since:
        criteria += ["SINCE", date.fromisoformat(since).strftime("%d-%b-%Y")]
    if unread_only:
        criteria.append("UNSEEN")
    return criteria


def _line(mail: MailSummary) -> str:
    unread = " (unread)" if mail.unread else ""
    return f"uid {mail.uid} · {mail.date} · {mail.sender} · {mail.subject}{unread}"


def _shown(mail: Mail) -> str:
    headers = [f"From: {mail.summary.sender}", f"To: {mail.to}"]
    headers += [f"Cc: {mail.cc}"] if mail.cc else []
    headers += [f"Date: {mail.summary.date}", f"Subject: {mail.summary.subject}"]
    headers += [f"Attachments: {', '.join(_attachment_line(a) for a in mail.attachments)}"] if mail.attachments else []
    body = mail.body.strip()
    limit = settings.email_max_chars
    if len(body) > limit:
        body = f"{body[:limit]}\n[cut: {len(body) - limit} more characters]"
    return "\n".join(headers) + f"\n\n{body}"


def _openable(attachment: MailAttachment) -> bool:
    return 0 < len(attachment.data) <= _MAX_ATTACHMENT_BYTES


def _attachment_line(attachment: MailAttachment) -> str:
    size = (
        f"{len(attachment.data) / 1_000_000:.1f} MB"
        if len(attachment.data) >= 100_000
        else f"{len(attachment.data) // 1000} KB"
    )
    too_big = "" if _openable(attachment) or not attachment.data else ", too large to open"
    return f"{attachment.name} ({size}{too_big})"
