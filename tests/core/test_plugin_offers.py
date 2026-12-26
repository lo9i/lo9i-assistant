"""Plugins the agent offers (offer_plugin): the system prompt lists the extras' plugins that aren't
installed, the run waits while the user installs one in the app, and a failed send on a channel that
isn't installed points to the offer."""

import pytest

from lo9i.core.conversation.prompt import build_system_prompt
from lo9i.core.events import ApprovalRequired, Done, ToolFinished, is_plugin_offer
from lo9i.core.mcp import servers
from lo9i.core.mcp.install import FoundServer, ServerField
from lo9i.core.mcp.servers import McpServer
from lo9i.core.repositories import cache, checkout, contents
from lo9i.core.repositories.errors import RepositoryError
from lo9i.core.repositories.known import EXTRAS
from lo9i.core.repositories.source import Source
from lo9i.core.skills import store as skill_store
from lo9i.core.skills.install import FoundSkill
from tests.conftest import collect

_TELEGRAM = FoundServer(
    "telegram",
    "Chat with the assistant on Telegram, and get its messages and reminders there",
    "none",
    [ServerField("TELEGRAM_TOKEN", "Bot token", secret=True, help="https://t.me/BotFather")],
    False,
    channel=True,
)
_SETUP_HINT = " If it isn't set up yet (email accounts, a channel's pairing), open_plugin_setup opens it here."
_NOTES = FoundSkill("notes", "Keep notes in a folder", [])


@pytest.fixture
async def extras(service, monkeypatch):
    """The extras as last read by the update checker; reading them again finds the same commit."""
    await cache.save(service.store, EXTRAS, cache.Listing("c1", [_NOTES], [_TELEGRAM]))

    async def latest_commit(url: str, token: str = "") -> str:
        return "c1"

    monkeypatch.setattr(checkout, "latest_commit", latest_commit)


async def _offered(service, script, channel: str = "web", name: str = "telegram"):
    script.call("offer_plugin", name=name).reply("ok")
    session = await service.session("owner", channel)
    events = await collect(service.send(session, "I want your messages on Telegram"))
    return session, events


async def _install_telegram(service) -> None:
    """What the app's install dialog does: the daemon saves the plugin."""
    await servers.save(service.store, McpServer("telegram", channel_command="uv", source=EXTRAS))


async def test_the_prompt_lists_the_plugins_not_installed(service, extras):
    prompt = await build_system_prompt(service.store, "owner", "", "")
    assert "# Plugins you can offer" in prompt and "offer_plugin" in prompt
    assert f"- telegram: {_TELEGRAM.description}" in prompt and f"- notes: {_NOTES.description}" in prompt
    await _install_telegram(service)
    assert "- telegram:" not in await build_system_prompt(service.store, "owner", "", "")


async def test_a_plugin_installed_from_another_repository_isnt_offered(service, script, extras, tmp_path):
    other = "https://github.com/someone/private-extras"
    await servers.save(service.store, McpServer("telegram", channel_command="uv", source=other))
    prompt = await build_system_prompt(service.store, "owner", "", "")
    assert "- telegram:" not in prompt and "- notes:" in prompt
    (tmp_path / "SKILL.md").write_text(skill_store.text("notes", "My own notes", "Write them down."))
    skill_store.put("notes", tmp_path, Source(other, "notes", "c9"))
    assert "Plugins you can offer" not in await build_system_prompt(service.store, "owner", "", "")
    for name in ("telegram", "notes"):
        _, events = await _offered(service, script, name=name)
        assert events[1].output.startswith(f"{name} is already installed, not from the extras.")
        assert not any(isinstance(e, ApprovalRequired) for e in events)
    # The extras' own state stays "not installed": updates come from the plugin's repository.
    listing = await contents.kept(service.store, EXTRAS)
    assert listing and not any(p.installed for p in [*listing.servers, *listing.skills])


async def test_no_section_before_the_extras_were_read(service):
    assert "Plugins you can offer" not in await build_system_prompt(service.store, "owner", "", "")


async def test_the_run_waits_while_the_user_installs_it_in_the_app(service, script, extras):
    session, events = await _offered(service, script)
    offer = next(e for e in events if isinstance(e, ApprovalRequired))
    assert is_plugin_offer(offer.request)
    assert (offer.request["name"], offer.request["description"]) == ("telegram", _TELEGRAM.description)
    assert offer.request["server"]["fields"][0]["key"] == "TELEGRAM_TOKEN"
    await _install_telegram(service)
    events = await collect(service.resume(session, {offer.interrupt_id: {"installed": True}}))
    assert events[0].output == "telegram is installed." + _SETUP_HINT
    assert isinstance(events[-1], Done)


