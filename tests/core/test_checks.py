"""The assistant's own checks (core/conversation/checks.py): the follow_up tool, the backstop for a reply that still
asks the user to come back, and the check running later as a turn of the same conversation."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from lo9i.core import conversations, untrusted
from lo9i.core.agent import Session
from lo9i.core.context import Context
from lo9i.core.conversation import checks, come_back, queued
from lo9i.core.conversation.queued import Queued
from lo9i.core.events import ApprovalRequired
from lo9i.core.tools import web
from tests.conftest import collect
from tests.core.test_untrusted import _Web


@pytest.mark.parametrize(
    ("text", "minutes"),
    [
        ("Write to me in about an hour and I'll check how it went.", 60),
        ("Check back in 20 minutes.", 20),
        ("Let me know in half an hour and I'll look at the log.", 30),
        ("Escribime en una hora y reviso cómo salió.", 60),
        ("Avisame en unos 40 minutos y lo miro.", 40),
        ("Volvé en 2 horas y vemos el resultado.", 120),
        ("Pregúntame en media hora.", 30),
        ("Ping me in 1.5 hours.", 90),
    ],
)
def test_a_sentence_asking_the_user_to_come_back_is_found_with_its_wait(text, minutes):
    found = come_back.found(f"memtester is running. {text} Strata is stopped meanwhile.")
    assert found is not None
    assert (found.sentence, found.minutes) == (text, minutes)


@pytest.mark.parametrize(
    "text",
    [
        "The build takes about 40 minutes.",
        "Write the config file in /etc and restart it.",
        "I'll check it in 10 minutes myself.",
        "Escribí el archivo y en 5 minutos termina.",
    ],
)
def test_a_reply_that_doesnt_ask_the_user_to_come_back_isnt_found(text):
    assert come_back.found(text) is None


def test_the_sentence_is_taken_out_and_the_space_tidied():
    text = "Started memtester.\n\nWrite to me in an hour and I'll check.\n\nStrata is stopped."
    found = come_back.found(text)
    assert found is not None
    assert come_back.without(text, found.sentence) == "Started memtester.\n\nStrata is stopped."


async def _conversation(service, script) -> Session:
    script.reply("Sure.")
    session = Session("owner", "web", await service.new_thread("owner"))
    await collect(service.send(session, "run memtester on lo9i-nd"))
    return session


async def test_follow_up_schedules_a_check_in_its_conversation(service, script):
    session = await _conversation(service, script)
    script.call(
        "follow_up", in_minutes=60, what_to_check="read ~/memtest.log, start Strata again", label="memory test"
    ).reply("Started.")
    await collect(service.send(session, "go"))
    [check] = await service.follow_up_checks("owner", session.thread_id)
    assert (check.what, check.chain, check.channel) == ("read ~/memtest.log, start Strata again", 1, "web")
    assert check.label == "memory test"
    due = datetime.fromisoformat(check.due_at) - datetime.now(UTC)
    assert timedelta(minutes=59) < due <= timedelta(minutes=60)


async def test_a_due_check_runs_as_a_turn_of_the_same_conversation_and_leaves_it_unread(service, script):
    session = await _conversation(service, script)
    past = datetime.now(UTC) - timedelta(minutes=5)  # due while the daemon was down
    await checks.schedule(
        service.store, "owner", session.thread_id, "web", past, "read ~/memtest.log", 1, "memory test"
    )
    [due] = await service.queue_due_checks("owner", datetime.now(UTC))
    assert await service.follow_up_checks("owner", session.thread_id) == []
    waiting = await queued.take(service.store, "owner", session.thread_id)
    assert waiting == Queued("web", "read ~/memtest.log", check_chain=1, check_label="memory test", check_id=due.id)
    assert waiting is not None
    script.reply(_PASSED)
    await collect(service.check_back(session, waiting.text, waiting.check_chain, waiting.check_label, waiting.check_id))
    # Followed as one from when it was scheduled to how it went.
    assert [ran.id for ran in await service.ran_checks("owner", session.thread_id)] == [due.id]
    request = script.requests[-1]
    asked = next(m for m in reversed(request) if isinstance(m, HumanMessage))
    assert "automatic check" in str(asked.content) and "read ~/memtest.log" in str(asked.content)
    assert "run memtester on lo9i-nd" in str(request)  # with the conversation's history
    shown = [(m.role, m.text) for m in await service.conversation_messages(session.thread_id)][-2:]
    assert shown == [("notice", "Automatic check: memory test"), ("assistant", _PASSED)]
    listed = await conversations.load(service.store, "owner", session.thread_id)
    assert listed is not None and listed.unread
    await service.mark_read("owner", session.thread_id)
    listed = await conversations.load(service.store, "owner", session.thread_id)
    assert listed is not None and not listed.unread


_PASSED = "memtester passed: no errors. Strata is running again."


async def test_a_check_without_a_label_never_shows_what_it_checks(service, script):
    session = await _conversation(service, script)
    script.reply(_PASSED)
    await collect(service.check_back(session, "curl --unix-socket ~/.lo9i/daemon.sock", 1))
    notice = [m.text for m in await service.conversation_messages(session.thread_id) if m.role == "notice"][-1]
    assert notice == "Automatic check"


async def test_follow_up_without_a_label_isnt_scheduled(service, script):
    session = await _conversation(service, script)
    script.call("follow_up", in_minutes=60, what_to_check="the log", label=" ").reply("Hm.")
    await collect(service.send(session, "go"))
    assert await service.follow_up_checks("owner", session.thread_id) == []


async def test_a_check_scheduled_from_a_check_goes_on_the_chain_until_its_end(service, script):
    session = await _conversation(service, script)
    script.call("follow_up", in_minutes=30, what_to_check="again", label="the log").reply("Not done yet.")
    await collect(service.check_back(session, "the log", 2))
    [check] = await service.follow_up_checks("owner", session.thread_id)
    assert check.chain == 3
    await service.cancel_follow_up_check("owner", session.thread_id, check.id)
    script.call("follow_up", in_minutes=30, what_to_check="again", label="the log").reply("I stopped checking.")
    await collect(service.check_back(session, "the log", checks.MAX_CHAIN))
    assert await service.follow_up_checks("owner", session.thread_id) == []
    answered = next(m for m in reversed(script.requests[-1]) if isinstance(m, ToolMessage))
    assert "stopped checking" in answered.text


async def test_cancelling_a_check_of_another_conversation_does_nothing(service, script):
    session = await _conversation(service, script)
    later = datetime.now(UTC) + timedelta(hours=1)
    check = await checks.schedule(service.store, "owner", session.thread_id, "web", later, "x", 1)
    assert not await service.cancel_follow_up_check("owner", "owner:other", check.id)
    assert await service.cancel_follow_up_check("owner", session.thread_id, check.id)
    assert await service.follow_up_checks("owner", session.thread_id) == []


def _answers(script) -> list[str]:
    """What the tools answered in the last model call's messages."""
    return [m.text for m in script.requests[-1] if isinstance(m, ToolMessage)]


