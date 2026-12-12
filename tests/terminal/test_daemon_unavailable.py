"""The app keeps running when the daemon can't be reached: the error shows as a notification."""

from dataclasses import replace

from textual.widgets import Button

from lo9i.client import DaemonUnavailableError
from lo9i.core.agent import ChannelStatus, FoundServer, SetupItem
from lo9i_terminal.tui.screens import PluginsSection, ProfileSection
from tests.terminal.conftest import section_shown, wait_for, wait_for_section

_DOWN = "Can't reach the daemon."


async def _unavailable(*args, **kwargs):
    raise DaemonUnavailableError(_DOWN)


def _reported(app) -> bool:
    return any(_DOWN in n.message for n in app._notifications)


async def test_a_screen_button_reports_it(app, client):
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.click("#prompt")
        client.channels.items["telegram"] = ChannelStatus(
            "telegram", True, True, [SetupItem("action", "New pairing code", "new_pairing_code")]
        )
        telegram = FoundServer("telegram", "", "none", [], True, channel=True, installed=True)
        client.repositories.more = [replace(telegram, category="communications/chat")]
        await pilot.press(*"/plugins", "enter")
        await wait_for(
            pilot, lambda: section_shown(app, PluginsSection) is not None and app.screen.query(".channel-action")
        )
        client.channels.press = _unavailable
        app.screen.query_one(".channel-action", Button).press()
        await wait_for(pilot, lambda: _reported(app))
        assert section_shown(app, PluginsSection) is not None


async def test_a_background_event_reports_it(app, client):
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.click("#prompt")
        await pilot.press(*"/profile", "enter")
        await wait_for_section(pilot, app, ProfileSection)
        client.memory.snapshot = _unavailable
        await client.bus.put(("memory", {}))
        await wait_for(pilot, lambda: _reported(app))
        assert app.is_running


async def test_a_command_reports_it(app, client):
    client.new_thread = _unavailable
    async with app.run_test() as pilot:
        await pilot.click("#prompt")
        await pilot.press(*"/clear", "enter")
        await wait_for(pilot, lambda: _reported(app))
        assert app.is_running
