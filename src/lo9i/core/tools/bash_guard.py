"""Detects bash commands that need user approval.

Patterns are a Linux subset adapted from Hermes Agent `tools/approval_detection.py`
(MIT License, Copyright (c) 2025 Nous Research), plus git and database-client rules.
"""

import re

from lo9i.core.i18n import translatable

_SHELLS = r"(?:ba|z|k|da)?sh"
# Where a command starts: the line's start, or after a separator, a pipe or a parenthesis.
_COMMAND_START = r"(?:^|[;&|(\n])\s*"

_DANGEROUS_PATTERNS = [
    (r"\brm\s+(-[^\s]*\s+)*/", translatable("delete in root path")),
    (r"\brm\s+-[^\s]*r", translatable("recursive delete")),
    (r"\brm\s+--recursive\b", translatable("recursive delete")),
    (r"\bxargs\s+.*\brm\b", translatable("xargs with rm")),
    (r"\bfind\b.*(-exec(dir)?\s+(/\S*/)?rm\b|-delete\b)", translatable("find with delete")),
    (r"\bchmod\s+(-[^\s]*\s+)*(777|666|o\+[rwx]*w|a\+[rwx]*w)\b", translatable("world-writable permissions")),
    (r"\bchown\s+(-[^\s]*)?R\s+root", translatable("recursive chown to root")),
    (r"(?:^|[;&|]\s*)mkfs\b", translatable("format filesystem")),
    (r"(?:^|[;&|]\s*)dd\s+.*if=", translatable("disk copy")),
    (r">\s*/dev/(sd|nvme|hd|vd|xvd)", translatable("write to block device")),
    (r"\bkill\s+-9\s+-1\b", translatable("kill all processes")),
    (r"\bpkill\s+-9\b", translatable("force kill processes")),
    (r":\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;\s*:", translatable("fork bomb")),
    # Only as the command itself (first in the line or after ; & | or a parenthesis, maybe by its path), so a file or
    # a word named after one (`cat src/lib/shutdown.ts`, `grep reboot notes.md`) passes.
    (rf"{_COMMAND_START}(?:[\w./-]*/)?(shutdown|reboot|halt|poweroff)(?![\w.-])", translatable("shutdown or reboot")),
    (r"\bsystemctl\s+(?:-\S+\s+)*(reboot|poweroff|halt)\b", translatable("shutdown or reboot")),
    (r"\bsudo\b", translatable("sudo")),
    (rf"\b(curl|wget)\b.*\|\s*(?:[/\w]*/)?{_SHELLS}\b", translatable("pipe remote content to shell")),
    (rf"\b(base64|base32)\s+(-d|--decode)\b.*\|\s*{_SHELLS}\b", translatable("pipe decoded content to shell")),
    (r"(?<![\d.])169\.254\.169\.254(?![\d.])", translatable("cloud metadata endpoint")),
    (r"\bDROP\s+(TABLE|DATABASE)\b", translatable("SQL DROP")),
    (r"\bDELETE\s+FROM\b(?![^\n]*\bWHERE\b)", translatable("SQL DELETE without WHERE")),
    (r"\bTRUNCATE\s+(TABLE)?\s*\w", translatable("SQL TRUNCATE")),
    (r"\b(psql|pg_dump|pg_restore)\b", translatable("database client")),
    (r"\bgit\s+push\b.*(--force\b|\s-f\b)", translatable("git force push")),
    (r"\bgit\s+reset\s+--hard\b", translatable("git reset --hard")),
    (r"\bgit\s+clean\s+-[^\s]*f", translatable("git clean")),
]

_COMPILED = [(re.compile(p, re.IGNORECASE), reason) for p, reason in _DANGEROUS_PATTERNS]


def find_danger(command: str) -> str | None:
    """Reason the command is dangerous, or None if no pattern matches. In English, marked `translatable`, so
    `t(reason)` shows it in the user's language."""
    for pattern, reason in _COMPILED:
        if pattern.search(command):
            return reason
    return None
