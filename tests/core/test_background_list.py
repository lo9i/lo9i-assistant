"""What a conversation has in the background, in one list (core/agent/background_work.py), and the records behind its
plugins' work (core/mcp/works.py) and the checks that ran."""

from datetime import UTC, datetime, timedelta

from langgraph.store.memory import InMemoryStore

from lo9i.core.agent import Session
from lo9i.core.agent.background_work import BackgroundItem, ordered
from lo9i.core.background import Origin
from lo9i.core.background_subagents import records
from lo9i.core.background_subagents.records import BackgroundSubagent
from lo9i.core.conversation import checks
from lo9i.core.mcp.background import WorkFinished, WorkStarted
from lo9i.core.mcp.works import KEPT_ENDED, Works
from tests.conftest import collect

_ORIGIN = Origin("owner", "t1", "web")


def _item(id: str, status, started_at: str, ended_at: str = "") -> BackgroundItem:
    return BackgroundItem(id, "plugin", id, status, started_at, ended_at)


def test_running_ones_come_first_then_scheduled_then_the_latest_ended():
    items = [
        _item("old", "done", "1", "2"),
        _item("later", "scheduled", "9"),
        _item("failed", "failed", "1", "5"),
        _item("asks", "waiting", "3"),
        _item("soon", "scheduled", "8"),
        _item("runs", "running", "4"),
    ]
    assert [i.id for i in ordered(items)] == ["runs", "asks", "soon", "later", "failed", "old"]


async def test_a_plugins_work_is_kept_with_its_title_and_how_it_ended():
    works = Works(InMemoryStore())
    await works.started("youtube", WorkStarted(work="video-1", origin=_ORIGIN, title="https://youtu.be/abc"))
    await works.started("youtube", WorkStarted(work="video-1", title="ignored without an origin"))
    await works.started("youtube", WorkStarted(work="video-1", origin=_ORIGIN, title="Zoo"))
    [work] = await works.of_thread("owner", "t1")
    assert (work.title, work.status) == ("Zoo", "running")
    await works.finished("youtube", WorkFinished(work="video-1", origin=_ORIGIN, ok=False, text="Video unavailable"))
    [work] = await works.of_thread("owner", "t1")
    assert (work.status, work.text) == ("failed", "Video unavailable") and work.ended_at
    assert await works.of_thread("owner", "t2") == []
    # Its names start again when its process does: another piece of work.
    await works.started("youtube", WorkStarted(work="video-1", origin=_ORIGIN))
    assert [w.status for w in await works.of_thread("owner", "t1")] == ["running", "failed"]
    await works.forget("owner", "t1")
    assert await works.of_thread("owner", "t1") == []


async def test_work_without_its_conversation_or_from_a_scheduled_run_isnt_listed():
    works = Works(InMemoryStore())
    await works.started("browser", WorkStarted(work="window"))
    await works.finished("browser", WorkFinished(work="window", origin=_ORIGIN, text="closed"))
    await works.started("youtube", WorkStarted(work="v", origin=Origin("owner", "t1", "worker")))
    assert await works.of_thread("owner", "t1") == []


async def test_a_server_that_stops_leaves_its_work_stopped_and_not_anothers():
    works = Works(InMemoryStore())
    for server in ("youtube", "convert"):
        await works.started(server, WorkStarted(work="1", origin=_ORIGIN))
    await works.interrupted("youtube")
    assert {w.server: w.status for w in await works.of_thread("owner", "t1")} == {
        "youtube": "stopped",
        "convert": "running",
    }
    await works.interrupted()
    assert {w.status for w in await works.of_thread("owner", "t1")} == {"stopped"}


async def test_only_the_latest_ended_work_is_kept():
    works = Works(InMemoryStore())
    for i in range(KEPT_ENDED + 2):
        await works.started("youtube", WorkStarted(work=str(i), origin=_ORIGIN))
        await works.finished("youtube", WorkFinished(work=str(i), origin=_ORIGIN, text="ok"))
    names = [w.name for w in await works.of_thread("owner", "t1")]
    assert len(names) == KEPT_ENDED and names[0] == str(KEPT_ENDED + 1)


async def test_a_conversations_kinds_are_listed_together_and_others_arent(service):
    thread_id, other = await service.new_thread("owner"), await service.new_thread("owner")
    now = datetime.now(UTC).isoformat()
    for id, thread in (("a", thread_id), ("b", other)):
        subagent = BackgroundSubagent(id, "owner", thread, "web", f"Look into {id}", "", [], now)
        subagent.status, subagent.result, subagent.ended_at = "done", "Found it.", now
        await records.save(service.store, subagent)
    await service.mcp.works.started("youtube", WorkStarted(work="v", origin=Origin("owner", thread_id, "web")))
    later = datetime.now(UTC) + timedelta(hours=1)
    await checks.schedule(service.store, "owner", thread_id, "web", later, "read the log", 1, "the memory test")
    listed = await service.background_work("owner", thread_id)
    assert [(i.kind, i.status, i.title) for i in listed] == [
        ("plugin", "running", "v"),
        ("follow_up", "scheduled", "the memory test"),
        ("subagent", "done", "Look into a"),
    ]
    assert listed[0].by == "youtube" and listed[2].result == "Found it."


async def test_a_check_that_ran_stays_with_how_it_went(service, script):
    script.reply("Sure.")
    session = Session("owner", "web", await service.new_thread("owner"))
    await collect(service.send(session, "hi"))
    script.reply("All good.")
    seen = []
    async for _ in service.check_back(session, "read the log", 1, "the memory test"):
        seen = seen or await service.background_work("owner", session.thread_id)
    assert [(i.kind, i.status) for i in seen] == [("follow_up", "running")]
    [ran] = await service.background_work("owner", session.thread_id)
    assert (ran.status, ran.title, ran.result) == ("done", "the memory test", "") and ran.ended_at
    script.refuse(RuntimeError("no network"))
    await collect(service.check_back(session, "read the log", 2))
    failed = (await service.background_work("owner", session.thread_id))[0]
    assert (failed.status, failed.title) == ("failed", "") and "no network" in failed.result
    await service.delete_conversation("owner", session.thread_id)
    assert await checks.ran_in(service.store, "owner", session.thread_id) == []
