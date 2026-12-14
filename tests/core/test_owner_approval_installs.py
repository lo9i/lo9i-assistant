"""A paired device installing from a repository: the owner approves what runs code on this computer (a local server, a
skill with scripts) before anything is copied in; what runs nothing installs as before."""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from lo9i.core.mcp import servers
from lo9i.core.mcp.owner_approval import NotApprovedError
from tests.core.test_repositories import HELLO, URL, repo  # noqa: F401 (a fixture, used by `remote`)


@pytest.fixture
def remote(repo: Path) -> Path:  # noqa: F811
    return repo


class _Owner:
    def __init__(self, service, approved: bool) -> None:
        self._service, self._approved = service, approved
        self.asked: list[dict[str, Any]] = []

    async def forward(self, interrupt_id: str, title: str, request: dict[str, Any]) -> None:
        self.asked.append(request)
        self._service.approvals.answer(interrupt_id, {"approved": self._approved})


async def _installed(service) -> list[str]:
    return [s.name for s in await servers.load_all(service._storage.store)]


async def test_a_local_server_a_device_installs_waits_for_the_owner(service, remote):
    owner = _Owner(service, approved=False)
    service.approvals.register("telegram", owner)
    with pytest.raises(NotApprovedError):
        await service.install_from_repository(URL, ["expenses"], [HELLO], asked_by="Laptop")
    assert await _installed(service) == []
    assert (
        "hello:" in owner.asked[0]["command"] and "expenses: a skill with scripts/add.py" in owner.asked[0]["command"]
    )


async def test_what_the_owner_approves_installs(service, remote):
    service.approvals.register("telegram", _Owner(service, approved=True))
    await service.install_from_repository(URL, [], [HELLO], asked_by="Laptop")
    assert await _installed(service) == ["hello"]


async def test_what_runs_nothing_installs_without_asking(service, remote):
    installed = await service.install_from_repository(URL, ["news-digest"], [], asked_by="Laptop")
    assert [s.name for s in installed.skills] == ["news-digest"]


async def test_the_owner_on_this_computer_isnt_asked(service, remote):
    await service.install_from_repository(URL, [], [HELLO])
    assert await _installed(service) == ["hello"]


async def test_the_apps_hear_the_owner_is_asked(service, remote):
    service.approvals.register("telegram", _Owner(service, approved=True))
    after = service.bus.last_id
    await service.install_from_repository(URL, [], [HELLO], asked_by="Laptop")
    told = await _asking(service, after)
    assert told["thread_id"] == "" and told["device"] == "Laptop" and told["chat_only"] is True
    assert "hello:" in told["request"]["command"]


async def _asking(service, after: int) -> dict[str, Any]:
    async with asyncio.timeout(5):
        async for event in service.bus.subscribe(after):
            if event.kind == "asking":
                return event.data
    raise AssertionError("the bus stopped")


async def test_the_wait_for_the_owner_is_logged(service, remote, caplog):
    # The install request waits quietly for the owner's answer: the log says what it waits for, and how it ended.
    service.approvals.register("telegram", _Owner(service, approved=False))
    # The record of approvals logs it (core/approval_log/).
    caplog.set_level("INFO", logger="lo9i.core.approval_log")
    with pytest.raises(NotApprovedError):
        await service.install_from_repository(URL, [], [HELLO], asked_by="Laptop")
    await service._storage.approvals.until_written()
    said = [r.getMessage() for r in caplog.records]
    assert any(f"for plugins from {URL} from plugin_install The device Laptop" in m for m in said)
    assert any("forwarded to telegram" in m for m in said)
    assert any(m.endswith("denied on app.") for m in said)


async def test_each_plugin_asked_for_is_a_line_starting_with_its_name(service, remote):
    # The web app's install dialog finds the approval its install waits for by these lines (lib/installApproval.ts).
    service.approvals.register("telegram", _Owner(service, approved=True))
    after = service.bus.last_id
    await service.install_from_repository(URL, ["expenses"], [HELLO], asked_by="Laptop")
    lines = (await _asking(service, after))["request"]["command"].split("\n")
    assert sorted(line.split(":")[0] for line in lines) == ["expenses", "hello"]
