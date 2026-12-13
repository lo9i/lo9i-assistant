import asyncio

from lo9i.core.events import Done, TextDelta
from lo9i.daemon.runs import RunHub


async def _events():
    for word in ["a", "b"]:
        await asyncio.sleep(0)
        yield TextDelta(word)
    yield Done()


async def test_follow_replays_from_an_id_and_ends():
    hub = RunHub()
    run = hub.start("t", _events())
    everything = [(i, e) async for i, e in hub.follow(run, 0)]
    assert [e["type"] if e else None for _, e in everything] == ["TextDelta", "TextDelta", "Done", None]
    from_two = [(i, e) async for i, e in hub.follow(run, 2)]
    assert [i for i, _ in from_two] == [3, 4] and from_two[-1][1] is None


async def test_a_failing_run_reports_an_error():
    async def broken():
        yield TextDelta("x")
        raise RuntimeError("boom")

    hub = RunHub()
    run = hub.start("t", broken())
    events = [e async for _, e in hub.follow(run, 0) if e]
    assert events[-1] == {"type": "Error", "message": "RuntimeError: boom", "over_budget": False, "failed": ""}


async def test_starting_a_run_is_announced_on_the_bus():
    from lo9i.core.bus import EventBus

    bus = EventBus()
    run = RunHub(bus).start("t1", _events(), channel="web", client_id="tab-1", text="hi")
    event = await anext(bus.subscribe())
    assert event.kind == "run" and event.data == {
        "run_id": run.id,
        "thread_id": "t1",
        "channel": "web",
        "client_id": "tab-1",
        "text": "hi",
        "notice": "",
        "brief": "",
        "held": "",
        "resent": False,
        "carried": "",
    }


async def test_finishing_a_run_is_announced_with_an_excerpt():
    from lo9i.core.bus import EventBus

    bus = EventBus()
    run = RunHub(bus).start("t1", _events(), channel="cli")
    events = bus.subscribe()
    kinds = [await anext(events), await anext(events)]
    assert kinds[1].kind == "run_finished"
    assert kinds[1].data == {
        "run_id": run.id,
        "thread_id": "t1",
        "channel": "cli",
        "status": "ok",
        "reply": "ab",
        "opening": "ab",
        "waiting": False,
    }


async def test_a_run_that_waits_for_the_user_is_announced_as_waiting():
    from lo9i.core.bus import EventBus
    from lo9i.core.events import ApprovalRequired

    async def asking():
        yield TextDelta("May I?")
        yield ApprovalRequired("i1", {"tool": "bash"})

    bus = EventBus()
    RunHub(bus).start("t1", asking(), channel="web")
    events = bus.subscribe()
    told, finished = [await anext(events) for _ in range(3)][1:]
    # What it asks is told as it's asked, then the run's end.
    assert told.kind == "asking" and told.data["chat_only"] is False
    assert (told.data["thread_id"], told.data["interrupt_id"], told.data["request"]) == ("t1", "i1", {"tool": "bash"})
    assert (finished.data["waiting"], finished.data["opening"]) == (True, "May I?")


async def test_a_cancelled_run_is_announced_as_cancelled():
    from lo9i.core.bus import EventBus
    from lo9i.core.events import Cancelled

    async def stopped():
        yield TextDelta("a")
        yield Cancelled()

    bus = EventBus()
    RunHub(bus).start("t1", stopped(), channel="cli")
    events = bus.subscribe()
    finished = [await anext(events), await anext(events)][1]
    assert finished.kind == "run_finished" and finished.data["status"] == "cancelled"


async def test_only_runs_in_progress_are_listed_as_running():
    hub = RunHub()
    release = asyncio.Event()

    async def waiting():
        await release.wait()
        yield Done()

    done, waits = hub.start("t1", _events()), hub.start("t2", waiting())
    [_ async for _ in hub.follow(done, 0)]
    assert hub.running() == [waits]
    release.set()
    [_ async for _ in hub.follow(waits, 0)]
    assert hub.running() == []


async def test_runs_in_progress_are_listed_per_conversation_with_how_they_were_announced():
    hub = RunHub()
    release = asyncio.Event()

    async def waiting():
        await release.wait()
        yield Done()

    here = hub.start("t1", waiting(), channel="telegram", client_id="", text="hi", notice="")
    elsewhere = hub.start("t2", waiting())
    assert hub.running("t1") == [here] and hub.running() == [here, elsewhere]
    assert (here.channel, here.text) == ("telegram", "hi")
    release.set()
