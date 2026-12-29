"""A file of the handed folder as the panel shows it: its text, up to MAX_BYTES, or none for a file that isn't text, and
the version it was read as, which saving it takes (saving.py). It's sent as text, never served as a file, so nothing in
it runs in the app's page."""

import asyncio
import codecs
import os
from dataclasses import dataclass
from pathlib import Path

from lo9i.core.handed_folder import paths, saving
from lo9i.core.handed_folder.paths import HandedFolderError, MissingPathError
from lo9i.core.i18n import said

# As much as the editor saves, so a file it can save always shows whole.
MAX_BYTES = saving.MAX_BYTES
# A NUL byte in the start of a file says it isn't text.
_SNIFF_BYTES = 8192


@dataclass(frozen=True)
class FilePreview:
    # Relative to the handed folder.
    path: str
    # In bytes, the whole file.
    size: int
    # None for a file that isn't text (a NUL byte, or not UTF-8).
    text: str | None
    # Bigger than MAX_BYTES: `text` is its start.
    truncated: bool
    # What it was read as, to save it with; empty for one that can't be saved (not text, or not whole here).
    version: str = ""


async def preview(root: Path, path: str) -> FilePreview:
    """Raises OutsideFolderError for a path outside `root` or one the panel doesn't show, MissingPathError for one
    that isn't a file there, HandedFolderError for one that can't be read."""
    where = paths.normal(path)
    target = await paths.shown(root, where)
    size, data = await asyncio.to_thread(_read, target, where)
    truncated = size > MAX_BYTES
    text = as_text(data, whole=not truncated)
    version = saving.version_of(data) if text is not None and not truncated else ""
    return FilePreview(where, size, text, truncated, version)


def as_text(data: bytes, whole: bool = True) -> str | None:
    """`data` as UTF-8 text, None when it isn't. Not `whole`, a character cut at its end is left out."""
    if b"\0" in data[:_SNIFF_BYTES]:
        return None
    try:
        return codecs.getincrementaldecoder("utf-8")().decode(data, final=whole)
    except UnicodeDecodeError:
        return None


def _read(target: Path, path: str) -> tuple[int, bytes]:
    if not target.is_file():
        raise MissingPathError(said("{path} isn't a file.", path=path))
    try:
        with target.open("rb") as f:
            return os.fstat(f.fileno()).st_size, f.read(MAX_BYTES)
    except OSError as e:
        raise HandedFolderError(said("Can't read {path}: {error}", path=path, error=e.strerror or e)) from e
