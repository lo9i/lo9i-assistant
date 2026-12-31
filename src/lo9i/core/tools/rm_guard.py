"""Tells the `rm` commands that need approval by what they delete: a system folder, or anything recursively outside the
temporary folders. Each `rm` in the command is read by itself, wherever it is (after a separator, inside quotes given to
another shell), and what this can't read for sure counts as not temporary, so it asks."""

import posixpath
import re
from collections.abc import Iterator
from dataclasses import dataclass, field

# Not an option or a name ending in it (`docker run --rm`, `confirm`).
_RM = re.compile(r"(?<![\w.-])rm(?=[ \t]|\\\n)", re.IGNORECASE)
_WORD = r"""(?:'[^']*'|"(?:[^"\\]|\\[\s\S])*"|\\[\s\S]|[^\s;&|()<>'"\\]|['"])+"""
_PIECE = re.compile(
    rf"""
    (?P<blank>(?:[ \t]|\\\n)+)
    |(?P<redirection>(?:\d+|&)?(?:>>?|<)[&|]?[ \t]*{_WORD})
    |(?P<comment>\#)
    |(?P<word>{_WORD})
    """,
    re.VERBOSE,
)
_QUOTING = re.compile(r"""\\\n|\\([\s\S])|['"]""")
_RECURSIVE = re.compile(r"-(?!-)\S*r|--r", re.IGNORECASE)

_TMPDIR = r"\$(?:TMPDIR\b|\{TMPDIR(?::-/tmp/?)?\})"
_TMPDIR_AT_START = re.compile(_TMPDIR)
# What may run the rest where TMPDIR isn't set, so `$TMPDIR/x` is /x there.
_ELSEWHERE = re.compile(r"\b(?:ssh|env|docker|podman)\b")
_HOME_AT_START = re.compile(r"~[\w-]*(?=/|$)|\$(?:HOME\b|\{HOME\})")
# Inside a temporary folder: a name of its own there (not only a glob, which is the whole folder), then plain names.
_TEMPORARY = re.compile(
    rf"(?:(?:/private)?(?:/var)?/tmp|(?:/private)?/var/folders/[\w+-]+/[\w+-]+/[\w+-]+|{_TMPDIR})/+"
    r"(?=[^/]*[\w@%+,:=-])[\w./@%+,:=*?\[\]-]+"
)
# A name starting with a dot and holding a glob may be `..` itself.
_LEAVES = re.compile(r"\.\.|/\.[^/]*[*?\[]")

_GLOB_ONLY = re.compile(r"[*?.]+")
_EXPANDS = re.compile(r"[*?\[{$`]")
# In place of the arguments after something this doesn't read (`<(...)`): never temporary.
_UNREAD = "$"
# Folders of the system's, where every path is; on macOS some are under /private.
_SYSTEM = frozenset(
    [
        "bin",
        "boot",
        "dev",
        "etc",
        "lib",
        "lib32",
        "lib64",
        "library",
        "opt",
        "private",
        "proc",
        "run",
        "sbin",
        "srv",
        "sys",
        "system",
        "usr",
        "var",
    ]
)
# Folders whose entries are each a home or a disk.
_HOLDERS = frozenset(["users", "home", "volumes"])


@dataclass
class Deletion:
    """One `rm`: its text in the command and what it's given."""

    start: int
    end: int
    recursive: bool = False
    targets: list[str] = field(default_factory=list[str])


def system_deletion(command: str) -> tuple[int, int] | None:
    """Where the first `rm` of a system folder, or of something in one, is in the command."""
    return next(((d.start, d.end) for d in _deletions(command) if any(map(_in_system, d.targets))), None)


def recursive_deletion(command: str) -> tuple[int, int] | None:
    """Where the first recursive `rm` of anything outside the temporary folders is in the command."""
    kept = _keeps_tmpdir(command)
    for deletion in _deletions(command):
        temporary = deletion.targets and all(_temporary(target, kept) for target in deletion.targets)
        if deletion.recursive and not temporary:
            return deletion.start, deletion.end
    return None


def _deletions(command: str) -> Iterator[Deletion]:
    return (_read(command, found.start(), found.end()) for found in _RM.finditer(command))


def _read(command: str, start: int, at: int) -> Deletion:
    """The `rm` at `start`, whose arguments begin at `at` and end where the command does: a separator, a comment."""
    deletion, options = Deletion(start, at), True
    while (piece := _PIECE.match(command, at)) and piece.lastgroup != "comment":
        at = piece.end()
        if piece.lastgroup != "word":
            continue
        deletion.end, word = at, _unquoted(piece.group())
        if options and word == "--":
            options = False
        elif options and word.startswith("-"):
            deletion.recursive = deletion.recursive or bool(_RECURSIVE.match(word))
        else:
            deletion.targets.append(word)
    if command[at : at + 1] in ("<", ">", "("):
        deletion.targets.append(_UNREAD)
    return deletion


def _unquoted(word: str) -> str:
    return _QUOTING.sub(lambda found: found.group(1) or "", word)


def _keeps_tmpdir(command: str) -> bool:
    """Whether TMPDIR is still the one bash.py sets: the command only reads it, and in this shell."""
    return "TMPDIR" not in re.sub(_TMPDIR, "", command) and not _ELSEWHERE.search(command)


def _temporary(target: str, keeps_tmpdir: bool) -> bool:
    if "TMPDIR" in target and not keeps_tmpdir:
        return False
    return bool(_TEMPORARY.fullmatch(target)) and not _LEAVES.search(target)


def _in_system(target: str) -> bool:
    """The root, a folder at the root, a home or a disk, whole (`/etc`, `/tmp/*`, `~`), or anything in a system folder
    but its temporary ones."""
    names = _names(target)
    if names is None:
        return False
    if len(names) < 2 or _EXPANDS.search(names[0]):
        return True
    if names[0] == "var" and names[1] in ("tmp", "folders"):
        return len(names) == 2
    return names[0] in _SYSTEM or (names[0] in _HOLDERS and len(names) == 2)


def _names(target: str) -> list[str] | None:
    """An absolute path's names, in lower case as macOS takes either; without /private, and without a last one that is
    only a glob, which is the folder's contents. None for a path from the current folder."""
    path = _TMPDIR_AT_START.sub("/tmp", _HOME_AT_START.sub("/home/user", target, count=1), count=1)
    if not path.startswith("/"):
        return None
    names = [name for name in posixpath.normpath(path).lower().split("/") if name]
    if len(names) > 1 and names[0] == "private":
        del names[0]
    if names and _GLOB_ONLY.fullmatch(names[-1]):
        names.pop()
    return names
