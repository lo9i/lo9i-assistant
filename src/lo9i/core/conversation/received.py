"""A user message as the model received it, in its parts for the apps to show (`GET /conversations/<id>/messages/
<message id>/received`): the turn header, what the user wrote, the notes lo9i added (relevant memories, where a
question was asked, background work that ended), the messages the assistant sent elsewhere it was told about, the
data from outside it carried (core/untrusted.py), and the files, each as where it's saved. `raw` is the whole text as
read_message gives it (message_text.py)."""

from dataclasses import dataclass, field

from langchain_core.messages import HumanMessage

from lo9i.core import untrusted
from lo9i.core.conversation import message_text, turn_header


@dataclass
class OutsideData:
    source: str
    text: str


@dataclass
class ReceivedMessage:
    message_id: str
    header: str = ""
    text: str = ""
    notes: list[str] = field(default_factory=list)
    sent: list[str] = field(default_factory=list)
    outside: list[OutsideData] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    raw: str = ""


def received(message: HumanMessage) -> ReceivedMessage:
    blocks = message.content if isinstance(message.content, list) else [{"type": "text", "text": message.content}]
    parts = ReceivedMessage(message_id=message.id or "", raw=message_text.whole(message))
    said: list[str] = []
    for block in blocks:
        _sort(block, parts, said)
    parts.text = "\n".join(t for t in said if t.strip())
    return parts


def _sort(block: object, parts: ReceivedMessage, said: list[str]) -> None:
    text = message_text.block_text(block)
    if turn_header.is_date_header(block):
        parts.header = text
    elif (note := turn_header.noted(block)) is not None:
        parts.outside += [OutsideData(source, data) for source, data in untrusted.found(note)]
        if kept := untrusted.without_found(note):
            parts.notes.append(kept)
    elif turn_header.is_sent(block):
        parts.sent.append(text)
    elif isinstance(block, dict) and block.get("type") == "text":
        parts.outside += [OutsideData(source, data) for source, data in untrusted.found(text)]
        said.append(untrusted.without_found(text) if untrusted.holds(text) else text)
    elif text:
        parts.files.append(text)
