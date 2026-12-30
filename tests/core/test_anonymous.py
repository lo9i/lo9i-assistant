"""Anonymous conversations: the model gets nothing lo9i remembers and can't reach it, nothing learns from one or keeps
it, and all of it is deleted once it's closed, deleted or left idle."""

import asyncio
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from lo9i.core import conversations
from lo9i.core.agent import Session
from lo9i.core.anonymous import is_anonymous, new_id
from lo9i.core.attachments import Attachment
from lo9i.core.background_subagents import records as subagent_records
from lo9i.core.config import settings
from lo9i.core.events import Error
from lo9i.core.mcp.page_cards import PageCard
from lo9i.core.memoryless import REFUSED
from lo9i.core.settings_cards import conversation_card
from tests.conftest import collect

# In what the user, the assistant and its tools say: nothing on disk may hold it once the conversation is gone.
MARK = "zanzibar"
NOTE = Attachment(f"{MARK}.txt", "text/plain", MARK.encode())
MEMORY_TOOLS = {"remember", "forget", "update_profile", "search_memory", "read_message", "list_messages"}
MEMORY_TOOLS |= {"read_tool_output"}


async def _anonymous(service) -> Session:
    return Session("owner", "web", await service.new_anonymous_thread("owner"))


async def _remembering(service, script) -> None:
    """An ordinary conversation leaves a profile, a basic fact, another fact and a conversation about Lisbon."""
    await service.set_profile_section("owner", "interests", ["sailing in Lisbon"])
    script.call("remember", fact="Rex is the dog", basic=True).call("remember", fact="the Lisbon flat is rented")
    script.reply("noted")
    await collect(service.send(await service.session("owner", "web"), "remember my Lisbon things"))
    await _settled(service)


async def _settled(service) -> None:
    """What a turn leaves for the background: indexing, titles."""
    await asyncio.gather(*service._background)


def _asked(script) -> str:
    """The last model call's messages, as text."""
    return "\n".join(m.text for m in script.requests[-1])


def _offered(bound) -> set[str]:
    """The names of the tools a model call was given."""
    return {tool.get("name", "") if isinstance(tool, dict) else tool.name for tool in bound}


# The token ledger and the tools' durations: which model or tool ran and when, never what was said.
_NUMBERS = {"model_calls", "tool_calls"}