async def test_an_installed_email_plugin_points_to_its_setup(service, script, extras):
    gmail = FoundServer("gmail", "Send and read Gmail", "none", [], False, email=True)
    await cache.save(service.store, EXTRAS, cache.Listing("c1", [_NOTES], [_TELEGRAM, gmail]))
    session, events = await _offered(service, script, name="gmail")
    offer = next(e for e in events if isinstance(e, ApprovalRequired))
    gmail_provider = {"id": "gmail", "name": "Gmail", "host": "smtp.gmail.com", "port": 587, "imap_host": "i"}
    await servers.save(service.store, McpServer("gmail", email_providers=[gmail_provider], source=EXTRAS))
    events = await collect(service.resume(session, {offer.interrupt_id: {"installed": True}}))
    assert events[0].output == "gmail is installed." + _SETUP_HINT


async def test_what_counts_is_whats_installed_not_the_answer(service, script, extras):
    session, events = await _offered(service, script)
    offer = next(e for e in events if isinstance(e, ApprovalRequired))
    events = await collect(service.resume(session, {offer.interrupt_id: {"installed": True}}))
    assert events[0] == ToolFinished("offer_plugin", "The user didn't install telegram.")


async def test_chat_channels_point_to_the_app_and_unknown_names_list_the_plugins(service, script, extras):
    _, events = await _offered(service, script, channel="telegram")
    assert "Not offered: telegram can't show the install" in events[1].output
    assert not any(isinstance(e, ApprovalRequired) for e in events)
    _, events = await _offered(service, script, name="whatsapp")
    assert events[1].output == "The extras have no plugin named whatsapp. They have: notes, telegram."
    await _install_telegram(service)
    _, events = await _offered(service, script)
    assert events[1].output.startswith("telegram is installed.")


async def test_the_extras_unreachable_and_never_read(service, script, monkeypatch):
    async def latest_commit(url: str, token: str = "") -> str:
        raise RepositoryError("Couldn't reach GitHub")

    monkeypatch.setattr(checkout, "latest_commit", latest_commit)
    _, events = await _offered(service, script)
    assert events[1].output == "The extras can't be read right now: Couldn't reach GitHub"


async def test_a_failed_send_on_a_channel_not_installed_points_to_the_offer(service, script, extras):
    script.call("send_message", text="Stretch!", channel="telegram").reply("ok")
    events = await collect(service.send(await service.session("owner", "cli"), "remind me on Telegram"))
    assert events[1].output == "telegram isn't installed. Offer it to the user with offer_plugin."
    script.call("send_message", text="Stretch!", channel="fax").reply("ok")
    events = await collect(service.send(await service.session("owner", "cli"), "fax me"))
    assert events[1].output.startswith("Can't send on fax right now")


async def test_the_setup_opens_in_the_conversation_and_tells_what_it_left(service, script, extras, monkeypatch):
    from lo9i.core.events import is_plugin_setup
    from lo9i.core.integrations.email import smtp

    async def verify(config):
        pass

    monkeypatch.setattr(smtp, "verify", verify)
    gmail = FoundServer("gmail", "Send and read Gmail", "none", [], False, email=True)
    await cache.save(service.store, EXTRAS, cache.Listing("c1", [_NOTES], [_TELEGRAM, gmail]))
    gmail_provider = {"id": "gmail", "name": "Gmail", "host": "smtp.gmail.com", "port": 587, "imap_host": "i"}
    await servers.save(service.store, McpServer("gmail", email_providers=[gmail_provider], source=EXTRAS))
    script.call("open_plugin_setup", name="gmail").reply("ok")
    session = await service.session("owner", "web")
    events = await collect(service.send(session, "set up my Gmail"))
    setup = next(e for e in events if isinstance(e, ApprovalRequired))
    assert is_plugin_setup(setup.request) and setup.request["server"]["email"]
    await service.add_email_account("", "smtp.gmail.com", 587, "me@gmail.com", "pw", "me@gmail.com", plugin="gmail")
    events = await collect(service.resume(session, {setup.interrupt_id: {"done": True}}))
    assert events[0].output == "The user closed gmail's setup. Its email accounts: me@gmail.com."


async def test_the_setup_opens_a_plugins_settings_when_its_installed_version_has_fields(service, script, extras):
    from lo9i.core.events import is_plugin_setup

    weather = FoundServer("weather", "Weather", "stdio", [], False, installed=True)
    await cache.save(service.store, EXTRAS, cache.Listing("c1", [_NOTES], [_TELEGRAM, weather]))
    record = McpServer("weather", command="weather-mcp", env={"WEATHER_KEY": ""}, source=EXTRAS)
    await servers.save(service.store, record)
    script.call("open_plugin_setup", name="weather").reply("ok")
    events = await collect(service.send(await service.session("owner", "web"), "change my weather key"))
    assert events[1].output.startswith("weather has nothing to set up here.")
    # Installed with a field of its own (its keys), it has settings to open.
    await servers.save(service.store, McpServer("weather", command="weather-mcp", source=EXTRAS, keys=["WEATHER_KEY"]))
    script.call("open_plugin_setup", name="weather").reply("ok")
    session = await service.session("owner", "web")
    events = await collect(service.send(session, "change my weather key"))
    setup = next(e for e in events if isinstance(e, ApprovalRequired))
    assert is_plugin_setup(setup.request)
    events = await collect(service.resume(session, {setup.interrupt_id: {"done": True}}))
    assert events[0].output == "The user closed weather's setup. Settings they saved apply now."


