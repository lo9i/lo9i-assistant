"""The Files list: the files the user sent and the ones tool results brought, newest first, with the
conversation they're in."""

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from lo9i.core import uploads
from lo9i.core.agent import Session
from lo9i.core.agent.files import UploadedFile, _searched
from lo9i.core.attachments import TOOL_MEDIA_SENDER, Attachment, reference, tool_uploads, user_uploads
from lo9i.core.conversation import file_index
from lo9i.core.events import Dispatched
from tests.conftest import collect

NOTE = Attachment("notes.txt", "text/plain", b"buy milk")
PNG = Attachment("shot.png", "image/png", b"\x89PNG fake")


async def test_lists_the_files_sent_with_their_conversation(service):
    first = await service.session("owner", "cli")
    await collect(service.send(first, "read this", [NOTE]))
    second = await service.session("owner", "telegram")
    await collect(service.send(second, "look", [PNG]))
    files = await service.list_files("owner")
    assert {(f.name, f.media_type, f.size, f.thread_id, f.tool) for f in files} == {
        ("notes.txt", "text/plain", 8, first.thread_id, ""),
        ("shot.png", "image/png", 9, second.thread_id, ""),
    }
    assert all(f.conversation for f in files)


async def test_a_page_of_the_files_matching_a_search(service):
    session = await service.session("owner", "cli")
    await collect(service.send(session, "read this", [NOTE]))
    await collect(service.send(session, "look", [PNG]))
    newest_first = await service.list_files("owner")
    assert await service.files_page("owner", limit=1) == newest_first[:1]
    assert await service.files_page("owner", offset=1, limit=1) == newest_first[1:]
    assert [f.name for f in await service.files_page("owner", " IMAGE/ ")] == ["shot.png"]
    assert len(await service.files_page("owner", "you")) == 2


def test_a_search_finds_an_mcp_tools_file_by_its_server_and_tool():
    file = UploadedFile(
        "p", "/up/p", "chart.png", "image/png", 1, "2026-10-25T00:00:00+00:00", "t", "Sales", "mcp__charts__draw"
    )
    assert _searched(file) == "chart.png image/png charts: draw sales"


async def test_a_file_in_several_conversations_is_listed_once_with_the_latest(service, dispatch):
    inbox_session = await service.session("owner", "web")
    events = await collect(service.send(inbox_session, "read this", [NOTE]))
    sent_on = next(e for e in events if isinstance(e, Dispatched))
    where = Session("owner", "web", await service.new_thread("owner"))
    await collect(service.send_dispatched(where, sent_on.id))
    [listed] = await service.list_files("owner")
    assert (listed.name, listed.thread_id) == ("notes.txt", where.thread_id)
    assert listed.full_path == str(uploads.absolute(listed.path))


async def test_a_conversations_files_are_its_own_and_those_it_shares(service, dispatch):
    inbox_session = await service.session("owner", "web")
    events = await collect(service.send(inbox_session, "read this", [NOTE]))
    sent_on = next(e for e in events if isinstance(e, Dispatched))
    where = Session("owner", "web", await service.new_thread("owner"))
    assert await service.conversation_files("owner", where.thread_id) == []
    await collect(service.send_dispatched(where, sent_on.id))
    await collect(service.send(where, "and this", [PNG]))
    names = {f.name for f in await service.conversation_files("owner", where.thread_id)}
    assert names == {"notes.txt", "shot.png"}
    [shared] = await service.conversation_files("owner", inbox_session.thread_id)
    assert (shared.name, shared.thread_id) == ("notes.txt", inbox_session.thread_id)


async def test_an_anonymous_conversations_files_are_listed_only_for_it(service):
    session = Session("owner", "web", await service.new_anonymous_thread("owner"))
    await collect(service.send(session, "read this", [NOTE]))
    assert [f.name for f in await service.conversation_files("owner", session.thread_id)] == ["notes.txt"]
    assert await service.list_files("owner") == []


async def test_files_deleted_from_disk_are_left_out(service):
    session = await service.session("owner", "cli")
    await collect(service.send(session, "read this", [NOTE]))
    [listed] = await service.list_files("owner")
    uploads.absolute(listed.path).unlink()
    assert await service.list_files("owner") == []


def test_files_from_tool_results_arent_the_users():
    call = AIMessage("", tool_calls=[{"id": "t1", "name": "chart", "args": {}}])
    messages = [
        HumanMessage([reference(NOTE), {"type": "text", "text": "chart it"}]),
        call,
        ToolMessage("sales", tool_call_id="t1", name="chart", artifact=[reference(PNG)]),
        HumanMessage([reference(PNG)], name=TOOL_MEDIA_SENDER),
    ]
    assert [r["name"] for r in user_uploads(messages)] == ["notes.txt"]
    assert [(tool, r["name"]) for tool, r in tool_uploads(messages)] == [("chart", "shot.png")]


