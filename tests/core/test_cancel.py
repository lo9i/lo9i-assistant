"""Cancelling a run: the graph stops, a running command is killed, and the conversation can go on."""

import asyncio
import os

from langchain_core.messages import ToolMessage

from lo9i.core.events import Cancelled
from tests.conftest import collect, written


async def _gone(pid: int) -> bool:
    for _ in range(200):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        await asyncio.sleep(0.05)
    return False


async def test_cancel_kills_a_running_command_and_answers_its_call(service, script, tmp_path):
    script.call("bash", purpose="For the test.", command="sleep 30 & echo $! > pid; wait").reply("fine")
    session = await service.session("owner", "cli")
    run = asyncio.create_task(collect(service.send(session, "wait a bit")))
    sleeper = int(await written(tmp_path / "workspace" / "pid"))
    assert await service.cancel(session.thread_id)
    events = await asyncio.wait_for(run, 10)
    assert isinstance(events[-1], Cancelled) and await _gone(sleeper)
    assert not await service.cancel(session.thread_id)
    await collect(service.send(session, "and now?"))
    results = [m for m in script.requests[-1] if isinstance(m, ToolMessage)]
    assert results[-1].text == "[cancelled by the user before it finished]"


async def test_every_run_in_progress_is_cancelled_at_once_so_a_restart_waiting_for_them_goes_ahead(
    service, script, tmp_path
):
    script.call("bash", purpose="For the test.", command="echo started > mark; sleep 30")
    session = await service.session("owner", "cli")
    run = asyncio.create_task(collect(service.send(session, "wait")))
    await written(tmp_path / "workspace" / "mark")
    assert service.runs_in_progress() == 1
    assert service.cancel_runs() == 1
    assert isinstance((await asyncio.wait_for(run, 10))[-1], Cancelled)
    await asyncio.wait_for(service.until_no_runs(), 1)
    assert service.cancel_runs() == 0


async def test_no_runs_means_a_cancelled_runs_cleanup_is_done_so_the_service_can_close_after(service, script, tmp_path):
    script.call("bash", purpose="For the test.", command="echo started > mark; sleep 30")
    session = await service.session("owner", "cli")
    run = asyncio.create_task(collect(service.send(session, "wait")))
    await written(tmp_path / "workspace" / "mark")
    service.cancel_runs()
    await asyncio.wait_for(service.until_no_runs(), 10)
    # Read before the run's reader ends: what "End now" closes the service on.
    state = await service._graph.aget_state({"configurable": {"thread_id": session.thread_id}})
    results = [m for m in state.values["messages"] if isinstance(m, ToolMessage)]
    assert results[-1].text == "[cancelled by the user before it finished]"
    assert service.runs_in_progress() == 0
    await asyncio.wait_for(run, 10)
