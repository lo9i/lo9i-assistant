"""Whether the plugin router runs, the decision model it asks (a provider and one of its models, picked as the main and
worker models are) and how sure that one has to be. Set in Settings → Model (/model), one Store record; off until the
user turns it on. Where the provider is comes from the provider's own fields (core/agent/plugin_router.py)."""

from dataclasses import asdict, dataclass, fields, replace

from langgraph.store.base import BaseStore

from lo9i.core.i18n import said
from lo9i.core.llm.providers import provider

_NAMESPACE = ("settings",)
_KEY = "plugin_router"


@dataclass(frozen=True)
class PluginRouterSetting:
    enabled: bool = False
    # One with decision models (ModelProvider.decides).
    provider: str = "ollama"
    # "" until one is picked.
    model: str = ""
    # From 0 to 1: a plugin at least this likely to be needed is loaded.
    threshold: float = 0.3


DEFAULT = PluginRouterSetting()


class PluginRouterSettingError(ValueError):
    """A provider without decision models, no model picked to turn it on, or a threshold outside 0 to 1."""


async def load(store: BaseStore) -> PluginRouterSetting:
    item = await store.aget(_NAMESPACE, _KEY)
    if item is None:
        return DEFAULT
    known = {f.name for f in fields(PluginRouterSetting)}
    return replace(DEFAULT, **{k: v for k, v in item.value.items() if k in known})


async def save(store: BaseStore, setting: PluginRouterSetting) -> PluginRouterSetting:
    """Raises PluginRouterSettingError."""
    cleaned = replace(setting, model=setting.model.strip())
    _check(cleaned)
    await store.aput(_NAMESPACE, _KEY, asdict(cleaned))
    return cleaned


def _check(setting: PluginRouterSetting) -> None:
    known = provider(setting.provider)
    if known is None or not known.decides:
        raise PluginRouterSettingError(said("{provider} has no decision models.", provider=setting.provider))
    if setting.enabled and not setting.model:
        raise PluginRouterSettingError(said("Pick a decision model first."))
    if not 0 <= setting.threshold <= 1:
        raise PluginRouterSettingError(said("The threshold goes from 0 to 1."))
