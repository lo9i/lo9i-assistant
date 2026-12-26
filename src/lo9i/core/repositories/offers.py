"""Plugins the agent can offer the user (core/tools/plugins.py): what the assistant's extras have that
isn't installed here. Read from the listing kept between downloads (core/repositories/cache.py), which
the update checker refreshes daily, so building the system prompt never reaches the network."""

import asyncio
from dataclasses import dataclass

from langgraph.store.base import BaseStore

from lo9i.core.mcp import servers
from lo9i.core.mcp.install import FoundServer
from lo9i.core.repositories import contents
from lo9i.core.repositories.contents import RepositoryContents
from lo9i.core.repositories.errors import RepositoryError
from lo9i.core.repositories.known import EXTRAS
from lo9i.core.skills import store as skill_store
from lo9i.core.skills.install import FoundSkill


@dataclass(frozen=True)
class Offer:
    name: str
    description: str


async def offerable(store: BaseStore) -> list[Offer]:
    """The extras' plugins not installed here, from the extras or anywhere else, as last read; none if they
    were never read."""
    kept = await contents.kept(store, EXTRAS)
    if kept is None:
        return []
    installed = await installed_names(store)
    return [Offer(p.name, p.description) for p in _plugins(kept) if p.name not in installed]


async def installed_names(store: BaseStore) -> set[str]:
    """Every MCP server and installed skill here, whatever repository it came from: a listing's `installed` only
    says what came from that repository, which is where its updates come from."""
    skills = await asyncio.to_thread(skill_store.saved_skills)
    return {s.name for s in await servers.load_all(store)} | {s.name for s in skills if s.plugin}


async def find(store: BaseStore, name: str) -> FoundServer | FoundSkill | None:
    """The plugin named `name`, from the kept listing or, when that doesn't have it, the extras
    themselves. Raises RepositoryError when they can't be read."""
    kept = await contents.kept(store, EXTRAS)
    found = _named(kept, name) if kept else None
    return found or _named(await contents.browse(store, EXTRAS), name)


async def names(store: BaseStore) -> list[str]:
    """Every plugin the extras have, as last read; empty when they can't be read either."""
    try:
        listing = await contents.kept(store, EXTRAS) or await contents.browse(store, EXTRAS)
    except RepositoryError:
        return []
    return sorted(p.name for p in _plugins(listing))


async def email_providers(store: BaseStore) -> list[FoundServer]:
    """The extras' mail provider plugins, installed or not. Raises RepositoryError when they can't be read."""
    listing = await contents.kept(store, EXTRAS) or await contents.browse(store, EXTRAS)
    return [s for s in listing.servers if s.email]


def _plugins(listing: RepositoryContents) -> list[FoundServer | FoundSkill]:
    return [*listing.servers, *listing.skills]


def _named(listing: RepositoryContents, name: str) -> FoundServer | FoundSkill | None:
    return next((p for p in _plugins(listing) if p.name == name), None)
