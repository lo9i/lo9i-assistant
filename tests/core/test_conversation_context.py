"""What the model got, shown to the user: a message as received, in its parts, and the conversation's context."""

from datetime import UTC, datetime

import pytest
from langchain_core.messages import HumanMessage

from lo9i.core import untrusted
from lo9i.core.agent import ConversationError
from lo9i.core.conversation import page_conversations
from lo9i.core.conversation.received import received
from lo9i.core.conversation.turn_header import header_block, note_block
from lo9i.core.i18n import Texts
from tests.conftest import collect


def test_a_message_splits_into_its_header_text_notes_and_data_from_outside():
    message = HumanMessage(
        [
            header_block("web", datetime(2026, 12, 8, 10, 0, tzinfo=UTC)),
            note_block("Relevant facts:\n- likes tea"),
            page_conversations.note("watchlist", "Dune, 2021"),
            {"type": "text", "text": "what is this?"},
        ],
        id="m1",
    )
    parts = received(message)
    assert parts.message_id == "m1" and "via web]" in parts.header
    assert parts.text == "what is this?"
    assert parts.notes[0] == "Relevant facts:\n- likes tea"
    assert "watchlist" in parts.notes[1] and "Dune" not in parts.notes[1]
    assert [(d.source, d.text) for d in parts.outside] == [("watchlist page", "Dune, 2021")]
    assert parts.raw.endswith("what is this?") and untrusted.holds(parts.raw)


async def test_a_sent_message_reads_back_as_received(service, script):
    script.reply("Hi.")
    session = await service.session("owner", "cli")
    await collect(service.send(session, "hello there"))
    [user] = [m for m in await service.conversation_messages(session.thread_id) if m.role == "user"]
    parts = await service.received_message(session.thread_id, user.message_id)
    assert parts.text == "hello there" and "via cli]" in parts.header
    with pytest.raises(ConversationError):
        await service.received_message(session.thread_id, "nope")


async def test_the_conversation_context_is_the_prompt_its_epoch_built(service, script):
    texts = Texts("en", {})
    session = await service.session("owner", "cli")
    before = await service.conversation_context("owner", session.thread_id, texts)
    assert before.current and before.sections and before.system_prompt
    script.reply("Hi.")
    await collect(service.send(session, "hello"))
    context = await service.conversation_context("owner", session.thread_id, texts)
    state = await service._graph.aget_state({"configurable": {"thread_id": session.thread_id}})
    assert context.current and context.system_prompt == state.values["system_prompt"]
    assert "Profile" in [s.name for s in context.sections]
