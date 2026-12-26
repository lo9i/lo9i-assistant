"""The user profile: one structured document per user, a few short lists the system prompt shows. It is about
the user's life, never about this assistant (its setup, channels, tools, ids) or the tasks they give it."""

from collections.abc import Sequence
from typing import Literal

from langgraph.store.base import BaseStore
from pydantic import BaseModel, Field

from lo9i.core.memory import facts

Section = Literal["about", "people", "how_to_reply", "routine", "goals", "interests", "dislikes", "work"]

# Every item is in every system prompt, so each section stays short. A full section gets items
# replaced or merged, not appended.
MAX_ITEMS = 8
# Items an update may drop at once whatever the section's size, so a short section can still lose outdated ones.
_DROPPED_FREELY = 2

_KEY = "profile"
_NAMESPACE_ROOT = "profile"
# Sections before the current set, and where their items went.
_OLD_SECTIONS = {
    "wants": "goals",
    "likes": "interests",
    "interests": "interests",
    "dislikes": "dislikes",
    "projects": "work",
    "work": "work",
    "technical_level": "work",
}


def _section(description: str) -> list[str]:
    return Field(default_factory=list, max_length=MAX_ITEMS, description=f"{description} At most {MAX_ITEMS} items.")


class Profile(BaseModel):
    about: list[str] = _section(
        "Who the user is: name, email address, where they live and their timezone, languages. Never their accounts "
        "or ids on a channel."
    )
    people: list[str] = _section("People in the user's life and how they relate, e.g. 'Ana: sister'.")
    how_to_reply: list[str] = _section(
        "How the user wants replies in general: length, tone, format, language. Never how to do one task (what to "
        "show for their bills, a report's columns): that goes in the skill for that task."
    )
    routine: list[str] = _section("The user's schedule and habits: working hours, regular commitments.")
    goals: list[str] = _section(
        "Outcomes the user is working toward over weeks or months, e.g. 'learn Italian', 'save for a trip'. Never "
        "a task or to-do (recreate a bot, fix a setting) or an instruction about replies."
    )
    interests: list[str] = _section("Topics and things the user likes.")
    dislikes: list[str] = _section("Things the user dislikes or wants avoided.")
    work: list[str] = _section(
        "The user's job: role, field, employer, projects at work. Never how they use or host this assistant or its "
        "tools."
    )


def _sections_guide() -> str:
    return "\n".join(f"{name}: {info.description}" for name, info in Profile.model_fields.items())


class SectionUpdate(BaseModel):
    """A profile section as a model rewrites it. Its length isn't validated, so one too long is refused on its own
    (`updated`) instead of failing the whole answer it comes in."""

    section: Section = Field(description=f"The section to change:\n{_sections_guide()}")
    items: list[str] = Field(
        description=f"The section's full new list: the items kept, copied as they are, and the new ones. At most "
        f"{MAX_ITEMS}; it replaces the section."
    )

    @property
    def too_long(self) -> bool:
        return len(self.items) > MAX_ITEMS


def namespace(user_id: str) -> tuple[str, ...]:
    return (_NAMESPACE_ROOT, user_id)


async def load(store: BaseStore, user_id: str) -> Profile:
    item = await store.aget(namespace(user_id), _KEY)
    return Profile.model_validate(item.value) if item else Profile()


async def save(store: BaseStore, user_id: str, profile: Profile) -> None:
    await store.aput(namespace(user_id), _KEY, profile.model_dump())


def updated(profile: Profile, updates: Sequence[SectionUpdate]) -> tuple[Profile, list[str]]:
    """The profile with the updates made in order, and why each one refused was left out. A refused one leaves its
    section as it was and doesn't stop the others."""
    refused: list[str] = []
    for update in updates:
        before: list[str] = getattr(profile, update.section)
        if update.too_long:
            refused.append(f"{update.section}: {len(update.items)} items, over the {MAX_ITEMS} allowed")
        elif _drops_most(before, update.items):
            refused.append(f"{update.section}: {len(update.items)} items left of {len(before)}")
        else:
            profile = profile.model_copy(update={update.section: update.items})
    return profile, refused


def _drops_most(before: list[str], after: list[str]) -> bool:
    """Whether an update leaves fewer than half of a section's items, and more than a couple fewer: more likely a list
    the model cut short than one it meant."""
    return len(after) * 2 < len(before) and len(before) - len(after) > _DROPPED_FREELY


def render(profile: Profile) -> str:
    return "\n".join(line(title, items) for title, items in sections(profile)) or "(empty so far)"


def sections(profile: Profile) -> list[tuple[str, list[str]]]:
    """Its sections with items, by their titles, in its order."""
    return [(_title(name), items) for name, items in profile.model_dump().items() if items]


def line(title: str, items: list[str]) -> str:
    """A section's line in the system prompt."""
    return f"- {title}: {'; '.join(items)}"


def _title(section: str) -> str:
    return section.replace("_", " ").capitalize()


async def migrate(store: BaseStore) -> None:
    """Moves profiles saved with the old sections into the current ones."""
    for space in await store.alist_namespaces(prefix=(_NAMESPACE_ROOT,)):
        item = await store.aget(space, _KEY)
        if item is not None and set(item.value) - set(Profile.model_fields):
            await _migrate_one(store, space[-1], item.value)


async def _migrate_one(store: BaseStore, user_id: str, old: dict[str, list[str]]) -> None:
    """Items beyond a section's limit become facts, so nothing is lost."""
    merged: dict[str, list[str]] = {}
    for name, items in old.items():
        target = _OLD_SECTIONS.get(name, name)
        merged[target] = list(dict.fromkeys([*merged.get(target, []), *items]))
    for items in merged.values():
        for text in items[MAX_ITEMS:]:
            await facts.add(store, user_id, text)
    await save(store, user_id, Profile(**{name: items[:MAX_ITEMS] for name, items in merged.items()}))
