"""The model from any client: which provider, its values (keys, URLs) and models the assistant
uses. Set in the app, it overrides .env and applies at once: the graph (with its summarizer),
digester, titler and Home's builder are rebuilt, and runs already going finish on the model they started
with. A provider's package is installed the first time it's chosen. Secret values never leave the daemon."""

import asyncio
import logging
from dataclasses import dataclass, replace

from langchain_core.messages import HumanMessage
from langgraph.store.base import BaseStore

from lo9i.core.agent.base import ServiceBase
from lo9i.core.conversation.digest import build_digester
from lo9i.core.conversation.dispatch import build_classifier
from lo9i.core.conversation.summary import build_summarizer
from lo9i.core.conversation.titles import build_titler
from lo9i.core.graph import build_graph
from lo9i.core.home.builder import build_section_builder
from lo9i.core.i18n import message, said
from lo9i.core.llm import build_llm, choice, packages
from lo9i.core.llm.choice import ModelChoice
from lo9i.core.llm.listing import ModelListError, ModelOption, available
from lo9i.core.llm.packages import PackageError
from lo9i.core.llm.providers import PROVIDERS, ModelProvider, ProviderField, provider
from lo9i.core.plugin_router import setting as plugin_router_setting
from lo9i.core.plugin_router.setting import PluginRouterSetting
from lo9i.core.proactive.writing import build_proactive_models
from lo9i.core.secret_store import SecretBox
from lo9i.core.subagent import build_subagents
from lo9i.core.usage.meter import TokenMeter

__all__ = [
    "ModelMixin",
    "ModelOption",
    "ModelProvider",
    "ModelSettingsError",
    "ModelStatus",
    "ProviderField",
    "usable_choice",
]

logger = logging.getLogger(__name__)

_CHECK_SECONDS = 60


class ModelSettingsError(Exception):
    """The settings are incomplete, or a model didn't answer with them. The text says which."""


@dataclass
class ModelStatus:
    """What a client shows. Says which secret values are set, never the values."""

    # app: set in the app. env: from .env.
    source: str
    provider: str
    model: str
    worker_model: str
    # The values that aren't secret, like a server URL.
    values: dict[str, str]
    # The secret values that are set, by key.
    secrets_set: list[str]


