"""Pasting the files and folders on the Mac's clipboard (core/clipboard.py) into a folder the panel shows, as Finder's
Paste does: each copied there whole, a name already taken getting " copy" before its extension, then " copy 2" and so
on, so nothing there is overwritten. The folder is the one asked for, or the one holding the file asked for, read as
the other routes read a path (paths.shown); what's pasted may come from anywhere, as the user copied it."""

import asyncio
import os
import shutil
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

from lo9i.core.handed_folder import paths
from lo9i.core.handed_folder.paths import HandedFolderError
from lo9i.core.i18n import said

# The full paths of the files and folders on the clipboard (core/clipboard.files).
Reader = Callable[[], Awaitable[list[str]]]


@dataclass(frozen=True)
class Pasted:
    # Relative to the folder shown, in the clipboard's order; none when the clipboard held no files.
    paths: list[str]
    # Where they went, relative to the folder shown; "" for the folder itself.
    folder: str


async def paste(root: Path, path: str, reader: Reader) -> Pasted:
    """Copies the clipboard's files into `path` (relative to `root`; "" for itself), or into the folder holding it when
    it's a file. Raises OutsideFolderError for a path outside the folder or one the panel doesn't show,
    MissingPathError for one that isn't there, HandedFolderError for a file that can't be copied, and what `reader`
    raises."""
    where = paths.normal(path)
    target = await paths.shown(root, where)
    folder = where if await asyncio.to_thread(target.is_dir) else _parent(where)
    sources = await reader()
    copied = [await _copy(Path(source), root / folder) for source in sources]
    return Pasted([f"{folder}/{name}" if folder else name for name in copied], folder)


def _parent(path: str) -> str:
    return path.rpartition("/")[0]


async def _copy(source: Path, into: Path) -> str:
    """Copies `source` into the folder `into` under a name not taken there; the name it got."""
    return await asyncio.to_thread(_copied, source, into)


def _copied(source: Path, into: Path) -> str:
    if not os.path.lexists(source):
        raise HandedFolderError(said("{path} isn't there any more.", path=str(source)))
    folder = source.is_dir() and not source.is_symlink()
    if folder and into.resolve().is_relative_to(source.resolve()):
        raise HandedFolderError(said("{name} can't be pasted inside itself.", name=source.name))
    name = free_name(into, source.name)
    try:
        if folder:
            shutil.copytree(source, into / name, symlinks=True)
        else:
            shutil.copy2(source, into / name, follow_symlinks=False)
    except OSError as e:
        raise HandedFolderError(said("Couldn't paste {name}: {error}", name=source.name, error=e.strerror or e)) from e
    return name


def free_name(folder: Path, name: str) -> str:
    """`name`, or Finder's name for a copy when it's taken in `folder`: "notes copy.md", then "notes copy 2.md"."""
    if not os.path.lexists(folder / name):
        return name
    stem, suffix = _split(name)
    for number in range(1, 10_000):
        candidate = f"{stem} copy{'' if number == 1 else f' {number}'}{suffix}"
        if not os.path.lexists(folder / candidate):
            return candidate
    raise HandedFolderError(said("{name} has too many copies there already.", name=name))


def _split(name: str) -> tuple[str, str]:
    """The name and its extension, as Finder splits them: a name starting with a dot has none of it as one."""
    stem, dot, extension = name.rpartition(".")
    return (stem, f".{extension}") if dot and stem else (name, "")
