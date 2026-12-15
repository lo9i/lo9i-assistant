"""The Mac's clipboard, for the folder panel's Copy and Paste (core/handed_folder/clipboard.py, pasting.py): a file or
folder put there as Finder's Copy puts one, so Paste in Finder copies it, and the files on it, copied by Finder or by
lo9i, read to paste in the panel. The clipboard belongs to the user's login session: a daemon in it
writes it itself (session/pasteboard.py); one started at boot outside it asks the session helper to (session/helper.py),
which runs there while the user is logged in."""

import sys
from collections.abc import Awaitable, Callable

from lo9i.core import login_session
from lo9i.core.i18n import said
from lo9i.session import pasteboard
from lo9i.session.protocol import HelperUnavailableError, ask


class ClipboardError(Exception):
    """The file couldn't be put on the clipboard; its message says why."""


# Puts a file or folder at a full path on the clipboard; returns why it failed, or "".
Copier = Callable[[str], Awaitable[str]]


async def copy_file(path: str) -> None:
    """Puts the file or folder at `path` (a full path) on the clipboard. Raises ClipboardError when this isn't a Mac,
    nobody is logged in to take it, or the clipboard refused it."""
    _on_a_mac()
    copier = _through_helper if login_session.from_boot() else pasteboard.copy_file
    if failed := await copier(path):
        raise ClipboardError(said("Couldn't copy it to the clipboard: {error}", error=failed))


async def files() -> list[str]:
    """The full paths of the files and folders on the clipboard; none when it holds no files. Raises ClipboardError as
    copy_file."""
    _on_a_mac()
    paths, failed = await (_paths_through_helper() if login_session.from_boot() else pasteboard.file_paths())
    if failed:
        raise ClipboardError(said("Couldn't read the clipboard: {error}", error=failed))
    return paths


def _on_a_mac() -> None:
    if sys.platform != "darwin":
        raise ClipboardError(said("The clipboard's files work only on a Mac."))


async def _through_helper(path: str) -> str:
    answer = await _ask_helper({"op": "copy_file", "path": path})
    return "" if answer.get("ok") else str(answer.get("error") or "the helper refused it")


async def _paths_through_helper() -> tuple[list[str], str]:
    answer = await _ask_helper({"op": "file_paths"})
    if "error" in answer:
        return [], str(answer["error"])
    found = answer.get("paths")
    return ([str(path) for path in found] if isinstance(found, list) else []), ""


async def _ask_helper(request: dict[str, object]) -> dict[str, object]:
    try:
        return await ask(login_session.socket_path(), request)
    except HelperUnavailableError as e:
        raise ClipboardError(said("The clipboard needs someone logged in on the Mac ({error}).", error=str(e))) from e