class ModelMixin(ServiceBase):
    def model_providers(self) -> list[ModelProvider]:
        """Every provider, saying whether its package is installed yet."""
        return [replace(p, installed=packages.installed(p)) for p in PROVIDERS]

    async def model_status(self) -> ModelStatus:
        return _status(self._model, await choice.saved(self._storage.store, self.secrets) is not None)

    async def set_model(self, provider_id: str, values: dict[str, str], model: str, worker_model: str) -> ModelStatus:
        """Install the provider's package if needed, check that both models answer, then save and
        use them. An empty secret keeps the current one when the provider stays the same. Raises
        ModelSettingsError."""
        known = provider(provider_id)
        if known is None:
            raise ModelSettingsError(said("Unknown provider {provider_id}.", provider_id=provider_id))
        new = ModelChoice(known.id, model.strip(), worker_model.strip(), self._values(known, values))
        check_fields(known, new)
        if not new.model or not new.worker_model:
            raise ModelSettingsError(said("Enter both models: the main one and the worker."))
        await ensure_package(known)
        await check_answers(new, [new.model, new.worker_model], TokenMeter(self._storage.usage, "check"))
        await choice.save(self._storage.store, self.secrets, new)
        self._use_model(new)
        await self._windows.of(new)  # Learned now, with the values just checked.
        await self.mcp.reload()  # plugins using the model's login get the new one (core/mcp/logins.py)
        return _status(new, saved=True)

    def _values(self, known: ModelProvider, given: dict[str, str]) -> dict[str, str]:
        """The provider's fields from what was given; a secret left empty keeps the saved one."""
        same = self._model.provider == known.id
        values = {}
        for f in known.fields:
            value = given.get(f.key, "").strip()
            if not value and f.secret and same:
                value = self._model.values.get(f.key, "")
            if value:
                values[f.key] = value
        return values

    async def plugin_router_setting(self) -> PluginRouterSetting:
        return await plugin_router_setting.load(self._storage.store)

    async def set_plugin_router_setting(self, setting: PluginRouterSetting) -> PluginRouterSetting:
        """Applies from the next message. Raises PluginRouterSettingError."""
        return await plugin_router_setting.save(self._storage.store, setting)

    async def available_models(self, provider_id: str, values: dict[str, str]) -> list[ModelOption]:
        """The models the provider offers for these values (a secret left empty uses the saved one),
        to pick from; empty when the provider can't list them. Raises ModelSettingsError."""
        known = provider(provider_id)
        if known is None:
            raise ModelSettingsError(said("Unknown provider {provider_id}.", provider_id=provider_id))
        try:
            return await available(known.id, self._values(known, values))
        except ModelListError as e:
            raise ModelSettingsError(message(e)) from e

    async def reset_model(self) -> ModelStatus:
        """Forget the app's choice and use .env's again."""
        await choice.clear(self._storage.store)
        self._use_model(choice.from_env())
        await self.mcp.reload()
        return _status(self._model, saved=False)

    def _use_model(self, model: ModelChoice) -> None:
        self._model = model
        self._digester = build_digester(model, self._storage.usage)
        self._titler = build_titler(model, self._storage.usage)
        self._graph = build_graph(
            self._storage,
            model,
            build_summarizer(model, self._storage.usage),
            self._plugin_tools,
            self.secrets,
            self._plugin_router,
        )
        self._subagents = build_subagents(self._storage, model, self._plugin_tools, self._windows)
        self._classify = build_classifier(model, self._storage.usage)
        self._home_builder = build_section_builder(self._storage, model, self._plugin_tools)
        self._proactive_models = build_proactive_models(self._storage, model)


async def usable_choice(store: BaseStore, secrets: SecretBox) -> ModelChoice:
    """The model to start with: the saved choice, its package installed again if it went missing (a
    reinstall), or .env's if that fails."""
    current = await choice.current(store, secrets)
    known = provider(current.provider)
    if known is None:
        return choice.from_env()
    try:
        await packages.ensure(known)
    except PackageError as e:
        logger.error("Can't use %s (%s); using the model from .env until it's fixed in the app.", known.name, e)
        return choice.from_env()
    return current


def check_fields(known: ModelProvider, new: ModelChoice) -> None:
    """Raises ModelSettingsError for a required field left empty."""
    missing = next((f for f in known.fields if f.required and not new.values.get(f.key)), None)
    if missing is not None:
        raise ModelSettingsError(said("Enter the {label}.", label=missing.label))


async def ensure_package(known: ModelProvider) -> None:
    """Installs the provider's package if it isn't yet. Raises ModelSettingsError."""
    try:
        await packages.ensure(known)
    except PackageError as e:
        raise ModelSettingsError(message(e)) from e


async def check_answers(new: ModelChoice, models: list[str], meter: TokenMeter) -> None:
    """One short request to each model, so a wrong key or model id is caught before it's used."""
    for model in dict.fromkeys(models):
        try:
            async with asyncio.timeout(_CHECK_SECONDS):
                await build_llm(new, model).ainvoke([HumanMessage("Reply with OK.")], config={"callbacks": [meter]})
        except Exception as e:
            raise ModelSettingsError(said("{model} didn't answer: {reason}", model=model, reason=_reason(e))) from e


def _reason(error: Exception) -> str:
    text = str(error).strip() or type(error).__name__
    return text if len(text) <= 300 else text[:300] + "…"


def _status(model: ModelChoice, saved: bool) -> ModelStatus:
    secret = choice.secret_keys(model)
    return ModelStatus(
        source="app" if saved else "env",
        provider=model.provider,
        model=model.model,
        worker_model=model.worker_model,
        values={k: v for k, v in model.values.items() if k not in secret},
        secrets_set=sorted(k for k in model.values if k in secret and model.values[k]),
    )
