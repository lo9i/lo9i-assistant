"""The handed folder's routes: read only while the conversation is with an agent, only inside its folder."""

import subprocess

import httpx
import pytest

from lo9i.client.daemon_client import DaemonClient
from lo9i.core import clipboard
from lo9i.core.agent import ClipboardError, DeletingOffError, HandedFolderError, MissingPathError, Session
from lo9i.daemon.api import create_app
from lo9i.daemon.auth import trusted
from lo9i.daemon.runs import RunHub
from lo9i.protocol import CLIENT_HEADER
from tests.core.test_handoffs import agent_plugin


@pytest.fixture
async def http(service):
    await service.add_mcp_server(agent_plugin())
    transport = httpx.ASGITransport(app=trusted(create_app(service, RunHub())))
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1", headers={CLIENT_HEADER: "t"}) as h:
        yield h


@pytest.fixture
def client(http) -> DaemonClient:
    """As the terminal app reads the folder panel."""
    return DaemonClient(http)


async def _handed(service, folder) -> str:
    session = Session("owner", "cli", await service.new_thread("owner"))
    await service.hand_conversation("owner", session.thread_id, "claude", str(folder))
    return session.thread_id


async def test_the_folder_is_listed_previewed_and_its_changes_read(http, service, tmp_path):
    (tmp_path / "project" / "src").mkdir(parents=True)
    (tmp_path / "project" / "src" / "a.py").write_text("x = 1\n")
    (tmp_path / "secret.txt").write_text("no")
    thread = await _handed(service, tmp_path / "project")
    base = f"/conversations/{thread}/agent/folder"

    listing = (await http.get(base)).json()
    assert [(e["name"], e["path"], e["folder"]) for e in listing["entries"]] == [("src", "src", True)]
    assert (await http.get(f"{base}/file", params={"path": "src/a.py"})).json()["text"] == "x = 1\n"
    assert (await http.get(f"{base}/changes")).json()["repository"] is False

    assert (await http.get(f"{base}/file", params={"path": "../secret.txt"})).status_code == 400
    assert (await http.get(base, params={"path": "/etc"})).status_code == 400
    assert (await http.get(f"{base}/file", params={"path": "gone.py"})).status_code == 404


async def test_a_conversation_not_handed_to_an_agent_has_no_folder(http, service):
    thread = await service.new_thread("owner")
    assert (await http.get(f"/conversations/{thread}/agent/folder")).status_code == 404


async def test_the_home_folder_is_listed_and_previewed_without_leaving_it(http, tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / "notes").mkdir(parents=True)
    (home / "notes" / "todo.md").write_text("milk\n")
    (home / "node_modules").mkdir()
    (tmp_path / "secret.txt").write_text("no")
    (home / "out").symlink_to(tmp_path / "secret.txt")
    monkeypatch.setenv("HOME", str(home))

    (home / ".config").mkdir()
    listing = (await http.get("/folders/home")).json()
    assert [(e["name"], e["folder"]) for e in listing["entries"]] == [("notes", True)]
    listing = (await http.get("/folders/home", params={"hidden": "true"})).json()
    assert [e["name"] for e in listing["entries"]] == [".config", "notes"]
    assert (await http.get("/folders/home/file", params={"path": "notes/todo.md"})).json()["text"] == "milk\n"

    assert (await http.get("/folders/home/file", params={"path": "../secret.txt"})).status_code == 400
    assert (await http.get("/folders/home/file", params={"path": "out"})).status_code == 400
    assert (await http.get("/folders/home", params={"path": "/etc"})).status_code == 400
    assert (await http.get("/folders/home", params={"path": "node_modules"})).status_code == 400
    assert (await http.get("/folders/home/file", params={"path": "gone.md"})).status_code == 404


async def test_a_file_is_saved_in_any_shown_folder_unless_it_changed_since_it_was_read(
    http, service, tmp_path, monkeypatch
):
    for name in ["project", "home", "other"]:
        (tmp_path / name).mkdir()
        (tmp_path / name / "a.md").write_text("one\n")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    handed = f"/conversations/{await _handed(service, tmp_path / 'project')}/agent/folder/file"
    at = {"folder": str(tmp_path / "other")}
    for url, params, where in [
        (handed, {}, "project"),
        ("/folders/home/file", {}, "home"),
        ("/folders/at/file", at, "other"),
    ]:
        params = {**params, "path": "a.md"}
        version = (await http.get(url, params=params)).json()["version"]
        saved = await http.put(url, params=params, json={"text": "two\n", "version": version})
        assert saved.status_code == 200 and (tmp_path / where / "a.md").read_text() == "two\n"
        again = await http.put(url, params=params, json={"text": "three\n", "version": version})
        assert again.status_code == 409 and "changed on disk" in again.json()["detail"]
        now = saved.json()["version"]
        assert (await http.put(url, params=params, json={"text": "3\n", "version": now})).status_code == 200
        outside = await http.put(url, params={**params, "path": "../x"}, json={"text": "", "version": ""})
        assert outside.status_code == 400


