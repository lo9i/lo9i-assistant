"""A folder as the panel shows it, whichever it is: the one a conversation is handed to, the home folder, or one a
plugin's page opens. What can be read and done in it is the same in all of them; every path is relative to it."""

from dataclasses import dataclass
from pathlib import Path

from lo9i.core import clipboard
from lo9i.core.handed_folder import changes, contents, deleting, diff, pasting, preview, saving, tree
from lo9i.core.handed_folder import clipboard as handed_clipboard
from lo9i.core.handed_folder.changes import FolderChanges
from lo9i.core.handed_folder.contents import FolderContents
from lo9i.core.handed_folder.diff import FileDiff
from lo9i.core.handed_folder.pasting import Pasted
from lo9i.core.handed_folder.preview import FilePreview
from lo9i.core.handed_folder.saving import SavedFile
from lo9i.core.handed_folder.tree import FolderRefresh


@dataclass(frozen=True)
class PanelFolder:
    """Every call raises HandedFolderError's as the module it goes to says."""

    # Its links followed (paths.root).
    root: Path
    # Whether it's shown with what git says changed; the home folder isn't.
    has_changes: bool = True

    async def contents(self, path: str, hidden: bool = False) -> FolderContents:
        """The files and folders in `path` ("" for the folder itself), with those git says were deleted there; hidden
        ones (named with a dot) only when `hidden`."""
        if self.has_changes:
            return await tree.listed(self.root, path, hidden)
        return await contents.contents(self.root, path, hidden)

    async def refresh(self, folders: list[str], hidden: bool = False) -> FolderRefresh:
        """The open `folders` of the panel's tree as `contents` reads each (one that can't be read says why) and what
        git says changed, git asked once."""
        return await tree.refreshed(self.root, folders, hidden)

    async def changes(self) -> FolderChanges:
        return await changes.changes(self.root)

    async def diff(self, path: str) -> FileDiff:
        return await diff.diff(self.root, path)

    async def file(self, path: str) -> FilePreview:
        return await preview.preview(self.root, path)

    async def save(self, path: str, text: str, version: str) -> SavedFile:
        return await saving.save(self.root, path, text, version)

    async def delete(self, path: str) -> None:
        await deleting.delete(self.root, path)

    async def copy(self, path: str) -> None:
        """Puts a file or folder of it on the Mac's clipboard, as Finder's Copy does. Raises ClipboardError when it
        can't."""
        await handed_clipboard.copy(self.root, path, clipboard.copy_file)

    async def paste(self, path: str) -> Pasted:
        """Copies the files on the Mac's clipboard into `path`, or the folder holding it, as Finder's Paste does. Raises
        ClipboardError when it can't be read."""
        return await pasting.paste(self.root, path, clipboard.files)
