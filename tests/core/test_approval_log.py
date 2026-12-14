"""Every approval asked of the owner is recorded with where it came from and how it was answered
(core/approval_log/), and logged."""

import asyncio
import logging

import pytest

from lo9i.core import inbox
from lo9i.core.approval_log.records import CODING_TASK, JOB, PLUGIN_INSTALL, Source
from lo9i.core.events import ApprovalRequired, ToolFinished
from lo9i.core.mcp import owner_approval
from lo9i.core.tools.summary import SUMMARY, line, summary
from tests.conftest import collect
from tests.core.test_job_approvals import _due_job, _Forwarder, _run


def _log(service):
    return service._storage.approvals


async def _asked_in_conversation(service, script) -> tuple:
    script.call("bash", purpose="For the test.", command="rm -rf build").reply("Removed.")
    session = await service.session("owner", "web")
    events = await collect(service.send(session, "clean the build"))
    return session, next(e for e in events if isinstance(e, ApprovalRequired))


async def test_a_conversations_approval_is_recorded_with_its_source_and_answer(service, script, caplog):
    caplog.set_level(logging.INFO, "lo9i.core.approval_log")
    session, asked = await _asked_in_conversation(service, script)
    [pending] = await service.list_approvals()
    assert pending.id == asked.interrupt_id and pending.status == "pending" and pending.tool == "bash"
    assert pending.source.kind == "conversation" and pending.source.thread_id == session.thread_id
    assert pending.sent_to == ["web"] and "rm -rf build" in pending.command and pending.reason
    # A message written outside a conversation runs in the inbox, which the record names so.
    assert session.thread_id == await inbox.current(service.store, "owner") and pending.source.title == "Inbox"
    await collect(service.resume(session, {asked.interrupt_id: {"approved": True, "session": True}}))
    [answered] = await service.list_approvals()
    assert answered.status == "approved_for_session" and answered.responded_on == "web" and answered.responded_at
    logged = [r.getMessage() for r in caplog.records]
    assert any(asked.interrupt_id in m and "bash" in m and "conversation" in m for m in logged)
    assert any(asked.interrupt_id in m and "approved_for_session on web" in m for m in logged)


async def test_a_call_approved_for_the_session_is_recorded_as_approved_without_asking(service, script):
    session, asked = await _asked_in_conversation(service, script)
    await collect(service.resume(session, {asked.interrupt_id: {"approved": True, "session": True}}))
    script.call("bash", purpose="For the test.", command="rm -rf dist").reply("Removed too.")
    await collect(service.send(session, "and dist"))
    await _log(service).until_written()
    newest = (await service.list_approvals())[0]
    assert newest.status == "auto_approved" and "rm -rf dist" in newest.command
    assert newest.source.thread_id == session.thread_id


async def test_a_new_message_instead_of_an_answer_records_a_rejection(service, script):
    session, asked = await _asked_in_conversation(service, script)
    script.reply("Fine.")
    await collect(service.send(session, "never mind"))
    [declined] = await service.list_approvals(status="denied")
    assert declined.id == asked.interrupt_id and "new message" in declined.note


class _Telegram(_Forwarder):
    """Answers on its own channel, as a chat channel's buttons do (core/channels/chat/conversations.py)."""

    async def forward(self, interrupt_id, title, request):
        self.requests.append((title, request))
        answer = self._service.approvals.answer
        asyncio.get_running_loop().call_soon(answer, interrupt_id, self._decision, "telegram")


async def test_a_jobs_approval_records_the_channel_it_went_to_and_was_answered_on(service, script):
    forwarder = _Telegram(service, {"approved": False, "reason": "not today"})
    service.approvals.register("telegram", forwarder)
    script.call("bash", purpose="For the test.", command="rm -rf build").reply("Skipped.")
    await _run(service, _due_job())
    await _log(service).until_written()
    [record] = await service.list_approvals()
    assert record.source == Source(JOB, "cleanup", "cleanup")
    assert record.sent_to == ["telegram"] and record.status == "denied" and record.responded_on == "telegram"
    assert record.note == "not today"


