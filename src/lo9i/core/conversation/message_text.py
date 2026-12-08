"""A past message as the model got it, for read_message (core/tools/memory.py): every text block, the turn header
and its notes (a page's context, a note about the inbox) included, each file it refers to as where it's saved, and the
tool calls it made. Data from outside keeps the markers it was written with (core/untrusted.py)."""

import json
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage

from lo9i.core import uploads
from lo9i.core.attachments import is_reference
from lo9i.core.conversation.turn_header import sent_at

_PREVIEW = 80


def role(message: BaseMessage) -> str:
    if isinstance(message, ToolMessage):
        return f"tool result of {message.name or 'a tool'} (call_id: {message.tool_call_id})"
    return {HumanMessage: "user", AIMessage: "assistant"}.get(type(message), message.type)


def whole(message: BaseMessage) -> str:
    content = message.content
    parts = [content] if isinstance(content, str) else [block_text(b) for b in content]
    if isinstance(message, AIMessage):
        parts += [f"[Called {c['name']} with {json.dumps(c['args'], ensure_ascii=False)}]" for c in message.tool_calls]
    return "\n".join(p for p in parts if p)


def preview(message: BaseMessage) -> str:
    text = " ".join(whole(message).split())
    return text if len(text) <= _PREVIEW else text[:_PREVIEW] + "…"


def times(messages: list[BaseMessage]) -> list[str]:
    """Each message's time: its turn's, from the user message's header before it; "" before any."""
    at, found = "", []
    for message in messages:
        if isinstance(message, HumanMessage):
            at = sent_at(message) or at
        found.append(at)
    return found


def block_text(block: Any) -> str:
    """A block as the model reads it: its text, a file as where it's saved; "" for a tool call or thinking."""
    if isinstance(block, str):
        return block
    if not isinstance(block, dict):
        return ""
    if block.get("type") == "text":
        return str(block.get("text", ""))
    if is_reference(block):
        upload = block["value"]["upload"]
        return f"[File {upload['name']} ({upload['media_type']}), saved at {uploads.absolute(upload['path'])}]"
    # Tool calls come from the message's tool_calls; thinking was the model's own, not something it received.
    if block.get("type") in {"tool_call", "reasoning"}:
        return ""
    return f"[{block.get('type', 'unknown')} block]"