async def test_follow_up_answers_with_its_id_and_the_checks_already_pending(service, script):
    session = await _conversation(service, script)
    script.call("follow_up", in_minutes=30, what_to_check="the old log", label="the log").reply("Ok.")
    await collect(service.send(session, "go"))
    [old] = await service.follow_up_checks("owner", session.thread_id)
    assert old.id in _answers(script)[-1] and "pending" not in _answers(script)[-1]
    later = datetime.now(UTC) + timedelta(hours=1)
    other = await checks.schedule(service.store, "owner", "owner:other", "web", later, "elsewhere", 1)
    script.call("follow_up", in_minutes=60, what_to_check="the new log", label="the log").reply("Ok.")
    await collect(service.send(session, "again"))
    [_, new] = await service.follow_up_checks("owner", session.thread_id)
    scheduled, pending = _answers(script)[-1].split("\n\n")
    assert new.id in scheduled and "in 60 minutes (" in scheduled
    assert old.id in pending and "the old log" in pending
    assert new.id not in pending and other.id not in pending


async def test_the_assistant_cancels_a_pending_check_and_the_apps_are_told(service, script):
    session = await _conversation(service, script)
    later = datetime.now(UTC) + timedelta(hours=1)
    old = await checks.schedule(service.store, "owner", session.thread_id, "web", later, "old", 1)
    new = await checks.schedule(service.store, "owner", session.thread_id, "web", later, "new", 1)
    before = service.bus.last_id
    script.call("cancel_follow_up", follow_up_id=old.id).reply("Dropped it.")
    await collect(service.send(session, "drop the old one"))
    assert _answers(script)[-1].startswith("Cancelled")
    assert await service.follow_up_checks("owner", session.thread_id) == [new]
    async with asyncio.timeout(1):
        await anext(event async for event in service.bus.subscribe(before) if event.kind == "follow_up_checks")


