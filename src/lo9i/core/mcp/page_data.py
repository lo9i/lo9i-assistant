"""Whose data a plugin's page shows (`own_data:` in its server.yaml's `page:` section): true when what it tells the
assistant about itself with a question from its Ask card (docs/ask-card.md) is only the user's own, so it's given as
the user's words are and the question runs as one written in Chat. Without it, that's data from outside
(core/untrusted.py): a page may show what others name, like a Wi-Fi network.

It's read from the plugin's installed folder each time, so a plugin installed before it declared it has it once it's
updated. An older daemon doesn't know it and goes on asking, so it needs no format of its own."""

import asyncio
import logging

import yaml

from lo9i.core.i18n import said
from lo9i.core.mcp import folders
from lo9i.core.repositories.folders import SERVER_FILE

logger = logging.getLogger(__name__)


def parse(value: object) -> bool:
    """Raises ValueError for anything but true or false."""
    if value is None:
        return False
    if not isinstance(value, bool):
        raise ValueError(said("its page's own_data must be true or false"))
    return value


async def is_own(plugin: str) -> bool:
    """Whether the plugin installed here says its page shows only the user's own data."""
    return await asyncio.to_thread(_declared, plugin)


def _declared(plugin: str) -> bool:
    """False for a server.yaml that isn't there (a server added by hand) or can't be read, which is logged."""
    try:
        data = yaml.safe_load((folders.code(plugin) / SERVER_FILE).read_text(encoding="utf-8")) or {}
        return parse(data.get("page", {}).get("own_data"))
    except FileNotFoundError:
        return False
    except (OSError, yaml.YAMLError, AttributeError, ValueError) as e:
        logger.warning("Couldn't read whose data %s's page shows: %s", plugin, e)
        return False
