"""/devices: pair a browser with a code, see devices and their passkeys, remove those, revoke one after
confirming."""

from textual.widgets import Button, Markdown

from lo9i.client import clipboard
from lo9i_terminal.tui.screens import ConfirmScreen, DevicesScreen
from tests.terminal.conftest import wait_for


async def test_pair_a_browser_and_revoke_a_device(app, client, monkeypatch):
    copied: list[str] = []

    async def copy(text):
        copied.append(text)
        return True

    monkeypatch.setattr(clipboard, "copy", copy)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.click("#prompt")
        await pilot.press(*"/devices", "enter")
        await wait_for(pilot, lambda: isinstance(app.screen, DevicesScreen))
        screen = app.screen

        def body() -> str:
            return screen.query_one("#device-body", Markdown).source

        await wait_for(pilot, lambda: "203.0.113.7" in body())
        assert not screen.query_one("#copy").display
        screen.query_one("#pair", Button).press()
        await wait_for(pilot, lambda: "K7QM-2XPD" in body() and screen.query_one("#copy").display)
        screen.query_one("#copy", Button).press()
        await wait_for(pilot, lambda: copied == ["K7QM-2XPD"] and app.clipboard == "K7QM-2XPD")
        screen.query_one("#revoke", Button).press()
        await wait_for(pilot, lambda: isinstance(app.screen, ConfirmScreen))
        await pilot.press("y")
        await wait_for(pilot, lambda: client.devices.items == [] and "No devices paired yet" in body())
        assert not screen.query_one("#revoke").display


async def test_a_devices_passkeys_show_with_it_and_are_removed_after_confirming(app, client):
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.click("#prompt")
        await pilot.press(*"/devices", "enter")
        await wait_for(pilot, lambda: isinstance(app.screen, DevicesScreen))
        screen = app.screen

        def body() -> str:
            return screen.query_one("#device-body", Markdown).source

        await wait_for(pilot, lambda: "Passkeys" in body() and "synced" in body())
        screen.query_one("#remove-passkeys", Button).press()
        await wait_for(pilot, lambda: isinstance(app.screen, ConfirmScreen))
        await pilot.press("y")
        await wait_for(pilot, lambda: client.devices.keys == [] and "No passkeys" in body())
        assert not screen.query_one("#remove-passkeys").display
        assert [d.id for d in client.devices.items] == ["d1"]


async def test_a_device_is_marked_as_this_computers_browser_and_unmarked(app, client):
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.click("#prompt")
        await pilot.press(*"/devices", "enter")
        await wait_for(pilot, lambda: isinstance(app.screen, DevicesScreen))
        screen = app.screen

        def body() -> str:
            return screen.query_one("#device-body", Markdown).source

        await wait_for(pilot, lambda: "asks you on a chat channel" in body())
        screen.query_one("#this-computer", Button).press()
        await wait_for(pilot, lambda: client.devices.items[0].this_computer and "it's you" in body())
        assert str(screen.query_one("#this-computer", Button).label) == "Not this computer's browser"
        screen.query_one("#this-computer", Button).press()
        await wait_for(pilot, lambda: not client.devices.items[0].this_computer)
