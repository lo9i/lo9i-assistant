"""What a plugin's page holds, listed under it in the sidebar (core/mcp/page_items.py): the `items:` option, the order
by last use, an answer that can't be read, and which calls have it listed again."""

import asyncio
from dataclasses import replace
from typing import Any

import pytest
from langgraph.store.memory import InMemoryStore
from mcp.types import CallToolResult, TextContent

from lo9i.core.mcp import page_items, servers
from lo9i.core.mcp.page_items import PageItem, PageItems, PageItemsError
from lo9i.core.mcp.servers import McpServer, McpServerError

HOSTS = McpServer(name="hosts", command="hosts-mcp", page_items_tool="page_items", badge_tool="badge")


class _Calls:
    def __init__(self, answer: Any) -> None:
        self.answer = answer
        self.calls: list[tuple[str, str, dict[str, Any]]] = []

    async def started(self, name: str, timeout: float) -> str:
        return "connected"

    async def call(self, server: str, tool: str, arguments: dict[str, Any]) -> CallToolResult:
        self.calls.append((server, tool, arguments))
        if self.answer is None:
            await asyncio.sleep(1)
        if isinstance(self.answer, CallToolResult):
            return self.answer
        return CallToolResult(content=[], structured_content=self.answer)


async def _items(answer: Any, server: McpServer = HOSTS) -> list[PageItem]:
    store = InMemoryStore()
    await servers.save(store, server)
    return await PageItems(store, _Calls(answer)).of(server.name)


def _item(name: str, used_at: str | None = None, **more: str) -> dict[str, Any]:
    return {"id": name, "name": name, "path": f"open/{name}", "used_at": used_at} | more


def test_the_option_names_a_tool():
    assert page_items.parse(None) == ""
    assert page_items.parse(" page_items ") == "page_items"
    for wrong in ("", {"tool": "x"}, True):
        with pytest.raises(ValueError):
            page_items.parse(wrong)


def test_the_agent_never_gets_the_tool_and_the_apps_dont_list_it():
    assert not HOSTS.selects("page_items") and HOSTS.selects("run_command")
    assert HOSTS.only_lo9i_calls("page_items")


def test_using_the_plugin_has_it_listed_again_and_listing_it_never_does():
    assert page_items.relists_after(HOSTS, "run_command")
    assert not page_items.relists_after(HOSTS, "page_items") and not page_items.relists_after(HOSTS, "badge")
    # A coding task starting in a project's folder is work on it.
    projects = replace(HOSTS, task_environment_tool="task_environment")
    assert page_items.relists_after(projects, "task_environment")
    assert not page_items.relists_after(McpServer(name="notes", command="x"), "add_note")


async def test_the_last_used_come_first_and_those_never_used_after_in_the_plugins_order():
    found = await _items(
        {
            "items": [
                _item("web"),
                _item("nas", "2026-11-04T10:00:00+00:00"),
                _item("db"),
                # Later, though its text sorts before.
                _item("pi", "2026-11-04T08:00:00-03:00", about=" me@pi.local "),
            ]
        }
    )
    assert [i.name for i in found] == ["pi", "nas", "web", "db"]
    assert found[0] == PageItem("pi", "pi", "open/pi", "me@pi.local")


async def test_a_plugin_that_is_off_or_lists_none_isnt_asked():
    assert await _items({"items": [_item("pi")]}, replace(HOSTS, enabled=False)) == []
    assert await _items({"items": [_item("pi")]}, replace(HOSTS, page_items_tool="")) == []
    with pytest.raises(McpServerError):
        await PageItems(InMemoryStore(), _Calls({})).of("gone")


@pytest.mark.parametrize(
    "answer",
    [
        CallToolResult(content=[TextContent(type="text", text="locked")], is_error=True),
        CallToolResult(content=[TextContent(type="text", text="not json")]),
        {"items": [_item("pi") | {"path": "../expenses"}]},
        {"items": [_item("pi") | {"path": "?host=pi"}]},
        {"items": [_item("pi", "2026-11-04T10:00:00")]},
        None,
    ],
)
async def test_an_answer_that_cant_be_used_is_an_error_so_the_apps_keep_the_list(answer, monkeypatch):
    monkeypatch.setattr(page_items, "ANSWER_SECONDS", 0.05)
    with pytest.raises(PageItemsError):
        await _items(answer)