async def test_a_page_opens_a_folder_of_the_users_with_its_changes(http, tmp_path):
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "a.md").write_text("one\n")
    at = {"folder": str(tmp_path / "other")}
    refreshed = (await http.get("/folders/at/refresh", params={**at, "path": ""})).json()
    assert [e["name"] for e in refreshed["folders"][0]["contents"]["entries"]] == ["a.md"]
    assert refreshed["changes"]["repository"] is False
    assert (await http.get("/folders/at", params={"folder": "/"})).status_code == 400
    assert (await http.get("/folders/at", params={"folder": str(tmp_path / "gone")})).status_code == 404
    assert (await http.delete("/folders/at/file", params={**at, "path": "a.md"})).status_code == 403


async def test_a_file_of_either_folder_is_deleted_but_not_a_folder_or_outside_it(
    http, service, tmp_path, monkeypatch, trashed
):
    (tmp_path / "project" / "src").mkdir(parents=True)
    (tmp_path / "project" / "src" / "a.py").write_text("x = 1\n")
    (tmp_path / "home").mkdir()
    (tmp_path / "home" / "note.md").write_text("milk\n")
    (tmp_path / "secret.txt").write_text("no")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    handed = f"/conversations/{await _handed(service, tmp_path / 'project')}/agent/folder/file"
    assert (await http.put("/settings/folder-deleting", json={"enabled": True})).json() == {"enabled": True}

    assert (await http.delete(handed, params={"path": "src/a.py"})).status_code == 200
    assert (await http.delete("/folders/home/file", params={"path": "note.md"})).status_code == 200
    assert not (tmp_path / "project" / "src" / "a.py").exists() and not (tmp_path / "home" / "note.md").exists()
    assert {p.name for p in trashed.iterdir()} == {"a.py", "note.md"}  # in the trash, not gone for good

    assert (await http.delete(handed, params={"path": "src"})).status_code == 404
    assert (await http.delete("/folders/home/file", params={"path": "../secret.txt"})).status_code == 400
    assert (await http.delete("/folders/home/file", params={"path": "gone.md"})).status_code == 404
    assert (tmp_path / "project" / "src").is_dir() and (tmp_path / "secret.txt").exists()


async def test_deleting_is_refused_until_turned_on_and_again_once_turned_off(http, tmp_path, monkeypatch):
    (tmp_path / "note.md").write_text("milk\n")
    monkeypatch.setenv("HOME", str(tmp_path))
    assert (await http.get("/settings/folder-deleting")).json() == {"enabled": False}
    assert (await http.delete("/folders/home/file", params={"path": "note.md"})).status_code == 403

    await http.put("/settings/folder-deleting", json={"enabled": True})
    await http.put("/settings/folder-deleting", json={"enabled": False})
    assert (await http.get("/settings/folder-deleting")).json() == {"enabled": False}
    assert (await http.delete("/folders/home/file", params={"path": "note.md"})).status_code == 403
    assert (tmp_path / "note.md").exists()


def _git(where, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=where, check=True, capture_output=True
    )


async def test_the_client_reads_the_handed_folder_its_changes_and_diffs(client, service, tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "no-gitconfig"))
    project = tmp_path / "project"
    (project / "src").mkdir(parents=True)
    (project / "src" / "a.py").write_text("x = 1\n")
    (project / "README.md").write_text("# P\n")
    _git(project, "init", "-q")
    _git(project, "add", ".")
    _git(project, "commit", "-qm", "start")
    (project / "README.md").unlink()
    (project / "src" / "a.py").write_text("x = 2\n")
    folder = client.folders.handed(await _handed(service, project))

    listing = await folder.contents()
    assert [(e.name, e.deleted) for e in listing.entries] == [("src", False), ("README.md", True)]
    changed = (await folder.refresh([""])).changes
    assert sorted((c.path, c.status) for c in changed.changes) == [
        ("README.md", "deleted"),
        ("src/a.py", "modified"),
    ]
    shown = await folder.diff("src/a.py")
    assert shown.text is not None and "-x = 1" in shown.text and "+x = 2" in shown.text
    assert (await folder.file("src/a.py")).text == "x = 2\n"
    with pytest.raises(MissingPathError):
        await folder.diff("README")
    with pytest.raises(HandedFolderError):
        await folder.file("../secret.txt")


