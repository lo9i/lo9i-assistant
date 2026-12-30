"""The plugin router's settings, in /model: whether a decision model on the user's Ollama picks the plugins a message
probably needs, where it is, and how sure it has to be (core/plugin_router/)."""

from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, Input, Label, Switch

from lo9i.client.daemon_client import ModelApi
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
            yield Label(t("Load the plugins a message needs with a local model (Ollama)"))
        for key, label in (
            ("url", t("Ollama's address")),
            ("model", t("Decision model")),
            ("threshold", t("Load a plugin from (0 to 1)")),
        ):
            with Horizontal(classes="plugin-router-row"):
                yield Label(label)
                yield Input(id=f"plugin-router-{key}")
        with Horizontal(classes="plugin-router-row"):
            yield Button(t("Save"), id="plugin-router-save")
            yield Label("", id="plugin-router-message")

    @reports_daemon_unavailable
    async def on_mount(self) -> None:
        await self.reload()

    @reports_daemon_unavailable
    async def reload(self) -> None:
        self._show(await self._model.plugin_router())

    @on(Button.Pressed, "#plugin-router-save")
    @reports_daemon_unavailable
    async def _save(self) -> None:
        message = self.query_one("#plugin-router-message", Label)
        try:
            threshold = float(self._input("threshold").value.strip())
        except ValueError:
            message.update(t("The threshold is a number from 0 to 1, like 0.3."))
            return
        enabled = self.query_one("#plugin-router-enabled", Switch).value
        typed = PluginRouterSetting(enabled, self._input("url").value, self._input("model").value, threshold)
        try:
            self._show(await self._model.set_plugin_router(typed))
            message.update(t("Saved. It applies from your next message."))
        except PluginRouterSettingError as e:
            message.update(str(e))

    def _show(self, setting: PluginRouterSetting) -> None:
        self.query_one("#plugin-router-enabled", Switch).value = setting.enabled
        self._input("url").value = setting.url
        self._input("model").value = setting.model
        self._input("threshold").value = f"{setting.threshold:g}"

    def _input(self, key: str) -> Input:
        return self.query_one(f"#plugin-router-{key}", Input)
