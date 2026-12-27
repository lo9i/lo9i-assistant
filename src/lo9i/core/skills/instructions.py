"""A skill as the assistant reads it: its problems, its instructions, then its files. use_skill returns it,
and the system prompt holds it for a skill pinned to the conversation (core/conversation/pinned.py)."""

import sys

from lo9i.core.config import CHECKOUT
from lo9i.core.skills import store
from lo9i.core.skills.store import Skill

# What lo9i offers, in one place for the assistant and for coding agents working on lo9i or its plugins.
INDEX = CHECKOUT / "docs" / "index.md"


def render(skill: Skill) -> str:
    return f"{_problems_note(skill)}{_instructions(skill)}{_files_note(skill)}"


def _instructions(skill: Skill) -> str:
    """Its instructions; a built-in one's with where lo9i's code is and the index of what it offers filled in."""
    if not skill.builtin:
        return skill.instructions
    text = skill.instructions.replace("{lo9i_checkout}", str(CHECKOUT))
    return text.replace("{lo9i_index}", INDEX.read_text(encoding="utf-8").strip()) if "{lo9i_index}" in text else text


def _problems_note(skill: Skill) -> str:
    if not skill.problems:
        return ""
    found = "\n".join(f"- {problem}" for problem in skill.problems)
    return f"This skill has problems; tell the user if they stop you from following it:\n{found}\n\n"


def _files_note(skill: Skill) -> str:
    if not skill.files:
        return ""
    listed = "\n".join(f"- {path}" for path in skill.files)
    return (
        f"\n\n## Files\n\nThis skill's folder is {store.folder(skill.name)}; paths in the instructions are "
        f"relative to it. Run its Python scripts with {sys.executable}, through bash.\n\n{listed}"
    )