async def test_the_setup_needs_an_installed_plugin_with_something_to_set_up(service, script, extras):
    script.call("open_plugin_setup", name="telegram").reply("ok")
    events = await collect(service.send(await service.session("owner", "web"), "pair telegram"))
    assert events[1].output == "telegram isn't an installed plugin. Offer it with offer_plugin first."
    await _install_telegram(service)
    script.call("open_plugin_setup", name="telegram").reply("ok")
    events = await collect(service.send(await service.session("owner", "telegram"), "pair"))
    assert events[1].output.startswith("Not opened: telegram can't show it.")


_GMAIL_YAML = (
    "description: Send and read Gmail\n"
    "email:\n  - {id: gmail, name: Gmail, host: smtp.gmail.com, port: 587, imap_host: imap.gmail.com}\n"
)
_CUSTOM_YAML = (
    "description: Send and read mail on any other server, such as your own domain\n"
    "email:\n  - {id: custom, name: Other server, custom: true}\n"
)


@pytest.fixture
async def mail_extras(service, isolated_settings, monkeypatch):
    """The extras with two mail providers, as GitHub would serve them."""
    import shutil

    remote = isolated_settings / "remote" / "communications" / "email"
    for name, text in (("gmail", _GMAIL_YAML), ("custom-email", _CUSTOM_YAML)):
        (remote / name).mkdir(parents=True)
        (remote / name / "server.yaml").write_text(text)

    async def fetch(url, dest, token=""):
        shutil.copytree(isolated_settings / "remote", dest)
        return "c1"

    async def latest_commit(url: str, token: str = "") -> str:
        return "c1"

    monkeypatch.setattr(checkout, "_fetch", fetch)
    monkeypatch.setattr(checkout, "latest_commit", latest_commit)


async def test_set_up_email_asks_the_provider_installs_it_and_opens_its_accounts(
    service, script, mail_extras, monkeypatch
):
    from lo9i.core.events import is_plugin_setup, is_question
    from lo9i.core.integrations.email import smtp

    async def verify(config):
        pass

    monkeypatch.setattr(smtp, "verify", verify)
    script.call("set_up_email").reply("ok")
    session = await service.session("owner", "web")
    events = await collect(service.send(session, "email Ana"))
    question = next(e for e in events if isinstance(e, ApprovalRequired))
    assert is_question(question.request) and question.request["options"] == ["Mail on any other server", "Gmail"]
    events = await collect(service.resume(session, {question.interrupt_id: {"choices": ["Gmail"]}}))
    setup = next(e for e in events if isinstance(e, ApprovalRequired))
    assert is_plugin_setup(setup.request) and setup.request["name"] == "gmail"
    assert [p.plugin for p in await service.email_providers()] == ["gmail"]  # installed, nothing asked
    await service.add_email_account("", "smtp.gmail.com", 587, "me@gmail.com", "pw", "me@gmail.com", plugin="gmail")
    events = await collect(service.resume(session, {setup.interrupt_id: {"done": True}}))
    assert events[0].output == "The user closed gmail's setup. Its email accounts: me@gmail.com."


async def test_set_up_email_skipped_or_from_a_chat_channel(service, script, mail_extras):
    script.call("set_up_email").reply("ok")
    session = await service.session("owner", "web")
    events = await collect(service.send(session, "email Ana"))
    question = next(e for e in events if isinstance(e, ApprovalRequired))
    events = await collect(service.resume(session, {question.interrupt_id: {"choices": None}}))
    assert events[0].output == "The user didn't pick a provider."
    assert await service.email_providers() == []
    script.call("set_up_email").reply("ok")
    events = await collect(service.send(await service.session("owner", "telegram"), "email Ana"))
    assert events[1].output.startswith("Not here: telegram can't show it.")


async def test_email_tools_point_to_set_up_email_without_an_account(service, script):
    script.call("send_email", to=["ana@example.com"], subject="Hi", body="Hello").reply("ok")
    events = await collect(service.send(await service.session("owner", "web"), "email Ana"))
    assert events[1].output.startswith("No email account is connected. Call set_up_email")
