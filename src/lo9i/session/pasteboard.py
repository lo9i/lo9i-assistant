"""Putting a file or folder on the Mac's clipboard as Finder's Copy does, so Paste in Finder copies it there: its file
URL written to the general pasteboard with NSPasteboard (through osascript's JavaScript, which reaches AppKit); and
reading back the files on it, copied by Finder or by lo9i, for the folder panel's Paste. The pasteboard belongs to
the user's login session, so a daemon outside it (started at boot) asks the session helper (helper.py), which runs
this there."""

import asyncio
import json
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

# The file URLs on the pasteboard, as a JSON list of their paths: none when it holds no files.
_READ_SCRIPT = """
function run() {
  ObjC.import("AppKit");
  const pasteboard = $.NSPasteboard.generalPasteboard;
  const options = $.NSDictionary.dictionaryWithObjectForKey(true, $.NSPasteboardURLReadingFileURLsOnlyKey);
  const urls = pasteboard.readObjectsForClassesOptions($([$.NSURL]), options);
  const paths = [];
  if (urls && !urls.isNil()) for (let i = 0; i < urls.count; i++) paths.push(ObjC.unwrap(urls.objectAtIndex(i).path));
  return JSON.stringify(paths);
}
"""


async def file_paths() -> tuple[list[str], str]:
    """The full paths of the files and folders on the clipboard, none when it holds no files; and why they couldn't be
    read, or ""."""
    done, output = await _osascript(_READ_SCRIPT)
    if not done:
        return [], output
    try:
        found = json.loads(output)
    except json.JSONDecodeError:
        return [], f"The clipboard's files came back unreadable: {output[:200]}"
    return [str(path) for path in found if isinstance(path, str)], ""


async def copy_file(path: str) -> str:
    """Puts the file or folder at `path` (a full path) on the clipboard; returns why it couldn't, or ""."""
    # A link is copied as itself, as Finder copies one, so it's there even when what it leads to isn't.
    if not Path(path).is_absolute() or not await asyncio.to_thread(os.path.lexists, path):
        return f"{path} isn't a file or folder there."
    done, output = await _osascript(_SCRIPT, path)
    return "" if done else output


async def _osascript(script: str, *arguments: str) -> tuple[bool, str]:
    """Runs `script` with `arguments`; whether it worked, and what it printed (why it failed, when it didn't)."""
    process = await asyncio.create_subprocess_exec(
        _OSASCRIPT,
        "-l",
        "JavaScript",
        "-e",
        script,
        *arguments,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    output, errors = await process.communicate()
    if process.returncode == 0:
        return True, output.decode(errors="replace").strip()
    return False, errors.decode(errors="replace").strip() or f"osascript exited {process.returncode}"