async def test_the_assistant_cant_cancel_an_unknown_check_or_another_conversations(service, script):
    session = await _conversation(service, script)
    later = datetime.now(UTC) + timedelta(hours=1)
    other = await checks.schedule(service.store, "owner", "owner:other", "web", later, "elsewhere", 1)
    script.call("cancel_follow_up", follow_up_id=other.id).reply("Hm.")
    await collect(service.send(session, "drop it"))
    assert _answers(script)[-1].startswith("Not cancelled") and "None is pending here." in _answers(script)[-1]
    assert await service.follow_up_checks("owner", "owner:other") == [other]
    mine = await checks.schedule(service.store, "owner", session.thread_id, "web", later, "the log", 1)
    script.call("cancel_follow_up", follow_up_id="nope").reply("Hm.")
    await collect(service.send(session, "drop it"))
    assert mine.id in _answers(script)[-1] and "elsewhere" not in _answers(script)[-1]
    assert await service.follow_up_checks("owner", session.thread_id) == [mine]


async def test_a_pending_check_from_outside_content_is_listed_as_data(service, script):
    session = await _conversation(service, script)
    later = datetime.now(UTC) + timedelta(hours=1)
    what = untrusted.wrap("see the page " + "x" * 500, "web_extract")
    await checks.schedule(service.store, "owner", session.thread_id, "web", later, what, 1)
    script.call("follow_up", in_minutes=60, what_to_check="the log", label="the log").reply("Ok.")
    await collect(service.send(session, "go"))
    [(source, text)] = untrusted.found(_answers(script)[-1])
    assert source == "web_extract" and text.startswith("see the page x") and text.endswith("…")


async def test_a_reply_asking_the_user_to_come_back_schedules_a_check_and_loses_the_sentence(service, script):
    session = await _conversation(service, script)
    script.reply("memtester 40G 1 started, Strata stopped. Write to me in about an hour and I'll check how it went.")
    await collect(service.send(session, "start it"))
    [check] = await service.follow_up_checks("owner", session.thread_id)
    assert check.chain == 1 and "memtester 40G 1 started" in check.what
    due = datetime.fromisoformat(check.due_at) - datetime.now(UTC)
    assert timedelta(minutes=59) < due <= timedelta(minutes=60)
    reply = (await service.conversation_messages(session.thread_id))[-1]
    assert reply.text == "memtester 40G 1 started, Strata stopped."


async def test_a_reply_that_only_asks_to_come_back_isnt_left_blank(service, script):
    session = await _conversation(service, script)
    script.reply("Write to me in an hour.")
    await collect(service.send(session, "start it"))
    assert len(await service.follow_up_checks("owner", session.thread_id)) == 1
    assert (await service.conversation_messages(session.thread_id))[-1].text == "Write to me in an hour."


async def test_no_backstop_check_when_the_turn_scheduled_one(service, script):
    session = await _conversation(service, script)
    script.call("follow_up", in_minutes=60, what_to_check="the log", label="the log")
    script.reply("Started; write to me in an hour.")
    await collect(service.send(session, "start it"))
    assert len(await service.follow_up_checks("owner", session.thread_id)) == 1


async def test_no_backstop_in_a_scheduled_run(service):
    reply = AIMessage(content="Write to me in an hour.")
    context = Context("owner", "worker")
    kept = await checks.instead_of_coming_back(service.store, context, "job:x:1", [HumanMessage("go")], reply)
    assert kept is reply
    assert await checks.every(service.store, "owner") == []


async def test_follow_up_after_a_page_was_read_doesnt_ask_and_its_check_stays_tainted(service, script, monkeypatch):
    monkeypatch.setattr(web, "_web", _Web())
    session = await _conversation(service, script)
    script.call("web_extract", url="https://example.com").call(
        "follow_up", in_minutes=10, what_to_check="see if the page changed", label="the page"
    ).reply("I'll check.")
    events = await collect(service.send(session, "read example.com and check it later"))
    assert not [e for e in events if isinstance(e, ApprovalRequired)]
    [check] = await service.follow_up_checks("owner", session.thread_id)
    # What a tainted run asked to check is data from where it read: the check's turn asks before changing things.
    assert untrusted.source_in([HumanMessage(check.what)]).startswith("web_extract")
    assert "see if the page changed" in check.what
