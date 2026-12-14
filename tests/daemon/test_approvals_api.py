import httpx
import pytest

from lo9i.core.approval_log.records import PLUGIN_INSTALL, Source
from lo9i.daemon.api import create_app
from lo9i.daemon.auth import trusted
from lo9i.daemon.runs import RunHub
from lo9i.protocol import CLIENT_HEADER


@pytest.fixture
async def http(service):
    transport = httpx.ASGITransport(app=trusted(create_app(service, RunHub())))
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1", headers={CLIENT_HEADER: "t"}) as h:
        yield h


async def _asked(service) -> None:
    log = service._storage.approvals
    await log.asked("i1", {"tool": "bash", "command": "rm -rf build", "reason": "recursive delete"}, "owner:abc")
    await log.asked("i2", {"tool": "the plugin repository x"}, "", source=Source(PLUGIN_INSTALL, "phone", "phone"))
    await log.answered("i2", {"approved": False, "reason": "no"}, "telegram")


async def test_lists_approvals_newest_first_with_their_source_and_answer(service, http):
    await _asked(service)
    response = await http.get("/approvals")
    assert response.status_code == 200
    first, second = response.json()
    assert first["id"] == "i2" and first["status"] == "denied" and first["responded_on"] == "telegram"
    assert first["source"] == {"kind": "plugin_install", "id": "phone", "title": "phone", "thread_id": ""}
    assert second["source"]["kind"] == "conversation" and second["source"]["thread_id"] == "owner:abc"
    assert second["command"] == "rm -rf build" and second["reason"] == "recursive delete"


async def test_keeps_a_status_and_a_limit(service, http):
    await _asked(service)
    assert [a["id"] for a in (await http.get("/approvals", params={"status": "pending"})).json()] == ["i1"]
    assert len((await http.get("/approvals", params={"limit": 1})).json()) == 1
    assert (await http.get("/approvals", params={"status": "maybe"})).status_code == 422


async def test_an_approval_publishes_an_event_for_the_apps(service):
    await service._storage.approvals.asked("i1", {"tool": "bash"}, "")
    assert any(e.kind == "approvals" and e.data["id"] == "i1" for e in service.bus._history)
