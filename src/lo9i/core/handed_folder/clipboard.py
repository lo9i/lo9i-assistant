"""Copying a file or folder the panel shows to the Mac's clipboard, as Finder's Copy does (core/clipboard.py): only a
path the tree shows, inside the folder, read as the other routes read one (paths.shown); a link itself, not where it
leads, as Finder copies one."""

from collections.abc import Awaitable, Callable
from pathlib import Path

from lo9i.core.handed_folder import paths

# Puts the file or folder at a full path on the clipboard (core/clipboard.copy_file).
Copier = Callable[[str], Awaitable[None]]


async def copy(root: Path, path: str, copier: Copier) -> str:
    """Puts `path` (relative to `root`, "" for the folder itself) on the clipboard; returns the full path copied.
    Raises OutsideFolderError for a path outside the folder or one the panel doesn't show, MissingPathError for one
    that isn't there, and what `copier` raises."""
    where = paths.normal(path)
    await paths.shown(root, where)
    full = str(root / where) if where else str(root)
    await copier(full)
    return full
