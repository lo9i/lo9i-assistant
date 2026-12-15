"""Putting a file or folder on the Mac's clipboard as Finder's Copy does, so Paste in Finder copies it there: its file
URL written to the general pasteboard with NSPasteboard (through osascript's JavaScript, which reaches AppKit). The
pasteboard belongs to the user's login session, so a daemon outside it (started at boot) asks the session helper
(helper.py), which runs this there."""

import asyncio
import os
from pathlib import Path

_OSASCRIPT = "/usr/bin/osascript"
# The path comes as an argument, never inside the script, so no name can change what it runs.
_SCRIPT = """
function run(argv) {
  ObjC.import("AppKit");
  const pasteboard = $.NSPasteboard.generalPasteboard;
  pasteboard.clearContents;
  if (!pasteboard.writeObjects($([$.NSURL.fileURLWithPath(argv[0])]))) throw new Error("The clipboard didn't take it.");
}
"""


async def copy_file(path: str) -> str:
    """Puts the file or folder at `path` (a full path) on the clipboard; returns why it couldn't, or ""."""
    # A link is copied as itself, as Finder copies one, so it's there even when what it leads to isn't.
    if not Path(path).is_absolute() or not await asyncio.to_thread(os.path.lexists, path):
        return f"{path} isn't a file or folder there."
    process = await asyncio.create_subprocess_exec(
        _OSASCRIPT,
        "-l",
        "JavaScript",
        "-e",
        _SCRIPT,
        path,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    output, _ = await process.communicate()
    if process.returncode == 0:
        return ""
    return output.decode(errors="replace").strip() or f"osascript exited {process.returncode}"
