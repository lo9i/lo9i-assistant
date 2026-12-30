"""Whether the plugin router runs, where its Ollama is, the model it asks and how sure that one has to be. Set in
Settings → Model (/model), one Store record; off until the user turns it on."""

from dataclasses import asdict, dataclass, replace

from langgraph.store.base import BaseStore

from lo9i.core.i18n import said

_NAMESPACE = ("settings",)
_KEY = "plugin_router"


@dataclass(frozen=True)
class PluginRouterSetting:
    enabled: bool = False
    # Ollama's address.
    url: str = "http://localhost:11434"
    # A decision model pulled there.
    model: str = "d1"
    # From 0 to 1: a plugin at least this likely to be needed is loaded.
    threshold: float = 0.3


DEFAULT = PluginRouterSetting()


class PluginRouterSettingError(ValueError):
    """An address that isn't one, no model, or a threshold outside 0 to 1."""


async def load(store: BaseStore) -> PluginRouterSetting:
    item = await store.aget(_NAMESPACE, _KEY)
    return PluginRouterSetting(**{**asdict(DEFAULT), **item.value}) if item else DEFAULT


async def save(store: BaseStore, setting: PluginRouterSetting) -> PluginRouterSetting:
    """Raises PluginRouterSettingError."""
    cleaned = replace(setting, url=setting.url.strip().rstrip("/"), model=setting.model.strip())
    _check(cleaned)
    await store.aput(_NAMESPACE, _KEY, asdict(cleaned))
    return cleaned


def _check(setting: PluginRouterSetting) -> None:
    if not setting.url.startswith(("http://", "https://")):
        raise PluginRouterSettingError(said("The URL must start with https:// or http://."))
    if not setting.model:
        raise PluginRouterSettingError(said("Enter the decision model."))
    if not 0 <= setting.threshold <= 1:
        raise PluginRouterSettingError(said("The threshold goes from 0 to 1."))
