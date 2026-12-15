from urllib.parse import quote

from lo9i.client.daemon_client.transport import Transport
from lo9i.core.agent import (
    ClipboardError,
    DeletingOffError,
    FileChange,
    FileDiff,
    FilePreview,
    FolderChanges,
    FolderContents,
    FolderEntry,
    FolderRefresh,
    HandedFolderError,
    ListedFolder,
    MissingPathError,
    Pasted,
)

_ERRORS = {400: HandedFolderError, 403: DeletingOffError, 404: MissingPathError}


class ShownFolder:
    """A folder as the folder panel shows it: the one a conversation is handed to, or the home folder beside one that
    isn't, which has no changes (`has_changes`). Paths are relative to it, "" for itself. Every call raises
    HandedFolderError for a path outside it or one it doesn't show, MissingPathError for one that isn't there or a
    conversation no longer handed to an agent."""

    def __init__(self, transport: Transport, base: str, has_changes: bool) -> None:
        self._transport = transport
        self._base = base
        self.has_changes = has_changes

    async def contents(self, path: str = "", hidden: bool = False) -> FolderContents:
        """Folders first, then files, by name; in the handed folder, those git says were deleted too. Hidden ones
        (named with a dot) only when `hidden`."""
        params = {"path": path, "hidden": hidden}
        return _contents(await self._transport.request("GET", self._base, params=params, errors=_ERRORS))

    async def file(self, path: str) -> FilePreview:
        """Its text to preview, its start for a big one; none for a file that isn't text."""
        return FilePreview(**await self._get("/file", path))

    async def refresh(self, folders: list[str], hidden: bool = False) -> FolderRefresh:
        """Each of `folders` as `contents` reads it, and what git says changed, git asked once: only the handed folder
        has them (`has_changes`). A folder that can't be read (gone since) says why in its `error`."""
        params = {"path": folders, "hidden": hidden}
        found = await self._transport.request("GET", f"{self._base}/refresh", params=params, errors=_ERRORS)
        listed = [_listed(folder) for folder in found["folders"]]
        return FolderRefresh(listed, _changes(found["changes"]))

    async def diff(self, path: str) -> FileDiff:
        """What changed in a file git lists as changed."""
        return FileDiff(**await self._get("/diff", path))

    async def copy_to_clipboard(self, path: str) -> None:
        """Puts a file or folder ("" for the folder itself) on the Mac's clipboard, as Finder's Copy does. Raises
        ClipboardError when it can't (not a Mac, nobody logged in to take it)."""
        errors = {**_ERRORS, 503: ClipboardError}
        await self._transport.request("POST", f"{self._base}/clipboard", params={"path": path}, errors=errors)

    async def paste(self, path: str) -> Pasted:
        """Copies the files on the Mac's clipboard into the folder at `path` ("" for itself), or the one holding the
        file there, as Finder's Paste does; none when it held no files. Raises ClipboardError when it can't be read."""
        errors = {**_ERRORS, 503: ClipboardError}
        found = await self._transport.request("POST", f"{self._base}/paste", params={"path": path}, errors=errors)
        return Pasted(found["paths"], found["folder"])

    async def delete(self, path: str) -> None:
        """Moves a file to the system's trash. Raises DeletingOffError while deleting is turned off."""
        await self._transport.request("DELETE", f"{self._base}/file", params={"path": path}, errors=_ERRORS)

    async def _get(self, route: str, path: str) -> dict:
        return await self._transport.request("GET", f"{self._base}{route}", params={"path": path}, errors=_ERRORS)


def _contents(found: dict) -> FolderContents:
    entries = [FolderEntry(**entry) for entry in found["entries"]]
    return FolderContents(found["path"], entries, found["truncated"], found.get("root", ""))


def _changes(found: dict) -> FolderChanges:
    listed = [FileChange(**change) for change in found["changes"]]
    return FolderChanges(found["repository"], listed, found["truncated"])


def _listed(found: dict) -> ListedFolder:
    contents = found.get("contents")
    return ListedFolder(found["path"], _contents(contents) if contents else None, found.get("error", ""))


class FoldersApi:
    """The folder panel's folders, and whether it may delete their files (Settings → General, off at first)."""

    def __init__(self, transport: Transport) -> None:
        self._transport = transport

    def handed(self, thread_id: str) -> ShownFolder:
        """The folder the conversation is handed to."""
        return ShownFolder(self._transport, f"/conversations/{quote(thread_id, safe='')}/agent/folder", True)

    def home(self) -> ShownFolder:
        """The user's home folder, shown beside a conversation not handed to an agent."""
        return ShownFolder(self._transport, "/folders/home", False)

    async def deleting(self) -> bool:
        return (await self._transport.request("GET", "/settings/folder-deleting"))["enabled"]

    async def set_deleting(self, enabled: bool) -> bool:
        found = await self._transport.request("PUT", "/settings/folder-deleting", json={"enabled": enabled})
        return found["enabled"]
