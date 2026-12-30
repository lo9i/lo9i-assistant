"""The plugin router's settings, in /model under the main and worker models: whether a decision model picks the plugins
a message probably needs, which one (a provider and one of the decision models it lists), and how sure it has to be
(core/plugin_router/)."""

from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, Input, Label, Select, Switch

from lo9i.client.daemon_client import ModelApi
from lo9i.core.agent import ModelOption, ModelSettingsError
from lo9i.core.plugin_router.setting import PluginRouterSetting, PluginRouterSettingError
from lo9i_terminal.i18n import t
from lo9i_terminal.tui.daemon_errors import reports_daemon_unavailable


class PluginRouterForm(Vertical):
    def __init__(self, model: ModelApi) -> None:
        super().__init__(id="plugin-router")
        self._model = model

    def compose(self) -> ComposeResult:
        with Horizontal(classes="plugin-router-row"):
            yield Switch(id="plugin-router-enabled")
            yield Label(t("Load the plugins a message needs with a decision model"))
        yield Select[str]([], prompt=t("Provider"), id="plugin-router-provider")
        yield Select[str]([], prompt=t("Decision model"), id="plugin-router-model")
        with Horizontal(classes="plugin-router-row"):
            yield Label(t("Load a plugin from (0 to 1)"))
            yield Input(id="plugin-router-threshold")
        with Horizontal(classes="plugin-router-row"):
            yield Button(t("Save and test"), id="plugin-router-save")
        yield Label("", id="plugin-router-message")

    @reports_daemon_unavailable
    async def on_mount(self) -> None:
        deciding = [(p.name, p.id) for p in await self._model.providers() if p.decides]
        self.query_one("#plugin-router-provider", Select).set_options(deciding)
        await self.reload()

    @reports_daemon_unavailable
    async def reload(self) -> None:
        setting = await self._model.plugin_router()
        self.query_one("#plugin-router-enabled", Switch).value = setting.enabled
        self.query_one("#plugin-router-threshold", Input).value = f"{setting.threshold:g}"
        with self.prevent(Select.Changed):
            self.query_one("#plugin-router-provider", Select).value = setting.provider
        await self._show_models(setting.provider, setting.model)

    @on(Select.Changed, "#plugin-router-provider")
    @reports_daemon_unavailable
    async def _provider_changed(self, event: Select.Changed) -> None:
        if isinstance(event.value, str):
            await self._show_models(event.value, "")

    @on(Button.Pressed, "#plugin-router-save")
    @reports_daemon_unavailable
    async def _save(self) -> None:
        try:
            threshold = float(self.query_one("#plugin-router-threshold", Input).value.strip())
        except ValueError:
            self._say(t("The threshold is a number from 0 to 1, like 0.3."))
            return
        enabled = self.query_one("#plugin-router-enabled", Switch).value
        self._say(t("Testing the decision model…") if enabled else "")
        picked = PluginRouterSetting(enabled, self._picked("provider"), self._picked("model"), threshold)
        try:
            saved = await self._model.set_plugin_router(picked)
        except PluginRouterSettingError as e:
            self._say(str(e))
            return
        self._say(
            t("Saved, but its model didn't answer: {problem}", problem=saved.problem)
            if saved.problem
            else t("Saved. It applies from your next message.")
        )

    async def _show_models(self, provider: str, model: str) -> None:
        """The provider's decision models, on `model`, or on the one to suggest where none is picked."""
        listed = await self._listed(provider)
        options = [(m.name, m.id) for m in listed]
        if model and model not in {m.id for m in listed}:
            options.append((t("{model} (not listed)", model=model), model))
        select = self.query_one("#plugin-router-model", Select)
        select.set_options(options)
        if options:
            select.value = model or options[0][1]

    async def _listed(self, provider: str) -> list[ModelOption]:
        try:
            listed = await self._model.decision_models(provider)
        except ModelSettingsError as e:
            self._say(str(e))
            return []
        if not listed:
            self._say(t("There are no decision models there, such as d1."))
        return listed

    def _say(self, text: str) -> None:
        self.query_one("#plugin-router-message", Label).update(text)

    def _picked(self, key: str) -> str:
        value = self.query_one(f"#plugin-router-{key}", Select).value
        return value if isinstance(value, str) else ""