async def test_the_client_moves_a_file_to_the_trash_once_deleting_is_on(client, tmp_path, monkeypatch, trashed):
    (tmp_path / "home").mkdir()
    (tmp_path / "home" / "note.md").write_text("milk\n")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    home = client.folders.home()
    assert not home.has_changes and not await client.folders.deleting()
    with pytest.raises(DeletingOffError):
        await home.delete("note.md")
    assert await client.folders.set_deleting(True)
    await home.delete("note.md")
    assert not (tmp_path / "home" / "note.md").exists() and (trashed / "note.md").read_text() == "milk\n"


async def test_a_refresh_reads_the_open_folders_and_the_changes_together(http, client, service, tmp_path):
    (tmp_path / "project" / "src").mkdir(parents=True)
    (tmp_path / "project" / "src" / "a.py").write_text("x = 1\n")
    thread = await _handed(service, tmp_path / "project")
    base = f"/conversations/{thread}/agent/folder/refresh"
    found = (await http.get(base, params={"path": ["", "src", "gone"]})).json()
    assert [(f["path"], bool(f["contents"]), bool(f["error"])) for f in found["folders"]] == [
        ("", True, False),
        ("src", True, False),
        ("gone", False, True),
    ]
    assert found["changes"]["repository"] is False
    (tmp_path / "project" / ".cache").mkdir()
    found = (await http.get(base, params={"path": "", "hidden": "true"})).json()
    assert [e["name"] for e in found["folders"][0]["contents"]["entries"]] == [".cache", "src"]
    assert [e.name for e in (await client.folders.handed(thread).contents("", hidden=True)).entries] == [
        ".cache",
        "src",
    ]
    read = await client.folders.handed(thread).refresh(["", "src"])
    top = read.folders[0].contents
    assert top is not None and [e.name for e in top.entries] == ["src"]
    assert [f.path for f in read.folders] == ["", "src"] and read.folders[1].contents is not None
    assert [e.name for e in read.folders[1].contents.entries] == ["a.py"] and not read.changes.repository
    other = await service.new_thread("owner")
    assert (await http.get(f"/conversations/{other}/agent/folder/refresh", params={"path": ""})).status_code == 404


async def test_a_file_of_either_folder_goes_to_the_clipboard_by_its_full_path(
    http, client, service, tmp_path, monkeypatch
):
    copied: list[str] = []

    async def copy_file(path: str) -> None:
        if path.endswith("refused.md"):
            raise ClipboardError("Couldn't copy it to the clipboard: no.")
        copied.append(path)

    monkeypatch.setattr(clipboard, "copy_file", copy_file)
    (tmp_path / "project").mkdir()
    (tmp_path / "project" / "a.py").write_text("x")
    (tmp_path / "project" / "refused.md").write_text("x")
    thread = await _handed(service, tmp_path / "project")
    base = f"/conversations/{thread}/agent/folder/clipboard"
    assert (await http.post(base, params={"path": "a.py"})).status_code == 200
    assert (await http.post(base, params={"path": "../x"})).status_code == 400
    assert (await http.post(base, params={"path": "gone.py"})).status_code == 404
    assert (await http.post(base, params={"path": "refused.md"})).status_code == 503
    with pytest.raises(ClipboardError):
        await client.folders.handed(thread).copy_to_clipboard("refused.md")
    home = tmp_path / "home"
    (home / "notes").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    await client.folders.home().copy_to_clipboard("notes")
    assert copied == [str((tmp_path / "project" / "a.py").resolve()), str((home / "notes").resolve())]


async def test_the_clipboards_files_are_pasted_into_either_folder(http, client, service, tmp_path, monkeypatch):
    copied = tmp_path / "copied.md"
    copied.write_text("hi")
    on_clipboard: list[str] = [str(copied)]

    async def files() -> list[str]:
        return list(on_clipboard)

    monkeypatch.setattr(clipboard, "files", files)
    (tmp_path / "project" / "src").mkdir(parents=True)
    (tmp_path / "project" / "src" / "a.py").write_text("x")
    thread = await _handed(service, tmp_path / "project")
    base = f"/conversations/{thread}/agent/folder/paste"
    assert (await http.post(base, params={"path": "src/a.py"})).json() == {"paths": ["src/copied.md"], "folder": "src"}
    assert (await http.post(base, params={"path": "../x"})).status_code == 400
    pasted = await client.folders.handed(thread).paste("src")
    assert pasted.paths == ["src/copied copy.md"] and pasted.folder == "src"
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    on_clipboard.clear()
    assert (await client.folders.home().paste("")).paths == []
    assert not list(home.iterdir())
