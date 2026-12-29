"""Paths as the apps give them: relative to the folder the panel shows (the handed folder, or the home folder), with
`/` between parts, "" for the folder itself. Whatever would reach outside it is refused (an absolute path, a `..`, a
link whose target is elsewhere), and so is what the panel doesn't show (`shown`)."""

import asyncio
import os
from pathlib import Path, PurePosixPath

from lo9i.core.handed_folder import git
from lo9i.core.i18n import said

# Never shown, whatever git says: a repository's insides, and folders of installed packages too big to browse.
ALWAYS_HIDDEN = frozenset({".git", "node_modules", ".venv"})


class HandedFolderError(Exception):
    """A path that can't be read; its message says why."""


class OutsideFolderError(HandedFolderError):
    pass


class MissingPathError(HandedFolderError):
    pass


def root(folder: str) -> Path:
    """The folder, its links followed, so paths inside it are compared with where they really are."""
    where = Path(folder).resolve()
    if not where.is_dir():
        raise MissingPathError(said("{folder} isn't there any more.", folder=folder))
    return where


def owned_root(folder: str) -> Path:
    """The folder a plugin's page asks to show, by its full path or from ~, as `root` gives it. Raises
    OutsideFolderError for one that isn't the user's own, or one no tree shows (a repository's insides)."""
    given = Path(folder).expanduser() if folder == "~" or folder.startswith("~/") else Path(folder)
    if "\0" in folder or not given.is_absolute():
        raise OutsideFolderError(said("{folder} isn't a full path.", folder=folder))
    where = root(str(given))
    if where.stat().st_uid != os.getuid():
        raise OutsideFolderError(said("{folder} isn't a folder of yours.", folder=folder))
    if always_hidden(where.as_posix()):
        raise OutsideFolderError(said("{relative} isn't shown.", relative=folder))
    return where


def normal(path: str) -> str:
    """`path` without empty parts or `.`: "src//app/" is "src/app"."""
    return "/".join(part for part in PurePosixPath(path).parts if part != ".")


def inside(root: Path, relative: str) -> Path:
    """`relative` in `root` (from `root()`), its links followed. Raises OutsideFolderError for a path that
    reaches outside it, MissingPathError for one that isn't there."""
    if "\0" in relative or relative.startswith("/") or ".." in PurePosixPath(relative).parts:
        raise OutsideFolderError(said("{relative} isn't inside the folder.", relative=relative))
    target = (root / relative).resolve()
    if not target.is_relative_to(root):
        raise OutsideFolderError(said("{relative} isn't inside the folder.", relative=relative))
    if not target.exists():
        raise MissingPathError(said("{relative} isn't there.", relative=relative))
    return target


async def shown(root: Path, relative: str) -> Path:
    """`relative` in `root`, as `inside` finds it, when the tree shows it: not through a folder it always hides,
    nor one git ignores, and neither is where a link there leads (a link to a .env). Raises OutsideFolderError
    otherwise, MissingPathError for a path that isn't there."""
    target = await asyncio.to_thread(inside, root, relative)
    for path in {relative, target.relative_to(root).as_posix()} - {"", "."}:
        if always_hidden(path) or await git.ignored(root, [path]):
            raise OutsideFolderError(said("{relative} isn't shown.", relative=relative))
    return target


def always_hidden(relative: str) -> bool:
    # A Mac's disk finds .GIT too.
    return any(part.casefold() in ALWAYS_HIDDEN for part in PurePosixPath(relative).parts)


def is_hidden(name: str) -> bool:
    """Whether `name` is hidden by convention (it starts with a dot); the panel shows it only when asked to."""
    return name.startswith(".")


def sendable(name: str) -> bool:
    """Whether `name` is text the apps can be sent: not a name that isn't UTF-8 (read with surrogates)."""
    try:
        name.encode()
    except UnicodeEncodeError:
        return False
    return True
