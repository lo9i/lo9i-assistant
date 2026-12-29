"""Digests an archived part of the conversation into memory (D3): an episode summary, profile
updates and facts, in one structured-output call. It runs in the background, after the reply that
started the epoch, or when a conversation is left.

A transcript the model refuses as too large is digested in halves, as the running summary is (summary.py): the
second with what the first one's digest left (the profile, the facts, its episode as the conversation before),
and the two joined into one."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace

from langchain_core.messages import HumanMessage
from pydantic import BaseModel, Field, ValidationError, field_validator

from lo9i.core.conversation import prompts
from lo9i.core.conversation.transcript import MIN_HALVED_CHARS, halves
from lo9i.core.llm import build_structured
from lo9i.core.llm.choice import ModelChoice
from lo9i.core.llm.errors import too_large
from lo9i.core.memory.facts import Fact
from lo9i.core.memory.facts import render as render_facts
from lo9i.core.memory.profile import MAX_ITEMS, Profile, SectionUpdate, updated
from lo9i.core.proactive import loops
from lo9i.core.proactive.model import LoopDraft, OpenLoop
from lo9i.core.usage.log import UsageLog
from lo9i.core.usage.meter import TokenMeter


class MemoryDigest(BaseModel):
    """Every list has a default: with nothing to put in one, which is usual, models often leave it out."""

    episode_summary: str = Field(description="Summary of the transcript only: topics, decisions, outcomes.")
    profile_updates: list[SectionUpdate] = Field(
        default=[],
        description="Only the profile sections the transcript changes, each once; the others stay as they are. "
        "Usually none.",
    )
    new_facts: list[str] = Field(
        default=[],
        description="Lasting details about the user that are not saved yet, as the rules allow; usually none.",
    )
    outdated_fact_ids: list[str] = Field(
        default=[], description="Ids of saved facts the transcript shows are wrong or outdated."
    )
    open_items: list[LoopDraft] = Field(
        default=[],
        description="What the user committed to do, asked to be reminded of, or waits for from someone else, that "
        "isn't an open loop yet; never the assistant's suggestions, steps to test or check, or work on code. "
        "Usually none.",
    )
    done_loop_ids: list[str] = Field(
        default=[], description="Ids of open loops the transcript shows are done or no longer needed."
    )

    @field_validator("profile_updates", "new_facts", "outdated_fact_ids", "open_items", "done_loop_ids", mode="before")
    @classmethod
    def _blank_is_none(cls, value: object) -> object:
        """Models also write an empty list as an empty text."""
        return [] if isinstance(value, str) and not value.strip() else value


@dataclass
class DigestInput:
    previous_summary: str
    profile: Profile
    facts: list[Fact]
    transcript: str
    # The user's open loops (core/proactive/loops.py), which it adds to and closes.
    open_loops: list[OpenLoop] = field(default_factory=list)


Digester = Callable[[DigestInput], Awaitable[MemoryDigest]]

_PROMPT = prompts.load("digest")


def build_digester(choice: ModelChoice, usage: UsageLog) -> Digester:
    """Its calls are recorded in `usage` as memory."""
    llm = build_structured(choice, choice.worker_model, MemoryDigest, TokenMeter(usage, "memory"))

    async def _digest(data: DigestInput) -> MemoryDigest:
        prompt = _prompt(data)
        try:
            digest = MemoryDigest.model_validate(await llm.ainvoke([HumanMessage(prompt)]))
            problem = _over_limit(digest)
        except ValidationError as e:
            digest, problem = None, str(e)
        if digest is not None and not problem:
            return digest
        # Asked once more with what was wrong. A section still too long is left out when the digest is saved.
        retry = (
            f"{prompt}\n\nYour previous answer was rejected:\n{problem}\nFix it: merge or drop items to fit the limits."
        )
        return MemoryDigest.model_validate(await llm.ainvoke([HumanMessage(retry)]))

    return _in_halves(_digest)


def _over_limit(digest: MemoryDigest) -> str:
    """What's wrong with the profile sections that have too many items; empty when none has."""
    return "\n".join(
        f"Profile section {u.section} has {len(u.items)} items; at most {MAX_ITEMS} are allowed."
        for u in digest.profile_updates
        if u.too_long
    )


def _in_halves(digest: Digester) -> Digester:
    async def _digest(data: DigestInput) -> MemoryDigest:
        try:
            return await digest(data)
        except Exception as e:
            if not too_large(e) or len(data.transcript) < MIN_HALVED_CHARS:
                raise
        first_half, second_half = halves(data.transcript)
        first = await _digest(replace(data, transcript=first_half))
        second = await _digest(_after(data, first, second_half))
        return _joined(first, second)

    return _digest


# The ids the facts the first half's digest found go by in the second one's input, which has them unsaved.
_FOUND = "found-"


def _after(data: DigestInput, first: MemoryDigest, transcript: str) -> DigestInput:
    """The second half's input: the memory as the first half's digest left it."""
    kept = [fact for fact in data.facts if fact.id not in first.outdated_fact_ids]
    found = [Fact(f"{_FOUND}{i}", text) for i, text in enumerate(first.new_facts)]
    before = "\n\n".join(filter(None, [data.previous_summary, first.episode_summary]))
    still_open = [loop for loop in data.open_loops if loop.id not in first.done_loop_ids]
    learned, _ = updated(data.profile, first.profile_updates)
    return DigestInput(before, learned, [*kept, *found], transcript, still_open)


def _joined(first: MemoryDigest, second: MemoryDigest) -> MemoryDigest:
    """One digest of both halves. A fact the first found and the second shows outdated isn't saved."""
    outdated = set(second.outdated_fact_ids)
    found = [text for i, text in enumerate(first.new_facts) if f"{_FOUND}{i}" not in outdated]
    return MemoryDigest(
        episode_summary=f"{first.episode_summary}\n\n{second.episode_summary}",
        profile_updates=[*first.profile_updates, *second.profile_updates],
        new_facts=[*found, *second.new_facts],
        outdated_fact_ids=[
            *first.outdated_fact_ids,
            *(i for i in second.outdated_fact_ids if not i.startswith(_FOUND)),
        ],
        open_items=[*first.open_items, *second.open_items],
        done_loop_ids=[*first.done_loop_ids, *second.done_loop_ids],
    )


def _prompt(data: DigestInput) -> str:
    return _PROMPT.format(
        previous_summary=data.previous_summary or "(none)",
        profile=data.profile.model_dump_json(indent=2),
        facts=render_facts(data.facts),
        open_loops=loops.render(data.open_loops),
        transcript=data.transcript,
    )