async def test_a_jobs_approval_nobody_answers_is_recorded_as_expired(service, script, monkeypatch):
    monkeypatch.setattr("lo9i.core.config.settings.job_approval_minutes", 0)
    service.approvals.register("telegram", _Forwarder(service, None))
    script.call("bash", purpose="For the test.", command="rm -rf build").reply("Skipped.")
    await _run(service, _due_job())
    [record] = await service.list_approvals()
    assert record.status == "expired" and record.sent_to == ["telegram"]


async def test_an_unattended_run_with_no_channel_records_its_denial(service, script):
    script.call("bash", purpose="For the test.", command="rm -rf build").reply("Couldn't.")
    await _run(service, _due_job())
    await _log(service).until_written()
    [record] = await service.list_approvals()
    assert record.status == "denied" and record.source.kind == JOB and "no chat channel" in record.note


async def test_a_coding_tasks_approval_names_the_task(service):
    request = {
        "tool": "claude-code",
        "command": "Stop task t1",
        "reason": "claude-code edits files and runs commands",
        SUMMARY: summary("stop_task", [line("task", "t1")], "claude-code"),
    }
    await _log(service).asked("i1", request, "owner:abc")
    [record] = await service.list_approvals()
    assert record.source.kind == CODING_TASK and record.source.id == "t1" and record.source.thread_id == "owner:abc"
    assert record.summary.startswith("stop_task claude-code") and "task: t1" in record.summary


async def test_the_first_answer_wins_and_other_requests_are_not_recorded(service):
    log = _log(service)
    assert await log.asked("i1", {"tool": "bash", "command": "ls"}, "", source=Source(PLUGIN_INSTALL, "phone"))
    assert not await log.asked("i1", {"tool": "bash", "command": "ls"}, "")
    assert not await log.asked("q1", {"kind": "question", "question": "Which?"}, "owner:abc")
    await log.sent("i1", "telegram")
    assert await log.answered("i1", {"approved": False, "reason": "no"}, "telegram")
    assert not await log.answered("i1", {"approved": True}, "worker")
    [record] = await service.list_approvals()
    assert (record.status, record.responded_on, record.sent_to) == ("denied", "telegram", ["telegram"])


async def test_a_tainted_runs_approval_is_never_approved_for_the_session(service):
    log = _log(service)
    await log.asked("i1", {"tool": "bash", "command": "ls", "tainted": True}, "")
    await log.answered("i1", {"approved": True, "session": True}, "web")
    [record] = await service.list_approvals()
    assert record.tainted and record.status == "approved"


@pytest.mark.parametrize("status", ["approved", "pending"])
async def test_the_list_keeps_a_status_when_asked(service, status):
    log = _log(service)
    await log.asked("i1", {"tool": "bash"}, "")
    await log.asked("i2", {"tool": "bash"}, "")
    await log.answered("i2", {"approved": True}, "web")
    assert [a.id for a in await service.list_approvals(status=status)] == ["i2" if status == "approved" else "i1"]


async def test_the_owners_approval_for_a_device_is_recorded_as_a_plugin_install(service):
    service.approvals.register("telegram", _Forwarder(service, {"approved": True}))
    request = owner_approval.repository("https://example.com/repo.git", "phone")
    await owner_approval.ask(service.approvals, _log(service), service.bus, request, "phone", 1)
    await _log(service).until_written()
    [record] = await service.list_approvals()
    assert record.source.kind == PLUGIN_INSTALL and record.source.id == "phone"
    assert record.status == "approved" and record.responded_on == "app" and record.sent_to == ["telegram"]


async def test_the_assistant_reads_the_record_with_list_approvals(service, script):
    await _log(service).asked("i1", {"tool": "bash", "command": "rm -rf build", "reason": "recursive delete"}, "")
    await _log(service).answered("i1", {"approved": False, "reason": "not now"}, "telegram")
    script.call("list_approvals", status="denied").reply("You rejected one.")
    session = await service.session("owner", "cli")
    events = await collect(service.send(session, "why did I get approval requests?"))
    output = next(e.output for e in events if isinstance(e, ToolFinished) and e.name == "list_approvals")
    assert "denied on telegram" in output and "rm -rf build" in output and "recursive delete" in output
    assert "not now" in output