def _held(word: str) -> list[str]:
    """Where lo9i's folder holds `word`: the database's tables and files."""
    db = sqlite3.connect(settings.database_path)
    found = []
    tables = {name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    for table in tables - _NUMBERS:
        for row in db.execute(f'SELECT * FROM "{table}"'):
            if any(word.encode() in (v if isinstance(v, bytes) else str(v).encode()) for v in row):
                found.append(table)
                break
    db.close()
    files = [p for p in Path(settings.uploads_dir).rglob("*") if p.is_file()]
    return found + [str(p) for p in files if word in p.name or word.encode() in p.read_bytes()]


def test_an_id_says_a_conversation_is_anonymous():
    assert is_anonymous(new_id("owner"))
    assert not is_anonymous("owner:0123456789ab") and not is_anonymous("owner:anon-0123456789ab:more")


async def test_the_model_gets_nothing_remembered(service, script):
    await _remembering(service, script)
    ordinary = Session("owner", "web", await service.new_thread("owner"))
    await collect(service.send(ordinary, "what about the Lisbon flat?"))
    assert "Rex is the dog" in _asked(script) and "sailing in Lisbon" in _asked(script)
    session = await _anonymous(service)
    script.reply("Tell me more.")
    await collect(service.send(session, "what about the Lisbon flat?"))
    asked = _asked(script)
    assert "This conversation is anonymous" in asked
    for known in ("Rex is the dog", "sailing in Lisbon", "is rented", "Relevant facts", "remember my Lisbon things"):
        assert known not in asked


async def test_the_memory_tools_arent_offered_and_one_called_anyway_doesnt_run(service, script):
    await _remembering(service, script)
    script.call("search_memory", query="Lisbon").call("remember", fact=MARK).reply("I can't here.")
    before = await service.memory_snapshot("owner")
    await collect(service.send(await _anonymous(service), "remember this"))
    assert not MEMORY_TOOLS & _offered(script.bound[-1])
    assert [m.text for m in script.requests[-1] if m.type == "tool"] == [REFUSED, REFUSED]
    assert await service.memory_snapshot("owner") == before


async def test_a_subagent_of_one_cant_search_memory_either(service, script):
    await _remembering(service, script)
    script.call("delegate", task="find it").call("search_memory", query="Lisbon").reply("Nothing.").reply("Nothing.")
    await collect(service.send(await _anonymous(service), "look for it"))
    subagent = script.requests[-2]
    assert [m.text for m in subagent if m.type == "tool"] == [REFUSED]
    assert not MEMORY_TOOLS & _offered(script.bound[-2])


async def test_nothing_learns_from_one_or_finds_it(service, script, digests, titles, dispatch):
    session = await _anonymous(service)
    for n in range(settings.episode_min_turns + 1):
        script.reply(f"{MARK} {n}")
        await collect(service.send(session, f"{MARK} question {n}"))
    service._archive_in_background(session.thread_id, "owner")
    await _settled(service)
    await service.memory_writer.write_all()
    assert digests.inputs == [] and titles.inputs == []
    assert await service.conversations_containing("owner", MARK) == []
    # Nor does the inbox send a message on to it.
    script.reply("New.")
    await collect(service.send(await service.session("owner", "web"), f"more about {MARK}"))
    assert all(c.thread_id != session.thread_id for _, candidates in dispatch.inputs for c in candidates)


async def test_deleting_or_closing_one_leaves_nothing_of_it(service, script):
    for end in (service.delete_conversation, service.close_anonymous):
        session = await _anonymous(service)
        script.call("bash", purpose="For the test.", command=f"echo {MARK}").reply(f"It says {MARK}.")
        await collect(service.send(session, f"{MARK}?", [NOTE]))
        await _settled(service)
        assert _held(MARK)
        # Laid out among Chat's cards.
        cards = [PageCard(id=conversation_card(session.thread_id), columns=2), PageCard(id="cother", columns=0)]
        await service.save_settings_cards("owner", "conversation-cards", cards)
        await end("owner", session.thread_id)
        await _settled(service)
        assert _held(MARK) == [] and _held(session.thread_id) == []
        assert await service.settings_cards("owner") == {"conversation-cards": cards[1:]}
        assert await conversations.anonymous(service.store, "owner") == []


async def test_closing_leaves_an_ordinary_conversation(service):
    session = await service.session("owner", "web")
    await collect(service.send(session, "hello"))
    await service.close_anonymous("owner", session.thread_id)
    assert await service.conversation_messages(session.thread_id)


async def test_one_left_idle_ends_and_one_in_use_stays(service):
    idle, used = await _anonymous(service), await _anonymous(service)
    for session in (idle, used):
        await collect(service.send(session, "hello"))
    now = datetime.now(UTC)
    minutes = timedelta(minutes=settings.anonymous_idle_minutes)
    assert await service.end_idle_anonymous("owner", now + minutes - timedelta(minutes=1)) == 0
    service._active_runs[used.thread_id] = asyncio.current_task()
    try:
        assert await service.end_idle_anonymous("owner", now + minutes + timedelta(minutes=1)) == 1
    finally:
        del service._active_runs[used.thread_id]
    assert [c.thread_id for c in await conversations.anonymous(service.store, "owner")] == [used.thread_id]


async def test_a_message_to_one_that_ended_doesnt_bring_it_back(service, script):
    session = await _anonymous(service)
    await collect(service.send(session, "hello"))
    await service.end_anonymous("owner", session.thread_id)
    asked = len(script.requests)
    events = await collect(service.send(session, f"{MARK} again"))
    assert any(isinstance(e, Error) for e in events)
    assert len(script.requests) == asked and _held(MARK) == []


async def test_what_a_stop_cut_short_left_is_deleted_at_start(service):
    left, kept = await _anonymous(service), await _anonymous(service)
    for session in (left, kept):
        await collect(service.send(session, f"{MARK} {session.thread_id}"))
    # The daemon stopped once it was off the list, before the rest went.
    await conversations.remove(service.store, "owner", left.thread_id)
    assert await service.end_unlisted_anonymous("owner") == 1
    assert _held(left.thread_id) == [] and _held(kept.thread_id)


@pytest.mark.parametrize("ordinary", [True, False])
async def test_only_an_ordinary_ones_background_subagents_stay(service, script, ordinary):
    session = await service.session("owner", "web") if ordinary else await _anonymous(service)
    script.call("delegate", task=f"look for {MARK}", background=True).reply("Sent.").reply("Found.")
    await collect(service.send(session, "go"))
    await _settled(service)
    assert await subagent_records.listed(service.store, session.thread_id)
    await service.close_anonymous("owner", session.thread_id)
    left = await subagent_records.listed(service.store, session.thread_id)
    assert bool(left) == ordinary
