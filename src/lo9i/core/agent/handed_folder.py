"""The folder a conversation is handed to, for the apps' folder panel (core/handed_folder/): what's inside it, what
git says was deleted there among it, a file's text, what git says changed and a changed file's diff, read only while
the conversation is with an agent and only inside its folder. A conversation that isn't shows the user's home folder
instead, read the same way, without its changes, and a plugin's page any folder of the user's. What the user changes
there is a text file they edit and, only once they turned that on in Settings (deleting_setting.py), a file they delete,
to the system's trash."""

import asyncio
from pathlib import Path

from lo9i.core.agent.base import ServiceBase
from lo9i.core.clipboard import ClipboardError
from lo9i.core.conversation import handoffs
from lo9i.core.handed_folder import deleting_setting, paths
from lo9i.core.handed_folder.changes import FileChange, FolderChanges
from lo9i.core.handed_folder.contents import FolderContents, FolderEntry
from lo9i.core.handed_folder.diff import FileDiff
from lo9i.core.handed_folder.panel import PanelFolder
from lo9i.core.handed_folder.pasting import Pasted
from lo9i.core.handed_folder.paths import HandedFolderError, MissingPathError, OutsideFolderError
from lo9i.core.handed_folder.preview import FilePreview
from lo9i.core.handed_folder.saving import ChangedFileError, SavedFile
from lo9i.core.handed_folder.tree import FolderRefresh, ListedFolder
from lo9i.core.i18n import said

__all__ = [
    "ChangedFileError",
    "ClipboardError",
    "DeletingOffError",
    "FileChange",
    "FileDiff",
    "FilePreview",
    "FolderChanges",
    "FolderContents",
    "FolderEntry",
    "FolderRefresh",
    "HandedFolderError",
    "HandedFolderMixin",
    "ListedFolder",
    "MissingPathError",
    "NotHandedError",
    "OutsideFolderError",
    "PanelFolder",
    "Pasted",
    "SavedFile",
]


class NotHandedError(HandedFolderError):
    pass


class DeletingOffError(HandedFolderError):
    """Deleting files from the panel is turned off in Settings."""


class HandedFolderMixin(ServiceBase):
    async def handed_folder(self, user_id: str, thread_id: str) -> PanelFolder:
        """The folder the conversation is handed to. Raises NotHandedError when it isn't with an agent, or
        MissingPathError for a folder gone."""
        handoff = await handoffs.current(self._storage.store, user_id, thread_id)
        if handoff is None:
            raise NotHandedError(said("This conversation isn't handed to an agent."))
        return PanelFolder(await asyncio.to_thread(paths.root, handoff.folder))

    async def home_folder(self) -> PanelFolder:
        """The user's home folder, without what git says changed."""
        root = await asyncio.to_thread(lambda: paths.root(str(Path.home())))
        return PanelFolder(root, has_changes=False)

    async def owned_folder(self, folder: str) -> PanelFolder:
        """A folder a plugin's page asks to show, by its full path. Raises as paths.owned_root."""
        return PanelFolder(await asyncio.to_thread(paths.owned_root, folder))

    async def delete_shown_file(self, folder: PanelFolder, path: str) -> None:
        """Moves a file of `folder` to the trash, as deleting.delete. Raises DeletingOffError while it's turned off."""
        if not await self.folder_deleting():
            raise DeletingOffError(said("Deleting files from the folder panel is turned off in Settings → General."))
        await folder.delete(path)

    async def folder_deleting(self) -> bool:
        """Whether the panel may delete files; off until the user turns it on."""
        return await deleting_setting.allowed(self._storage.store)

    async def set_folder_deleting(self, enabled: bool) -> bool:
        await deleting_setting.allow(self._storage.store, enabled)
        return enabled
