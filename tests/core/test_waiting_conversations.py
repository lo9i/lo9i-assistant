"""A conversation whose run stopped for the user's answer is marked `waiting` until it's answered
(core/agent/runs.py), so the apps list it and say so wherever it was asked."""

from lo9i.core import conversations
from lo9i.core.events import ApprovalRequired
from tests.conftest import collect


async def _waiting(service, thread_id: str) -> bool:
    return (await service.conversation("u", thread_id)).waiting


async def _asked(service, script, *replies: str):
    script.call("ask_user", question="Which seat?", options=["Aisle", "Window"])
    for reply in replies:
        script.reply(reply)
    session = await service.session("u", "web")
    events = await collect(service.send(session, "book it"))
    return session, next(e for e in events if isinstance(e, ApprovalRequired))


async def test_marked_while_a_question_waits_and_cleared_by_its_answer(service, script):
    session, question = await _asked(service, script, "Booked.")
    assert await _waiting(service, session.thread_id)
    await collect(service.resume(session, {question.interrupt_id: {"choices": ["Aisle"]}}))
    assert not await _waiting(service, session.thread_id)


async def test_cleared_by_a_new_message_which_declines_what_waits(service, script):
    session, _ = await _asked(service, script, "Fine.")
    await collect(service.send(session, "never mind"))
    assert not await _waiting(service, session.thread_id)


async def test_a_start_marks_those_left_waiting_and_clears_those_that_arent(service, script):
    session, _ = await _asked(service, script, "Hi.")
    await conversations.mark_waiting(service.store, "u", session.thread_id, False)
    other = await service.new_thread("u")
    await conversations.touch(service.store, "u", other, "Hello", "web", "2026-12-27T00:00:00+00:00")
    await conversations.mark_waiting(service.store, "u", other, True)
    assert await service.settle_waiting("u") == 2
    assert await _waiting(service, session.thread_id) and not await _waiting(service, other)
