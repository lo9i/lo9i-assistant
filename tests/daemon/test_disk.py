"""The dry run of a cleaning (GET /system/disk/clean): the same list the cleaning removes, nothing removed by it."""

from pathlib import Path

import httpx
import pytest

from lo9i.client.daemon_client import DaemonClient
from lo9i.core.agent import UnknownCategoryError
from lo9i.core.config import settings
from lo9i.daemon.api import create_app
from lo9i.daemon.auth import trusted
from lo9i.daemon.runs import RunHub
from lo9i.protocol import CLIENT_HEADER


def _old_log(name: str, size: int):
    path = Path(settings.logs_dir) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    return path


@pytest.fixture
async def client(service):
    transport = httpx.ASGITransport(app=trusted(create_app(service, RunHub())))
    async with httpx.AsyncClient(
        transport=transport, base_url="http://127.0.0.1", headers={CLIENT_HEADER: "t"}
    ) as http:
        yield DaemonClient(http)


async def test_the_dry_run_lists_what_cleaning_then_removes(client):
    first, second = _old_log("daemon.log.1", 50_000), _old_log("errors.log.1", 5_000)
    plan = await client.disk.plan(["logs"])
    assert {i.path for i in plan.items} == {str(first), str(second)} and not plan.waiting
    assert first.exists() and second.exists()
    later = _old_log("daemon.log.2", 5_000)
    done = await client.disk.clean(["logs"], [i.path for i in plan.items])
    assert done.removed == plan.items and not done.failed
    assert not first.exists() and not second.exists() and later.exists()


async def test_the_dry_run_says_the_database_waits_for_replies(client, service, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(service, "_open_runs", 1)
    plan = await client.disk.plan(["database"])
    assert not plan.items and [w.path for w in plan.waiting] == [str(settings.database_path)]


async def test_the_dry_run_refuses_an_unknown_category(client):
    with pytest.raises(UnknownCategoryError):
        await client.disk.plan(["nope"])
