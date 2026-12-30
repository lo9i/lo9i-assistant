"""The plugin router's setting from any client (core/plugin_router/): on or off, its decision model, picked from those
its provider lists, and the threshold. The provider's address is the one it has as the main model's or a backup's
provider, never one of the router's own."""

from collections.abc import Mapping
from dataclasses import dataclass

from lo9i.core.agent.base import ServiceBase
from lo9i.core.agent.model import ModelSettingsError
from lo9i.core.i18n import message
from lo9i.core.llm import backups, ollama
from lo9i.core.llm.listing import ModelListError, ModelOption, deciding
from lo9i.core.plugin_router import decisions, setting
from lo9i.core.plugin_router.decisions import DecisionError, DecisionModel
from lo9i.core.plugin_router.setting import PluginRouterSetting

__all__ = ["PluginRouterMixin", "PluginRouterSaved"]


@dataclass
class PluginRouterSaved:
    setting: PluginRouterSetting
    # Why its model didn't answer when it was tried, once turned on; "" when it did. It's saved all the same: until
    # the model answers, plugins load when they're asked for.
    problem: str = ""


class PluginRouterMixin(ServiceBase):
    async def plugin_router_setting(self) -> PluginRouterSetting:
        return await setting.load(self._storage.store)

    async def decision_models(self, provider_id: str) -> list[ModelOption]:
        """The provider's decision models, the one to suggest first. Raises ModelSettingsError."""
        try:
            return await deciding(provider_id, await self._provider_values(provider_id))
        except ModelListError as e:
            raise ModelSettingsError(message(e)) from e

    async def set_plugin_router_setting(self, new: PluginRouterSetting) -> PluginRouterSaved:
        """Applies from the next message. Raises PluginRouterSettingError."""
        saved = await setting.save(self._storage.store, new)
        return PluginRouterSaved(saved, await self._problem(saved) if saved.enabled else "")

    async def _problem(self, saved: PluginRouterSetting) -> str:
        try:
            await decisions.check(await self._decision_model(saved))
        except DecisionError as e:
            return message(e)
        return ""

    async def _decision_model(self, chosen: PluginRouterSetting) -> DecisionModel:
        """The model the router asks, where its provider is."""
        return DecisionModel(ollama.address(await self._provider_values(chosen.provider)), chosen.model)

    async def _provider_values(self, provider_id: str) -> Mapping[str, str]:
        """The provider's fields as the user set them for the main model, else for a backup; empty otherwise."""
        if self._model.provider == provider_id:
            return self._model.values
        saved = await backups.load(self._storage.store, self.secrets)
        return next((b.values for b in saved if b.provider == provider_id), {})
