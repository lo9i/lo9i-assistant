"""The handed folder's tree, one folder at a time as the panel opens it: folders first, then files, by name, without
what the panel never shows (paths.ALWAYS_HIDDEN, what git ignores, links that lead outside the folder), and hidden
files and folders (named with a dot) unless asked for."""

import asyncio
import os
from dataclasses import dataclass
from pathlib import Path

from lo9i.core.handed_folder import git, paths
from lo9i.core.handed_folder.paths import HandedFolderError, MissingPathError
from lo9i.core.i18n import said

# A folder with more inside lists the first ones and says it was cut.
MAX_ENTRIES = 1000


@dataclass(frozen=True)
class FolderEntry:
    name: str
    # Relative to the handed folder.
    path: str
    folder: bool
    # In bytes; 0 for a folder.
    size: int
    # Not on disk any more: git says it was deleted (tree.py), or everything in this folder was.
    deleted: bool = False


@dataclass(frozen=True)
class FolderContents:
    # Relative to the handed folder; "" for the folder itself.
    path: str
    entries: list[FolderEntry]
    # Only the first MAX_ENTRIES are listed.
    truncated: bool = False
    # The shown folder's full path, its links followed, which `path` and the entries' paths are relative to: the apps
    # copy an entry's full path from it.
    root: str = ""


async def contents(root: Path, path: str, hidden: bool = False) -> FolderContents:
    """Hidden entries (named with a dot) only when `hidden`. Raises OutsideFolderError for a path outside `root` or
    one the panel doesn't show, MissingPathError for one that isn't a folder there, HandedFolderError for one that
    can't be read."""
    where = paths.normal(path)
    target = await paths.shown(root, where)
    found = await asyncio.to_thread(_entries, root, target, where, hidden)
    ignored = await git.ignored(root, [e.path for e in found])
    kept = [e for e in found if e.path not in ignored]
    return FolderContents(where, kept[:MAX_ENTRIES], len(kept) > MAX_ENTRIES, str(root))


def _entries(root: Path, target: Path, path: str, hidden: bool) -> list[FolderEntry]:
    if not target.is_dir():
        raise MissingPathError(said("{path} isn't a folder.", path=path or "."))
    try:
        with os.scandir(target) as found:
            entries = [
                e
                for e in (_entry(root, path, item) for item in found if hidden or not paths.is_hidden(item.name))
                if e is not None
            ]
    except OSError as e:
        raise HandedFolderError(said("Can't read {path}: {error}", path=path or ".", error=e.strerror or e)) from e
    return sorted(entries, key=lambda e: (not e.folder, e.name.lower()))


def _entry(root: Path, path: str, item: os.DirEntry[str]) -> FolderEntry | None:
    """None for what the tree leaves out, or a name that isn't text the apps can be sent."""
    if item.name in paths.ALWAYS_HIDDEN or not paths.sendable(item.name):
        return None
    try:
        if item.is_symlink() and not Path(item.path).resolve().is_relative_to(root):
            return None
        folder = item.is_dir()
        size = 0 if folder else item.stat().st_size
    except OSError:
        return None
    return FolderEntry(item.name, f"{path}/{item.name}" if path else item.name, folder, size)