async def test_deleting_a_conversation_keeps_the_files_another_one_refers_to(service, dispatch):
    inbox_session = await service.session("owner", "web")
    events = await collect(service.send(inbox_session, "read this", [NOTE]))
    sent_on = next(e for e in events if isinstance(e, Dispatched))
    where = Session("owner", "web", await service.new_thread("owner"))
    await collect(service.send_dispatched(where, sent_on.id))
    [listed] = await service.list_files("owner")
    await service.delete_conversation("owner", where.thread_id)
    assert uploads.absolute(listed.path).is_file()
    [left] = await service.list_files("owner")
    assert (left.path, left.thread_id) == (listed.path, inbox_session.thread_id)
    await service.delete_conversation("owner", inbox_session.thread_id)
    assert not uploads.absolute(listed.path).exists()


async def test_pages_read_the_index_kept_when_runs_end_not_the_conversations(service, monkeypatch):
    session = await service.session("owner", "cli")
    await collect(service.send(session, "read this", [NOTE]))
    listed = [f.path for f in await service.list_files("owner")]

    async def unread(thread_id):
        raise AssertionError(f"read {thread_id}'s messages")

    monkeypatch.setattr(service, "_thread_messages", unread)
    assert [f.path for f in await service.files_page("owner", limit=10)] == listed


async def test_a_conversation_with_a_run_in_progress_is_read_from_its_messages(service):
    session = await service.session("owner", "cli")
    await collect(service.send(session, "read this", [NOTE]))
    await service.store.aput(("conversation_files", "owner"), session.thread_id, {"files": []})
    service._run_starts[session.thread_id] = 0
    assert [f.name for f in await service.list_files("owner")] == ["notes.txt"]


async def test_conversations_from_before_the_index_are_indexed_once(service):
    session = await service.session("owner", "cli")
    await collect(service.send(session, "read this", [NOTE]))
    await file_index.forget(service.store, "owner", session.thread_id)
    assert [f.name for f in await service.list_files("owner")] == ["notes.txt"]
    assert await service.fill_file_index("owner") == 1
    assert await service.fill_file_index("owner") == 0
    [indexed] = (await file_index.of_user(service.store, "owner"))[session.thread_id]
    assert (indexed.name, indexed.tool) == ("notes.txt", "")


async def test_a_deleted_conversations_files_leave_the_index(service):
    session = await service.session("owner", "cli")
    await collect(service.send(session, "read this", [NOTE]))
    await service.delete_conversation("owner", session.thread_id)
    assert session.thread_id not in await file_index.of_user(service.store, "owner")


async def test_counts_the_files_matching_a_search(service):
    session = await service.session("owner", "cli")
    await collect(service.send(session, "read this", [NOTE]))
    await collect(service.send(session, "look", [PNG]))
    assert await service.count_files("owner") == 2
    assert await service.count_files("owner", "image/") == 1
    assert await service.count_files("owner", "nothing like it") == 0


async def test_deletes_listed_files_from_disk_and_says_so(service):
    session = await service.session("owner", "cli")
    await collect(service.send(session, "read this", [NOTE]))
    await collect(service.send(session, "look", [PNG]))
    note, png = sorted(await service.list_files("owner"), key=lambda f: f.name)
    heard = service.bus.subscribe(service.bus.last_id)
    assert await service.delete_files("owner", [note.path, note.path]) == [note.path]
    assert not uploads.absolute(note.path).exists()
    assert not uploads.absolute(note.path).parent.exists()
    assert [f.path for f in await service.list_files("owner")] == [png.path]
    assert (await anext(heard)).kind == "files"


async def test_deletes_only_files_the_list_has(service, tmp_path):
    session = await service.session("owner", "cli")
    await collect(service.send(session, "read this", [NOTE]))
    stray = uploads.save("other.txt", b"not in a conversation")
    outside = tmp_path / "outside.txt"
    outside.write_text("keep")
    assert await service.delete_files("owner", [stray, "../outside.txt", str(outside), ""]) == []
    assert uploads.absolute(stray).is_file() and outside.is_file()
    assert len(await service.list_files("owner")) == 1


def test_a_path_leading_out_of_the_uploads_folder_isnt_within_it():
    assert uploads.within("abc/notes.txt")
    assert not uploads.within("../lo9i.db")
    assert not uploads.within("abc/../../lo9i.db")
    assert not uploads.within("")
