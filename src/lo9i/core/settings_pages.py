"""The web app's Settings pages, which have the Ask card as plugins' pages do (docs/ask-card.md): each tab's id, as the
app names it (lib/ui/settings/SettingsTabs.svelte), and its name. As a page with a conversation of its own it's
`settings:<tab>`, which no plugin can be named, since a plugin's name has no colon (core/mcp/servers.py)."""

_PREFIX = "settings:"

TABS = {
    "general": "General",
    "memory": "About you",
    "model": "Model",
    "context": "Context",
    "audio": "Audio",
    "plugins": "Plugins",
    "mcp": "MCP servers",
    "skills": "Skills",
    "system": "System",
    "clients": "Clients",
    "devices": "Devices",
    "usage": "Usage",
    "logs": "Logs",
    "doctor": "Health",
}


def is_one(page: str) -> bool:
    """Whether it's named as a Settings page, known or not."""
    return page.startswith(_PREFIX)


def name_of(page: str) -> str | None:
    """The page's name in English, None for one Settings doesn't have."""
    return TABS.get(page.removeprefix(_PREFIX)) if is_one(page) else None
