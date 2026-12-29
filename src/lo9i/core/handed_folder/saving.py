"""Saving a file of the folder the panel shows, as its editor does (the web app's FileEditor.svelte): only a text file
the tree shows (paths.shown) that's there and still as it was read (`version`, a digest of what's in it), so what an
agent or another program wrote meanwhile is never lost. It's replaced whole or not at all, with its permissions."""

import asyncio
import contextlib
import hashlib
import os
import stat
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path

from lo9i.core.handed_folder import paths
from lo9i.core.handed_folder.paths import HandedFolderError, MissingPathError
from lo9i.core.i18n import said

# The largest file the editor opens whole and saves.
MAX_BYTES = 1_000_000

# One save at a time, so two of the same version can't both find it unchanged.
_saving = threading.Lock()


class ChangedFileError(HandedFolderError):
    """The file isn't as it was read any more; nothing was saved."""


@dataclass(frozen=True)
class SavedFile:
    # Relative to the folder shown.
    path: str
    # In bytes.
    size: int
    # What it's saved as, to save it again with.
    version: str


def version_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


async def save(root: Path, path: str, text: str, version: str) -> SavedFile:
    """Saves `text` in the file read as `version`. Raises ChangedFileError when it changed since, OutsideFolderError
    for a path outside `root` or one the panel doesn't show, MissingPathError for one that isn't a file there,
    HandedFolderError for one that can't be saved (too big, read-only)."""
    where = paths.normal(path)
    data = _encoded(text, where)
    target = await paths.shown(root, where)
    await asyncio.to_thread(_save, target, where, data, version)
    return SavedFile(where, len(data), version_of(data))


def _encoded(text: str, path: str) -> bytes:
    try:
        data = text.encode()
    except UnicodeEncodeError as e:  # half of a surrogate pair
        raise HandedFolderError(said("{path} can't be saved: it isn't text.", path=path)) from e
    if len(data) > MAX_BYTES:
        raise HandedFolderError(said("{path} is too big to save from here (over 1 MB).", path=path))
    return data


def _save(target: Path, path: str, data: bytes, version: str) -> None:
    if not target.is_file():
        raise MissingPathError(said("{path} isn't a file.", path=path))
    with _saving:
        _check(target, path, version)
        # Replacing it needs only the folder's permission: a read-only file stays as it is.
        if not os.access(target, os.W_OK):
            raise HandedFolderError(said("{path} is read-only.", path=path))
        try:
            _replace(target, path, data, version)
        except OSError as e:
            raise HandedFolderError(said("Can't save {path}: {error}", path=path, error=e.strerror or e)) from e


def _check(target: Path, path: str, version: str) -> None:
    try:
        now = version_of(target.read_bytes())
    except OSError as e:
        raise HandedFolderError(said("Can't read {path}: {error}", path=path, error=e.strerror or e)) from e
    if now != version:
        raise ChangedFileError(
            said("{path} changed on disk since you opened it, so your changes weren't saved.", path=path)
        )


def _replace(target: Path, path: str, data: bytes, version: str) -> None:
    """Writes `data` beside the file and puts it in its place."""
    fd, name = tempfile.mkstemp(prefix=".lo9i-", suffix=".tmp", dir=target.parent)
    try:
        with os.fdopen(fd, "wb") as made:
            made.write(data)
            made.flush()
            os.fchmod(made.fileno(), stat.S_IMODE(target.stat().st_mode))
            os.fsync(made.fileno())
        _check(target, path, version)  # changed while this was written
        os.replace(name, target)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(name)
        raise
