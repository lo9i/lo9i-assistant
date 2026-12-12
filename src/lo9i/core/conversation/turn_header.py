"""The header at the start of every user message: date, time and channel, then the messages the
assistant sent on this channel from elsewhere since the user last wrote (core/conversation/sent.py),
and notes for the assistant (the offer to get to know the user, core/conversation/introduction.py)."""

import re
from collections.abc import Sequence
from datetime import datetime
from zoneinfo import ZoneInfo

from langchain_core.messages import BaseMessage, HumanMessage

from lo9i.core.config import settings
from lo9i.core.conversation import prompts

_HEADER = re.compile(r"^\[[^\]]*, via ([\w-]+)\]$")
_HEADER_TIME = re.compile(r"^\[\w+ (\d{4}-\d{2}-\d{2} \d{2}:\d{2}) ")
_SENT = "[You sent this on "
_NOTE = "[Note for you, not from the user:]"


def header_block(channel: str, now: datetime) -> dict[str, str]:
    local = now.astimezone(ZoneInfo(settings.timezone))
    return {"type": "text", "text": f"[{local:%a %Y-%m-%d %H:%M %Z}, via {channel}]"}


def sent_block(channel: str, at: datetime, text: str, proactive: bool = False) -> dict[str, str]:
    """`proactive`: sent on the assistant's own initiative (the briefing, a reminder), so the block says how to act
    on an answer to it, which the system prompt doesn't."""
    local = at.astimezone(ZoneInfo(settings.timezone))
    sent = f"{_SENT}{channel} at {local:%a %Y-%m-%d %H:%M %Z}, outside this chat:]\n{text}"
    return {"type": "text", "text": f"{sent}\n{prompts.load('answering_proactive')}" if proactive else sent}


def note_block(text: str) -> dict[str, str]:
    return {"type": "text", "text": f"{_NOTE}\n{text}"}


def noted(block: object) -> str | None:
    """The text of a block `note_block` made, without the line that marks it; None for any other block."""
    text = _text_of(block)
    return text.removeprefix(_NOTE).lstrip("\n") if text is not None and text.startswith(_NOTE) else None


def is_sent(block: object) -> bool:
    """True for a block `sent_block` made."""
    return (_text_of(block) or "").startswith(_SENT)


def _text_of(block: object) -> str | None:
    if not (isinstance(block, dict) and block.get("type") == "text"):
        return None
    return str(block.get("text", ""))


def is_header(block: object) -> bool:
    """True for the blocks `header_block`, `sent_block` and `note_block` made, so displays can leave
    them out."""
    if _channel(block) is not None:
        return True
    return isinstance(block, dict) and str(block.get("text", "")).startswith((_SENT, _NOTE))


def said(message: BaseMessage) -> str:
    """The message's text, without its turn header and notes."""
    blocks = message.content if isinstance(message.content, list) else [{"type": "text", "text": message.content}]
    texts = [b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text" and not is_header(b)]
    return "\n".join(t for t in texts if t.strip())


def channel_of(message: BaseMessage) -> str | None:
    """The channel a user message came from, by its turn header; None without one."""
    content = message.content if isinstance(message, HumanMessage) else None
    return _channel(content[0]) if isinstance(content, list) and content else None


def is_date_header(block: object) -> bool:
    """True for the block `header_block` made: the date, time and channel, without the notes after it."""
    return _channel(block) is not None


def channels(messages: Sequence[BaseMessage]) -> list[str]:
    """The channels the user's messages came from, in the order they were first used."""
    found: dict[str, None] = {}
    for message in messages:
        if (channel := channel_of(message)) is not None:
            found[channel] = None
    return list(found)


def sent_at(message: HumanMessage) -> str | None:
    """The local date and time in the message's turn header ("2026-09-30 14:05"), None without one."""
    first = message.content[0] if isinstance(message.content, list) and message.content else None
    if not isinstance(first, dict) or _channel(first) is None:
        return None
    match = _HEADER_TIME.match(str(first.get("text", "")))
    return match.group(1) if match else None


def written_at(message: HumanMessage) -> str:
    """When the message was written, by its turn header, as ISO 8601 in the assistant's timezone; "" without one."""
    local = sent_at(message)
    if local is None:
        return ""
    when = datetime.strptime(local, "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo(settings.timezone))
    return when.isoformat()


def _channel(block: object) -> str | None:
    if not (isinstance(block, dict) and block.get("type") == "text"):
        return None
    match = _HEADER.match(str(block.get("text", "")))
    return match.group(1) if match else None
