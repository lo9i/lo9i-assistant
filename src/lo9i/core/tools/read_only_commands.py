"""Tells the bash commands that only read, which a run that read content from outside runs without asking
(core/tainted.py). Conservative: the command is read as bash would, and anything this doesn't know (a program, an
option, a redirection, a substitution, a variable) makes it not read-only, so it asks as any other. The text it judges
may have been written by a page, so each rule leaves out the ways its program writes or runs something."""

import re
from collections.abc import Callable
from dataclasses import dataclass

# Expanding any other variable could give an option this never saw (`$_`, `${X:--delete}`).
_VARIABLE = r"\$(?:HOME|PWD|USER)\b|\$\?"
_LITERAL_DOLLAR = r"\$(?![\w({\[@*#?$!'\-`])"
_PIECE = re.compile(
    rf"""
    (?P<blank>[ \t]+)
    |(?P<joined>\\\n)
    |(?P<end>\n|;|&&|\|\|?)
    |(?P<single>'[^']*')
    |(?P<double>"(?:[^"\\$`]|\\[\s\S]|{_VARIABLE}|{_LITERAL_DOLLAR})*")
    |(?P<escaped>\\[^\n])
    |(?P<glob>[*?\[{{])
    |(?P<hash>\#)
    |(?P<plain>{_VARIABLE}|{_LITERAL_DOLLAR}(?!")|[^\s'"\\$`;&|<>(){{*?\[\#]+)
    """,
    re.VERBOSE,
)
_COMMENT = re.compile(r"[^\n]*")
_ESCAPE_IN_DOUBLE = re.compile(r'\\([$`"\\\n])')


@dataclass
class _Word:
    text: str = ""
    # Where its first unquoted glob or brace is: bash makes other words from it there.
    expands_at: int | None = None

    def may_become_an_option(self) -> bool:
        """`*` may name a file called -delete, and `-{delete,x}` is -delete; `--include=*.py` stays that option."""
        if self.expands_at is None:
            return False
        kept = self.text[: self.expands_at]
        return not kept or (kept.startswith("-") and "=" not in kept)


def only_reads(command: str) -> bool:
    """Whether every part of the command is known to only read."""
    parts = _parts(command)
    return bool(parts) and all(_part_only_reads(part) for part in parts)


def _parts(command: str) -> list[list[_Word]]:
    """The words of each command in it, split on newlines, ; && || and |. None of them when it has syntax this
    doesn't know: redirections, substitutions, subshells, background commands."""
    parts: list[list[_Word]] = [[]]
    word: _Word | None = None
    at, before = 0, "end"
    while at < len(command):
        piece = _PIECE.match(command, at)
        if piece is None or piece.lastgroup is None:
            return []
        at, kind = piece.end(), piece.lastgroup
        if kind == "hash" and word is None:
            if before == "joined":
                return []
            at = _comment_end(command, at)
        elif kind in ("blank", "end"):
            word = None
            if kind == "end":
                parts.append([])
        elif kind != "joined":
            if word is None:
                word = _Word()
                parts[-1].append(word)
            _extend(word, kind, piece.group())
        before = kind
    return [part for part in parts if part]


def _comment_end(command: str, at: int) -> int:
    found = _COMMENT.match(command, at)
    return found.end() if found else at


def _extend(word: _Word, kind: str, text: str) -> None:
    if kind == "glob" and word.expands_at is None:
        word.expands_at = len(word.text)
    word.text += _unquoted(kind, text)


def _unquoted(kind: str, text: str) -> str:
    if kind == "single":
        return text[1:-1]
    if kind == "double":
        return _ESCAPE_IN_DOUBLE.sub(lambda m: "" if m.group(1) == "\n" else m.group(1), text[1:-1])
    return text[1:] if kind == "escaped" else text


def _part_only_reads(words: list[_Word]) -> bool:
    program, arguments = words[0], words[1:]
    if program.expands_at is not None:
        return False
    if program.text in _ALWAYS:
        return True
    rule = _RULES.get(program.text)
    return rule is not None and not any(w.may_become_an_option() for w in arguments) and rule(arguments)


# Programs with no option that writes a file or runs a program.
_ALWAYS = frozenset(
    [
        "basename",
        "cat",
        "cd",
        "cmp",
        "cut",
        "df",
        "diff",
        "dirname",
        "du",
        "echo",
        "egrep",
        "fgrep",
        "grep",
        "head",
        "id",
        "jq",
        "ls",
        "nl",
        "pgrep",
        "ps",
        "pwd",
        "readlink",
        "realpath",
        "stat",
        "tail",
        "tr",
        "true",
        "uname",
        "wc",
        "which",
        "whoami",
    ]
)


def _without(pattern: str) -> Callable[[list[_Word]], bool]:
    """No argument is one of the options that write or run something."""
    forbidden = re.compile(pattern)
    return lambda arguments: not any(forbidden.match(w.text) for w in arguments)


def _uniq(arguments: list[_Word]) -> bool:
    """A second file is where it writes."""
    files = [w for w in arguments if w.text == "-" or not w.text.startswith("-")]
    return len(files) <= 1 and not any(w.expands_at is not None for w in arguments)


