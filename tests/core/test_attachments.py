"""A tool result's files the model can't read (an email's spreadsheet) are named with where they're
saved, for bash, instead of failing the model call. Images in tool results: test_uploads.py."""

from typing import Any, cast

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from lo9i.core.agent import AssistantService
from lo9i.core.attachments import Attachment, hydrate, reference
from lo9i.core.config import settings
from tests.conftest import collect


@pytest.mark.parametrize("images_in_tool_results", [True, False])
def test_a_file_the_model_cant_read_is_named_with_its_path(images_in_tool_results):
    sheet = reference(Attachment("budget.xlsx", "application/vnd.ms-excel", b"cells"))
    calls = AIMessage("", tool_calls=[{"name": "read_email", "args": {}, "id": "a"}])
    result = ToolMessage("Mail text", tool_call_id="a", name="read_email", artifact=[sheet])
    hydrated = hydrate([calls, result], images_in_tool_results)
    texts = [b.get("text", "") for m in hydrated[1:] for b in cast(list[dict[str, Any]], m.content)]
    assert any("budget.xlsx (application/vnd.ms-excel) saved at" in t and "open it with bash" in t for t in texts)


@pytest.mark.usefixtures("digests", "summaries", "titles")
@pytest.mark.parametrize(("provider", "sent"), [("anthropic", True), ("copilot", False)])
async def test_a_conversation_sends_pdfs_only_to_providers_that_take_them(provider, sent, script, monkeypatch):
    monkeypatch.setattr(settings, "provider", provider)
    pdf = Attachment("trip.pdf", "application/pdf", b"%PDF-1.7")
    async with AssistantService.open() as service:
        await collect(service.send(await service.session("u", "cli"), "read it", [pdf]))
    content = cast(list[dict[str, Any]], script.requests[0][-1].content)
    assert any(b["type"] == "file" for b in content) is sent
    assert any("open it with bash" in b.get("text", "") for b in content) is not sent
