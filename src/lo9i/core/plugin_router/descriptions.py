"""What each plugin or group of tools is for, as the router asks about it: the description of the skill that comes
with it, which says when to use it; else its server.yaml's; else, for one of the assistant's own groups, the line in
prompts/plugin_router_groups.md; else, for a server added by hand, its tools' names."""

from lo9i.core.conversation import prompts
from lo9i.core.mcp.install import installed_description
from lo9i.core.plugin_loading import Catalog
from lo9i.core.skills import store as skills


def describe(catalog: Catalog) -> dict[str, str]:
    """By plugin or group. Reads files, so call it off the event loop."""
    # A group is listed over a server of the same name (core/plugin_tools.py).
    known = {skill.server: skill.description for skill in skills.list_skills() if skill.server} | _groups()
    return {name: known.get(name) or installed_description(name) or _by_tools(name, catalog) for name in catalog}


def _groups() -> dict[str, str]:
    lines = prompts.load("plugin_router_groups").splitlines()
    return {name: text for name, _, text in (line.partition(": ") for line in lines)}


def _by_tools(name: str, catalog: Catalog) -> str:
    return f"{name} ({', '.join(catalog[name])})"