# A sed script of only addresses, p, d, q, = and s without its w and e flags. A bracket never holds the delimiter,
# where GNU's and BSD's sed disagree on where the expression ends.
_BRACKET = r"\[\^?(?:\[:\w+:\]|[^\]\[\\\n{0}])+\]"
_REGEX = r"(?:\\.|" + _BRACKET + r"|[^\\\[\n{0}])*"
_ADDRESS = r"(?:\d+|\$|/" + _REGEX.format("/") + "/)"
_SUBSTITUTIONS = "|".join(
    rf"s{d}{_REGEX.format(d)}{d}(?:\\.|[^\\\n{d}])*{d}[gpI0-9]*" for d in (re.escape(c) for c in "/|#,:@")
)
_SED_COMMAND = rf"(?:{_ADDRESS}(?:,\+?{_ADDRESS})?)?\s*!?\s*(?:[pdq=]|{_SUBSTITUTIONS})"
_SED_SCRIPT = re.compile(rf"\s*{_SED_COMMAND}\s*(?:;\s*{_SED_COMMAND}\s*)*;?\s*")
_SED_FLAGS = re.compile(r"-[nEru]+|--quiet|--silent|--regexp-extended")
_SED_EXPRESSION = re.compile(r"-[nEru]*e")


def _sed(arguments: list[_Word]) -> bool:
    scripts: list[_Word] = []
    files: list[_Word] = []
    left = iter(arguments)
    for word in left:
        if _SED_EXPRESSION.fullmatch(word.text):
            scripts.append(next(left, _Word()))
        elif word.text == "-" or not word.text.startswith("-"):
            files.append(word)
        elif not _SED_FLAGS.fullmatch(word.text):
            return False
    scripts = scripts or files[:1]
    return bool(scripts) and all(w.expands_at is None and _SED_SCRIPT.fullmatch(w.text) for w in scripts)


# What lets an awk program write, run something or reach the network (gawk's /inet files): redirections, pipes,
# system(), getline, gawk's @load and indirect calls, and changing which files it reads.
_AWK_ACTS = re.compile(r">|\||@|\\\n|system|getline|ARGV|SYMTAB|/inet")


def _awk(arguments: list[_Word]) -> bool:
    left = list(arguments)
    while left and left[0].text.startswith("-"):
        option = left.pop(0).text
        if not option.startswith(("-F", "-v")):
            return False
        if len(option) == 2 and left:
            left.pop(0)
    if not left or left[0].expands_at is not None:
        return False
    if any(w.text.startswith("-") and w.text != "-" for w in left):
        return False
    return not any(_AWK_ACTS.search(w.text.replace("||", " ")) for w in arguments)


_GIT_READS = frozenset(
    [
        "blame",
        "describe",
        "diff",
        "log",
        "ls-files",
        "ls-tree",
        "merge-base",
        "rev-list",
        "rev-parse",
        "shortlog",
        "show",
        "status",
    ]
)
# --output writes a file; git takes its options cut short too.
_git_reads = _without(r"--o(?!neline$|thers$)")
_BRANCH_FLAGS = re.compile(r"-[arv]+|--(?:all|remotes|verbose|show-current|ignore-case|(?:sort|format|column)(?:=.*)?)")
# With one of these it lists, and a name given is a pattern or a commit; without, a name makes a branch.
_BRANCH_LISTS = re.compile(r"--(?:list|contains|no-contains|merged|no-merged|points-at)(?:=.*)?")


def _git(arguments: list[_Word]) -> bool:
    left = [w.text for w in arguments]
    while left and left[0] in ("-C", "--no-pager"):
        del left[: 2 if left[0] == "-C" else 1]
    if not left:
        return False
    subcommand, given = left[0], left[1:]
    if subcommand == "branch":
        return _git_branch(given)
    if subcommand == "remote":
        return given in ([], ["-v"], ["--verbose"]) or given[0] == "get-url"
    return subcommand in _GIT_READS and _git_reads(arguments)


def _git_branch(given: list[str]) -> bool:
    lists = any(_BRANCH_LISTS.fullmatch(text) for text in given)
    return all(
        _BRANCH_LISTS.fullmatch(text) or _BRANCH_FLAGS.fullmatch(text) or (lists and not text.startswith("-"))
        for text in given
    )


_RULES: dict[str, Callable[[list[_Word]], bool]] = {
    "awk": _awk,
    "find": _without(r"-(?:exec|ok|delete|fprint|fls)"),
    "git": _git,
    # -D may write its device cache; -iUDP is only a protocol.
    "lsof": _without(r"-(?!i(?:TCP|UDP))\w*D"),
    # --pre and --hostname-bin run a program.
    "rg": _without(r"--(?:pre|hostname-bin)(?:=|$)"),
    "sed": _sed,
    # -o writes a file and --compress-program runs one, cut short too.
    "sort": _without(r"-[^-]*o|--o|--co"),
    "uniq": _uniq,
}
