"""The daemon API through DaemonClient, served in-process (no socket needed)."""

import asyncio
import json
import os
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest

from lo9i.client.daemon_client import DaemonClient
from lo9i.core import conversations, notifications
from lo9i.core.agent import (
    ConversationError,
    HomeSection,
    HomeSectionsError,
    InvalidNameError,
    InvalidSearchKeyError,
    LanguageError,
    McpServer,
    ModelOption,
    ModelSettingsError,
    Session,
    ShownStep,
    SpeechSettingsError,
)
from lo9i.core.agent.plugin_router import PluginRouterSaved
from lo9i.core.attachments import Attachment
from lo9i.core.config import settings
from lo9i.core.conversation import held, queued
from lo9i.core.conversation.dispatch import Pick
from lo9i.core.conversation.dispatch_setting import DispatchSetting, DispatchSettingError
from lo9i.core.conversation.queued import Queued
from lo9i.core.conversations import Conversation
from lo9i.core.events import ApprovalRequired, Cancelled, Dispatched, Done, ToolFinished
from lo9i.core.home import results
from lo9i.core.internet import brave_key
from lo9i.core.llm import ollama
from lo9i.core.logs import LogWriter, log_sources
from lo9i.core.mcp import servers
from lo9i.core.plugin_router import decisions
from lo9i.core.plugin_router.decisions import DecisionError
from lo9i.core.plugin_router.setting import PluginRouterSetting, PluginRouterSettingError
from lo9i.core.speech.heard import HeardOnce
from lo9i.core.usage.limits import SpendingLimits, SpendingLimitsError
from lo9i.daemon.api import create_app
from lo9i.daemon.auth import trusted
from lo9i.daemon.runs import RunHub
from lo9i.daemon.shutdown import Ending, Pending
from lo9i.protocol import (
    CLIENT_HEADER,
    CLIENT_ID_HEADER,
    LANGUAGE_HEADER,
    Commit,
    NoEndingError,
    PendingEnding,
    StartupError,
    StartupStatus,
    StopRefusedError,
    UpdateError,
    UpdateStatus,
)
from tests.conftest import collect, written
from tests.core.test_speech import VOICE, FakeTranscriber


@pytest.fixture
async def app(service):
    return create_app(service, RunHub())


@pytest.fixture
async def client(app):
    """As the terminal app: on the trusted Unix socket."""
    transport = httpx.ASGITransport(app=trusted(app))
    async with httpx.AsyncClient(
        transport=transport, base_url="http://127.0.0.1", headers={CLIENT_HEADER: "test", CLIENT_ID_HEADER: "me"}
    ) as http:
        yield DaemonClient(http)


async def test_requests_without_the_client_header_are_refused(app):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as http:
        assert (await http.get("/health")).status_code == 200
        response = await http.post("/threads")
        assert response.status_code == 403 and "X-Lo9i-Client" in response.text


class _Startup:
    def status(self) -> StartupStatus:
        return StartupStatus(enabled=False, managed=False, includes_ollama=False)

    async def reinstall(self) -> StartupStatus:
        raise StartupError("Start at boot is off. Turn it on instead.")


class _Shutdown:
    def __init__(self, refusal: str | None = None, note: str | None = None, password: bool = True) -> None:
        """`note`: what stopping asks for first; `password`: whether the user gives it."""
        self.requests: list[Ending] = []
        self.askers: list[str] = []
        self._refusal = refusal
        self._note = note
        self._password = password

    def request(self, ending: Ending, by: str = "") -> int:
        if ending is Ending.STOP and self._refusal:
            raise StopRefusedError(self._refusal)
        self.requests.append(ending)
        self.askers.append(by)
        return 2

    async def request_stop(self, by: str = "") -> int:
        if self._note and not self._password:
            raise StopRefusedError("The administrator password wasn't given.")
        return self.request(Ending.STOP, by)

    def stop_note(self) -> str | None:
        return self._note

    def pending(self) -> Pending | None:
        return Pending(self.requests[-1], 2, waiting_for_update=True) if self.requests else None

    def stop_refusal(self) -> str | None:
        return self._refusal

    def take_back(self, by: str = "") -> None:
        if not self.requests:
            raise NoEndingError("Nothing to take back.")
        self.requests.clear()

    def now(self, by: str = "") -> int:
        if not self.requests:
            raise NoEndingError("Nothing waits.")
        return 2


@asynccontextmanager
async def _system(service, shutdown: _Shutdown):
    transport = httpx.ASGITransport(app=trusted(create_app(service, RunHub(), shutdown=shutdown)))
    async with httpx.AsyncClient(
        transport=transport, base_url="http://127.0.0.1", headers={CLIENT_HEADER: "t"}
    ) as http:
        yield DaemonClient(http).system


async def test_a_restart_or_stop_is_requested_and_says_how_many_runs_it_waits_for(service):
    shutdown = _Shutdown()
    async with _system(service, shutdown) as system:
        assert (await system.restart()).waiting_for_runs == 2
        assert (await system.stop()).waiting_for_runs == 2
    assert shutdown.requests == [Ending.RESTART, Ending.STOP]
    # The log says who asked (daemon/shutdown.py).
    assert shutdown.askers == ["t (unix socket)"] * 2


async def test_a_pending_restart_is_read_made_to_go_ahead_and_taken_back(service):
    async with _system(service, _Shutdown()) as system:
        assert (await system.ending()).ending == ""
        with pytest.raises(NoEndingError):
            await system.end_now()
        await system.restart()
        assert await system.ending() == PendingEnding("restart", 2, waiting_for_update=True, can_take_back=True)
        assert await system.end_now() == 2
        assert (await system.take_back_ending()).ending == ""
        with pytest.raises(NoEndingError):
            await system.take_back_ending()


async def test_a_pending_restart_says_who_asked_when_and_the_queued_messages_waiting_for_it(service):
    await queued.add(service.store, "owner", "owner:fix", Queued("web", "finish", brief="Claude Code"))
    service.ending.asked("restart", "web (device Mac)")
    async with _system(service, _Shutdown()) as system:
        await system.restart()
        pending = await system.ending()
    asked = service.ending.current()
    assert asked is not None
    assert (pending.asked_by, pending.asked_at, pending.queued_messages) == ("web (device Mac)", asked.asked_at, 1)


async def test_a_stop_the_service_manager_would_undo_is_refused_with_its_reason(service):
    async with _system(service, _Shutdown(refusal="macOS would start it again")) as system:
        with pytest.raises(StopRefusedError, match="macOS would start it again"):
            await system.stop()
        # Said before Stop is pressed: the host says why it can't be.
        assert (await system.host()).stop_refusal == "macOS would start it again"


async def test_a_stop_that_asks_for_the_password_says_so_first_and_is_refused_without_it(service):
    note = "Start at boot is on: stopping asks for the administrator password on this Mac."
    async with _system(service, _Shutdown(note=note, password=False)) as system:
        assert (await system.host()).stop_note == note
        with pytest.raises(StopRefusedError, match="password wasn't given"):
            await system.stop()
    shutdown = _Shutdown(note=note)
    async with _system(service, shutdown) as system:
        assert (await system.stop()).waiting_for_runs == 2
    assert shutdown.requests == [Ending.STOP]


async def test_installing_start_at_boot_again_says_why_it_cant(service):
    transport = httpx.ASGITransport(app=trusted(create_app(service, RunHub(), _Startup())))
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1", headers={CLIENT_HEADER: "t"}) as h:
        with pytest.raises(StartupError, match="Turn it on instead"):
            await DaemonClient(h).system.reinstall_startup()


class _Updates:
    def __init__(self, refusal: str = "") -> None:
        self.started = 0
        self._refusal = refusal
        self._status = UpdateStatus(
            installed_from="git",
            current=Commit("a1", "First", "2026-10-24T00:00:00Z"),
            upstream="origin/main",
            behind=1,
            new=[Commit("b2", "Second", "2026-10-24T01:00:00Z")],
            checked_at="2026-10-24T02:00:00Z",
            can_update=not refusal,
            reason=refusal,
            state="idle",
            step="",
            error="",
        )

    async def status(self) -> UpdateStatus:
        return self._status

    async def check(self) -> UpdateStatus:
        return self._status

    async def start(self) -> UpdateStatus:
        if self._refusal:
            raise UpdateError(self._refusal)
        self.started += 1
        return replace(self._status, state="updating", step="Downloading the update")


@asynccontextmanager
async def _updating(service, updates: _Updates):
    transport = httpx.ASGITransport(app=trusted(create_app(service, RunHub(), updates=updates)))
    async with httpx.AsyncClient(
        transport=transport, base_url="http://127.0.0.1", headers={CLIENT_HEADER: "t"}
    ) as http:
        yield DaemonClient(http).system


async def test_the_apps_see_the_version_whats_new_and_start_an_update(service):
    updates = _Updates()
    async with _updating(service, updates) as system:
        status = await system.update_status()
        assert status.current == Commit("a1", "First", "2026-10-24T00:00:00Z")
        assert (await system.check_for_update()).new == [Commit("b2", "Second", "2026-10-24T01:00:00Z")]
        assert (await system.update()).step == "Downloading the update"
    assert updates.started == 1


async def test_an_update_that_cant_be_installed_says_why(service):
    async with _updating(service, _Updates(refusal="This copy has changes that aren't committed.")) as system:
        with pytest.raises(UpdateError, match="changes that aren't committed"):
            await system.update()


async def test_stopping_needs_a_paired_device_on_the_network(app):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1", headers={CLIENT_HEADER: "t"}
    ) as http:
        assert (await http.post("/system/stop")).status_code == 401


async def test_host_describes_the_computer_the_daemon_runs_on(client):
    host = await client.system.host()
    assert host.hostname and host.cpu_cores > 0 and 0 <= host.cpu_percent <= 100
    assert 0 < host.memory_used <= host.memory_total and 0 < host.disk_used <= host.disk_total
    assert host.uptime_seconds > 0 and host.version


async def test_the_language_is_auto_until_picked_and_unknown_ones_are_refused(client):
    assert await client.language.get() == "auto"
    assert await client.language.set("es") == "es"
    assert await client.language.get() == "es"
    with pytest.raises(LanguageError, match="Idioma desconocido: fr"):
        await client.language.set("fr")


async def test_errors_are_in_the_language_the_app_shows_else_the_chosen_one(app, service):
    transport = httpx.ASGITransport(app=trusted(app))
    async with httpx.AsyncClient(
        transport=transport, base_url="http://127.0.0.1", headers={CLIENT_HEADER: "web"}
    ) as http:
        assert (await http.delete("/jobs/nope")).json()["detail"] == "No job named nope."
        spanish = {LANGUAGE_HEADER: "es"}
        assert (await http.delete("/jobs/nope", headers=spanish)).json()["detail"] == (
            "No hay ninguna tarea programada llamada nope."
        )
        await service.set_language("es")
        assert (await http.delete("/jobs/nope")).json()["detail"] == "No hay ninguna tarea programada llamada nope."
        english = {LANGUAGE_HEADER: "en"}
        assert (await http.delete("/jobs/nope", headers=english)).json()["detail"] == "No job named nope."


async def test_a_routes_answer_is_in_the_language_the_app_shows(app):
    transport = httpx.ASGITransport(app=trusted(app))
    headers = {CLIENT_HEADER: "web", LANGUAGE_HEADER: "es"}
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1", headers=headers) as http:
        [anthropic, *_] = (await http.get("/settings/model/providers")).json()
    assert anthropic["fields"][0]["label"] == "Clave de API"


async def test_email_providers_are_in_the_language_the_app_shows(app, service):
    gmail = {"id": "gmail", "name": "Gmail", "host": "smtp.gmail.com", "port": 587, "imap_host": "imap.gmail.com"}
    spanish = {"es": {"name": "", "password_help": "Crea una."}}
    help_ = {"password_help": "Create an app password.", "translations": spanish}
    await servers.save(service.store, McpServer("gmail", email_providers=[gmail | help_]))
    transport = httpx.ASGITransport(app=trusted(app))
    headers = {CLIENT_HEADER: "web", LANGUAGE_HEADER: "es"}
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1", headers=headers) as http:
        [provider] = (await http.get("/integrations/email/providers")).json()
    assert (provider["name"], provider["password_help"]) == ("Gmail", "Crea una.")


async def test_every_json_response_has_a_typed_schema(service):
    """Web clients generate their types from /openapi.json, so no route may answer an untyped object."""
    openapi = create_app(
        service, RunHub(), _Startup(), _Shutdown(), logs=log_sources(LogWriter()), updates=_Updates()
    ).openapi()
    untyped = [
        f"{method.upper()} {path}"
        for path, operations in openapi["paths"].items()
        for method, operation in operations.items()
        if not _typed(_json_schema(operation))
    ]
    assert untyped == []


_WEB_SCHEMA = Path(__file__).parents[2] / "clients" / "web" / "openapi.json"


async def test_the_web_clients_schema_matches_the_routes(service):
    """The web client's types are generated from clients/web/openapi.json. Run with UPDATE_OPENAPI=1
    (`npm run api` in clients/web/) to rewrite it after changing a route."""
    current = (
        json.dumps(
            create_app(
                service, RunHub(), _Startup(), _Shutdown(), logs=log_sources(LogWriter()), updates=_Updates()
            ).openapi(),
            indent=2,
        )
        + "\n"
    )
    if os.environ.get("UPDATE_OPENAPI"):
        _WEB_SCHEMA.write_text(current)
    assert _WEB_SCHEMA.read_text() == current, (
        "clients/web/openapi.json is out of date: run `npm run api` in clients/web/"
    )


def _json_schema(operation: dict) -> dict:
    """The 200 response's JSON schema. Event streams and audio aren't JSON and count as typed."""
    content = operation["responses"]["200"]["content"]
    return content["application/json"]["schema"] if "application/json" in content else {"$ref": "not JSON"}


def _typed(schema: dict) -> bool:
    if schema.get("type") == "array":
        return _typed(schema["items"])
    return "$ref" in schema or bool(schema.get("properties"))


async def test_clients_go_to_the_inbox_and_new_starts_a_conversation(client, service):
    inbox = await client.inbox_thread("owner")
    assert inbox == await service.inbox_thread("owner") == await client.inbox_thread("owner")
    assert await client.new_thread("owner") != inbox


async def test_one_conversation_is_read_by_its_id_and_none_before_its_first_message(client, script):
    session = await _new_session(client)
    assert await client.conversations.get(session.thread_id) is None
    await collect(client.send(session, "plan my trip"))
    [listed] = [c for c in await client.conversations.recent() if c.thread_id == session.thread_id]
    found = await client.conversations.get(session.thread_id)
    # Its title may change between the reads: titling runs in the background.
    assert found is not None and (found.thread_id, found.started_at) == (listed.thread_id, listed.started_at)


async def test_conversations_are_found_by_what_was_said_in_them(client):
    session = await _new_session(client)
    await collect(client.send(session, "add a Hacker News plugin"))
    assert await client.conversations.containing("hacker") == [session.thread_id]
    assert await client.conversations.containing("e-mail AND (") == []


async def test_send_with_attachment_approve_and_resume(client, script):
    script.call("bash", purpose="For the test.", command="cat notes.txt || true").reply("read it")
    script.call("bash", purpose="For the test.", command="rm -rf build").reply("left it")
    session = await _new_session(client)
    events = await collect(client.send(session, "read it", [Attachment("notes.txt", "text/plain", b"hi")]))
    assert isinstance(events[1], ToolFinished) and isinstance(events[-1], Done)

    events = await collect(client.send(session, "clean up"))
    approval = next(e for e in events if isinstance(e, ApprovalRequired))
    assert await client.conversations.pending_approvals(session.thread_id) == [approval]
    events = await collect(client.resume(session, {approval.interrupt_id: {"approved": False, "reason": "no"}}))
    assert isinstance(events[0], ToolFinished) and events[0].output.startswith("The user rejected this (no).")
    assert await client.conversations.pending_approvals(session.thread_id) == []


async def test_the_inbox_sends_a_message_on_and_the_client_sends_it_where_it_went(dispatch, client, script):
    inbox = Session("owner", "web", await client.inbox_thread("owner"))
    [sent] = [e for e in await collect(client.send(inbox, "plan my week")) if isinstance(e, Dispatched)]
    assert sent.thread_id == "" and sent.text == "plan my week"
    side = await _new_session(client)
    script.reply("A plan.")
    events = await collect(client.send_dispatched(side, sent.id, sent.text))
    assert isinstance(events[-1], Done)
    events = await collect(client.move_dispatched(inbox))
    [asked] = [e for e in events if isinstance(e, ApprovalRequired)]
    assert asked.request["options"] == ["A new conversation"]
    assert await client.model.dispatch() == DispatchSetting()
    assert await client.model.set_dispatch(DispatchSetting(0.5)) == DispatchSetting(0.5)
    with pytest.raises(DispatchSettingError):
        await client.model.set_dispatch(DispatchSetting(2))


async def test_the_plugin_router_is_set_with_a_decision_model_its_provider_lists(client, monkeypatch):
    async def list_models(url):
        if url != ollama.LOCAL:
            raise ollama.OllamaError("Couldn't reach Ollama.")
        return [ollama.OllamaModel("d1", frozenset({"decision"}))]

    async def check(model):
        raise DecisionError(f"no answer from {model.model} at {model.url}")

    monkeypatch.setattr(ollama, "list_models", list_models)
    monkeypatch.setattr(decisions, "check", check)
    assert await client.model.plugin_router() == PluginRouterSetting()
    assert await client.model.decision_models("ollama") == [ModelOption("d1", "d1")]
    chosen = PluginRouterSetting(True, "ollama", "d1", 0.4)
    saved = await client.model.set_plugin_router(chosen)
    assert saved == PluginRouterSaved(chosen, f"no answer from d1 at {ollama.LOCAL}")
    assert await client.model.plugin_router() == chosen
    with pytest.raises(PluginRouterSettingError):
        await client.model.set_plugin_router(PluginRouterSetting(threshold=2))
    monkeypatch.setattr(ollama, "address", lambda values: "http://gone")
    with pytest.raises(ModelSettingsError, match="Couldn't reach Ollama"):
        await client.model.decision_models("ollama")


async def test_a_new_conversations_first_message_is_routed_without_being_sent(dispatch, app, service):
    record = Conversation("t1", "Trip to Rome", "2026-10-01", "2026-10-01", tags=["rome"])
    await conversations.save(service.store, "owner", record)
    dispatch.picks.append(Pick("t1", 0.95, ""))
    headers = {CLIENT_HEADER: "test", CLIENT_ID_HEADER: "me"}
    transport = httpx.ASGITransport(app=trusted(app))
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1", headers=headers) as http:
        assert (await http.post("/routes", data={"text": "flights to Rome"})).json() == {"thread_id": "t1"}
        assert (await http.post("/routes", data={"text": "plan my week"})).json() == {"thread_id": ""}


async def test_a_new_conversations_first_voice_message_is_routed_by_what_it_says_and_heard_once(
    dispatch, app, service, monkeypatch
):
    transcriber = FakeTranscriber()
    monkeypatch.setattr(service, "_transcriber", HeardOnce(transcriber))
    record = Conversation("t1", "Dentist", "2026-10-01", "2026-10-01", tags=["dentista"])
    await conversations.save(service.store, "owner", record)
    dispatch.picks.append(Pick("t1", 0.95, ""))
    headers = {CLIENT_HEADER: "test", CLIENT_ID_HEADER: "me"}
    transport = httpx.ASGITransport(app=trusted(app))
    voice = {"files": ("voice.ogg", b"fake audio", "audio/ogg")}
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1", headers=headers) as http:
        assert (await http.post("/routes", data={"text": ""}, files=voice)).json() == {"thread_id": "t1"}
    assert dispatch.inputs[-1][0] == "hola, recordame el dentista"
    await collect(service.send(Session("owner", "web", "t1"), "", [VOICE]))
    assert len(transcriber.calls) == 1  # sent where it went, it isn't transcribed again


async def test_home_is_shown_refreshed_and_its_sections_edited(client, service):
    built_in = ["Calendar", "Watchlist", "Expenses", "Copilot", "Conversations", "Open loops"]
    assert [c.section.title for c in (await client.home.get()).cards] == built_in
    with pytest.raises(HomeSectionsError, match="Every section needs a title"):
        await client.home.save_sections([HomeSection(title="", prompt="x")])
    page = await client.home.save_sections([HomeSection(title="Agenda", prompt="Today.", plugins=["calendar"])])
    assert [c.section.title for c in page.cards] == ["Agenda"] and page.cards[0].section.id
    await service.home_refresh.wait("owner")
    await client.home.refresh(force=True)
    await service.home_refresh.wait("owner")
    page = await client.home.get()
    assert page.updated_at and page.cards[0].result is not None and page.cards[0].result.status == "unavailable"
    assert len((await client.home.reset_sections()).cards) == len(built_in)


async def test_a_client_showing_home_keeps_it_current_until_it_stops(client, service):
    # Midday, so the last refresh 31 minutes before is the same day: just after midnight it would be yesterday's,
    # and the day's first tick refreshes whoever watches.
    now = datetime.now(ZoneInfo(settings.timezone)).replace(hour=12, minute=0, second=0, microsecond=0)
    await results.mark_refreshed(service.store, "owner", now - timedelta(minutes=31))
    await client.home.watch()
    await service.home_schedule.tick(now)
    assert (await client.home.get()).refreshing
    await service.home_refresh.wait("owner")
    await results.mark_refreshed(service.store, "owner", now - timedelta(minutes=31))
    await client.home.unwatch()
    await service.home_schedule.tick(now)
    assert not (await client.home.get()).refreshing


async def test_notifications_are_listed_read_and_dismissed(client, service):
    first = await notifications.add(service.store, "owner", "reminder", "Reminder", "Call the bank.", True)
    await notifications.add(service.store, "owner", "reminder", "Trip", "Book the hotel.", True, "owner:t1")
    listed = await client.notifications.list()
    assert [(n.title, n.thread_id, n.read) for n in listed] == [("Trip", "owner:t1", False), ("Reminder", "", False)]
    await client.notifications.mark_read()
    assert all(n.read for n in await client.notifications.list())
    assert first is not None
    await client.notifications.dismiss(first.id)
    assert [n.title for n in await client.notifications.list()] == ["Trip"]
    await client.notifications.clear()
    assert await client.notifications.list() == []


async def test_the_health_check_runs_on_demand_and_known_noise_is_marked(client, service):
    from lo9i.core.logs import LOG_FILES

    path = LOG_FILES["daemon"].path()
    path.parent.mkdir(parents=True, exist_ok=True)
    local = datetime.now().astimezone()
    path.write_text(f"{local:%Y-%m-%d %H:%M:%S},000 WARNING lo9i.core.channels.telegram: Poll failed\n")
    before = await client.doctor.get()
    assert before.report is None
    # Where a coding agent fixes a cause: the checkout this code runs from.
    assert (Path(before.repository) / "src/lo9i/core/doctor").is_dir()
    assert (await client.doctor.check()).checking
    await service.doctor.wait()
    page = await client.doctor.get()
    assert page.report is not None and [c.title for c in page.report.causes] == ["Poll failed"]
    cause = page.report.causes[0]
    marked = await client.doctor.mark_known(cause.id)
    assert [k.id for k in marked.known] == [cause.id] and marked.report and marked.report.causes == []
    assert (await client.doctor.forget_known(cause.id)).known == []
    with pytest.raises(httpx.HTTPStatusError):
        await client.doctor.forget_known(cause.id)
    with pytest.raises(httpx.HTTPStatusError):
        await client.doctor.mark_known("nothing-like-it")
    await client.alerts.dismiss("doctor", "context")


async def test_the_starting_context_is_measured_now_in_the_language_the_app_shows(app, client, service):
    from lo9i.core.memory import facts

    long = await facts.add(service.store, settings.owner_id, "The user's favourite thing is a long described thing.")
    jazz = await facts.add(service.store, settings.owner_id, "Likes jazz.")
    await client.memory.set_fact_basic(long, True)
    context = await client.doctor.context()
    parts = {p.name: p for p in context.parts}
    assert parts["Core tool definitions"].tokens > 0 and context.window > 0
    assert context.tokens == sum(p.tokens for p in parts.values())
    saved = parts["Saved facts"].items
    listed = [(i.name, i.fact_id, i.basic, i.tokens > 0) for i in saved if not i.frame]
    assert listed == [
        ("The user's favourite thing is a long described thing.", long, True, True),
        ("Likes jazz.", jazz, False, False),  # listed, to be marked basic, but not in the prompt
    ]
    assert [i.tokens for i in saved] == sorted((i.tokens for i in saved), reverse=True)
    assert sum(i.tokens for i in saved) == parts["Saved facts"].tokens and any(i.frame for i in saved)
    tools = parts["Core tool definitions"].items
    assert len(tools) > 1 and all(i.name for i in tools if not i.frame)
    assert (await service.doctor_page(settings.owner_id)).report is None
    transport = httpx.ASGITransport(app=trusted(app))
    headers = {CLIENT_HEADER: "web", LANGUAGE_HEADER: "es"}
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1", headers=headers) as http:
        spanish = (await http.get("/doctor/context")).json()
    assert "Definiciones de herramientas propias" in [p["name"] for p in spanish["parts"]]


async def test_a_fact_is_marked_basic_only_as_one_short_line(client, service):
    from lo9i.core.agent import MemoryEditError, MemoryNotFoundError
    from lo9i.core.memory import facts

    fact_id = await facts.add(service.store, settings.owner_id, "Likes jazz.")
    long = await facts.add(service.store, settings.owner_id, "x" * (facts.BASIC_MAX_CHARS + 1))
    assert (await client.memory.set_fact_basic(fact_id, True)).basic
    assert [f.basic for f in await client.memory.facts() if f.id == fact_id] == [True]
    assert not (await client.memory.set_fact_basic(fact_id, False)).basic
    with pytest.raises(MemoryEditError, match="one short line"):
        await client.memory.set_fact_basic(long, True)
    with pytest.raises(MemoryNotFoundError):
        await client.memory.set_fact_basic("gone", True)


async def test_the_setup_check_lists_each_part_in_the_language_asked(app, client, service, monkeypatch):
    from lo9i.core.llm import key_check
    from lo9i.core.llm.choice import ModelChoice

    async def refused(values, transport):
        return key_check.KeyVerdict("refused", "HTTP 401")

    monkeypatch.setattr(key_check, "_CHECKERS", {"anthropic": refused})
    monkeypatch.setattr(service, "_model", ModelChoice("anthropic", "claude-opus-5-5", "w", {"api_key": "k"}))
    report = await client.setup_check.run()
    checks = {c.id: c for c in report.checks}
    assert list(checks) == ["daemon", "model", "sandbox", "web_app", "disk", "command"]
    assert checks["daemon"].status == "ok"
    assert checks["model"].status == "fail" and checks["model"].detail == "Anthropic refused the key: HTTP 401"
    transport = httpx.ASGITransport(app=trusted(app))
    headers = {CLIENT_HEADER: "web", LANGUAGE_HEADER: "es"}
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1", headers=headers) as http:
        spanish = (await http.get("/setup-check")).json()["checks"][1]
    assert spanish["title"] == "Modelo" and spanish["detail"] == "Anthropic rechazó la clave: HTTP 401"


async def test_a_job_runs_reply_is_read_and_a_missing_run_is_a_job_error(client, service):
    from lo9i.core.jobs import store
    from lo9i.core.jobs.store import Job, JobError, RunRecord

    at = "2026-10-24T09:00:00+00:00"
    job = Job("news", "owner", "0 9 * * *", "UTC", "Read the news.", at)
    job.record(RunRecord(at, "skipped", "the previous run was still going"))
    await store.save(service.store, job)
    assert await client.jobs.run_reply("news", at) == "the previous run was still going"
    with pytest.raises(JobError):
        await client.jobs.run_reply("news", "2026-10-23T09:00:00+00:00")


async def test_threads_memory_and_channels(client):
    assert await client.new_thread("owner") != await client.new_thread("owner")
    assert (await client.memory.snapshot()).facts == []
    assert (await client.memory.set_profile_section("interests", ["chess"])).profile == {"interests": ["chess"]}
    assert (await client.memory.set_profile_order(["work", "about"])).profile_sections[:2] == ["work", "about"]
    with pytest.raises(httpx.HTTPStatusError):
        await client.memory.set_profile_order(["pets"])
    assert await client.clients.list() == []
    assert await client.email.accounts() == []
    assert await client.email.set_recipients(["Friend@Test.com"]) == ["friend@test.com"]
    assert await client.email.recipients() == ["friend@test.com"]
    assert await client.channels.list() == []


async def test_speech_routes(client):
    assert (await client.speech.settings()).model in (await client.speech.settings()).models
    assert (await client.speech.change("tiny", ["es"])).languages == ["es"]
    with pytest.raises(SpeechSettingsError):
        await client.speech.change("tiny", ["xx"])
    assert any(v.id == "ef_dora" for v in (await client.speech.settings()).voice_options)


async def test_web_search_routes(client, monkeypatch):
    async def check(key):
        if key != "good":
            raise InvalidSearchKeyError("Brave didn't accept the key: 401")

    monkeypatch.setattr(brave_key, "check", check)
    assert not (await client.web_search.status()).brave_key_set
    with pytest.raises(InvalidSearchKeyError, match="401"):
        await client.web_search.set_brave_key("bad")
    assert (await client.web_search.set_brave_key(" good ")).brave_key_set
    assert (await client.web_search.status()).brave_key_set
    assert not (await client.web_search.remove_brave_key()).brave_key_set


async def test_a_client_moving_on_leaves_its_conversation_to_be_archived(client, service, digests):
    session = await _new_session(client)
    for text in ["remember the dentist", "and I use LangGraph"]:
        await collect(client.send(session, text))
    await client.new_thread("owner")
    await asyncio.gather(*service._background)
    await service.memory_writer.write_all()
    assert len(digests.inputs) == 1 and "LangGraph" in digests.inputs[0].transcript
    await client.resume_thread("owner", session.thread_id)
    await collect(client.send(session, "one more"))
    await asyncio.gather(*service._background)
    await service.memory_writer.write_all()
    assert len(digests.inputs) == 1  # still on it


async def _new_session(client: DaemonClient) -> Session:
    return Session("owner", "cli", await client.new_thread("owner"))


async def test_unknown_run_is_404(app):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=trusted(app)), base_url="http://127.0.0.1", headers={CLIENT_HEADER: "t"}
    ) as http:
        assert (await http.get("/runs/nope/events")).status_code == 404


async def test_a_conversation_opens_with_its_messages_and_the_runs_in_progress_there(service, script):
    script.reply("Hello.")
    hub = RunHub()
    session = Session("owner", "cli", await service.new_thread("owner"))
    await collect(service.send(session, "hi"))
    release = asyncio.Event()

    async def waiting():
        await release.wait()
        yield Done()

    run = hub.start(session.thread_id, waiting(), channel="telegram", text="and now?")
    hub.start("elsewhere", waiting())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=trusted(create_app(service, hub))),
        base_url="http://127.0.0.1",
        headers={CLIENT_HEADER: "t"},
    ) as http:
        live = (await http.get(f"/conversations/{session.thread_id}/live")).json()
        opened = await DaemonClient(http).conversations.live(session.thread_id)  # as the terminal app opens it
    release.set()
    assert [m.text for m in opened.messages] == ["hi", "Hello."] and opened.runs == live["runs"]
    assert [m["text"] for m in live["messages"]] == ["hi", "Hello."]
    assert live["runs"] == [
        {
            "run_id": run.id,
            "thread_id": session.thread_id,
            "channel": "telegram",
            "client_id": "",
            "text": "and now?",
            "notice": "",
            "brief": "",
            "held": "",
            "resent": False,
            "carried": "",
        }
    ]


async def test_a_conversation_opens_with_what_waits_for_an_update_marked_after_its_messages(service, script):
    script.reply("Hello.")
    session = Session("owner", "cli", await service.new_thread("owner"))
    elsewhere = Session("owner", "cli", await service.new_thread("owner"))
    await collect(service.send(session, "hi"))
    app = trusted(create_app(service, RunHub()))
    headers = {CLIENT_HEADER: "t", CLIENT_ID_HEADER: "tab-1"}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t", headers=headers) as http:
        await service.hold_runs()
        files = {"files": ("notes.txt", b"buy milk", "text/plain")}
        sent = await http.post(
            f"/threads/{session.thread_id}/messages", data={"channel": "web", "text": "still?"}, files=files
        )
        await http.post(f"/threads/{elsewhere.thread_id}/messages", data={"channel": "web", "text": "not here"})
        async with asyncio.timeout(5):  # the runs answer with Held
            while len(await service.held_runs("owner")) < 2:
                await asyncio.sleep(0.01)
        live = (await http.get(f"/conversations/{session.thread_id}/live")).json()
        opened = await DaemonClient(http).conversations.live(session.thread_id)  # as the terminal app opens it
        previewed = (await http.get(f"/conversations/{session.thread_id}/messages")).json()
    assert sent.status_code == 200
    assert previewed == live["messages"]  # a preview lists what waits too
    [waiting] = [r for r in await service.held_runs("owner") if r.thread_id == session.thread_id]
    shown = [(m["role"], m["text"], m["held"]) for m in live["messages"]]
    assert shown == [
        ("user", "hi", ""),
        ("assistant", "Hello.", ""),
        ("user", "[attachment notes.txt]\nstill?", waiting.id),
    ]
    assert opened.messages[-1].held == waiting.id and live["runs"] == []
    assert held.client_of(waiting.origin) == "tab-1"


async def test_a_profile_edit_with_an_unknown_section_or_too_many_items_is_422(app):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=trusted(app)), base_url="http://127.0.0.1", headers={CLIENT_HEADER: "t"}
    ) as http:
        assert (await http.put("/memory/profile/hobbies", json={"items": ["chess"]})).status_code == 422
        too_many = {"items": [f"goal {i}" for i in range(9)]}
        assert (await http.put("/memory/profile/goals", json=too_many)).status_code == 422


async def test_the_about_you_step_goes_to_the_profile(client, app):
    from lo9i.core.agent import AboutYou, MemoryEditError

    assert (await client.memory.about_you()).needed
    assert await client.memory.save_about_you(AboutYou("Ana", "Spanish", "short", other_help="taxes")) == []
    status = await client.memory.about_you()
    assert not status.needed and status.answers == AboutYou("Ana", "Spanish", "short", other_help="taxes")
    assert (await client.memory.snapshot()).profile["about"] == ["Name: Ana"]
    with pytest.raises(MemoryEditError):
        await client.memory.save_about_you(AboutYou(" "))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=trusted(app)), base_url="http://127.0.0.1", headers={CLIENT_HEADER: "t"}
    ) as http:
        assert (await http.put("/memory/about-you", json={"name": ""})).status_code == 422
        assert (await http.put("/memory/about-you", json={"name": "A", "help_with": ["golf"]})).status_code == 422


async def test_a_message_to_the_agent_with_neither_text_nor_files_is_400(app):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=trusted(app)), base_url="http://127.0.0.1", headers={CLIENT_HEADER: "t"}
    ) as http:
        response = await http.post("/conversations/t/agent/messages", data={"text": "  "})
        assert response.status_code == 400 and "attach a file" in response.text


async def test_a_message_to_the_agent_is_edited_or_taken_back_only_while_it_waits_for_it(app):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=trusted(app)), base_url="http://127.0.0.1", headers={CLIENT_HEADER: "t"}
    ) as http:
        empty = await http.put("/conversations/t/agent/messages/1-a", json={"text": " "})
        assert empty.status_code == 400 and "Write a message" in empty.text
        edited = await http.put("/conversations/t/agent/messages/1-a", json={"text": "the fast tests"})
        assert edited.status_code == 409 and "isn't handed to an agent" in edited.text
        withdrawn = await http.delete("/conversations/t/agent/messages/1-a")
        assert withdrawn.status_code == 409 and "isn't handed to an agent" in withdrawn.text


async def test_skills_and_usage_endpoints(client, script, isolated_settings, monkeypatch):
    from lo9i.core.agent import SkillError
    from lo9i.core.config import settings
    from lo9i.core.skills import store as skills

    monkeypatch.setattr(settings, "skills_dir", str(isolated_settings / "skills"))
    skills.save("news-digest", "Daily news", "1. Search")
    script.call("use_skill", name="news-digest").reply("done")
    await collect(client.send(await _new_session(client), "go"))
    assert [s.name for s in await client.skills.list()] == ["news-digest"]  # built-in ones aren't listed
    assert (await client.skills.get("news-digest")).instructions == "1. Search"
    report = await client.usage.report(7)
    assert report.skills[0].name == "news-digest" and report.tools[0].name == "use_skill"
    later = datetime.now(UTC) + timedelta(hours=1)
    assert (await client.usage.report(1, since=later)).tools == []
    assert (await client.usage.tokens(1, since=later)).total.calls == 0
    await client.skills.delete("news-digest")
    with pytest.raises(SkillError):
        await client.skills.get("news-digest")


async def test_a_conversation_is_handed_to_an_agent_and_back(client, service, tmp_path):
    from lo9i.core.agent import HandoffError
    from lo9i.core.mcp.servers import McpServer

    await service.add_mcp_server(
        McpServer(
            "coder",
            agent_command="claude",
            agent_name="Claude Code",
            agent_worker="/usr/bin/true",
        )
    )
    assert [a.command for a in await client.conversations.agents()] == ["claude"]
    thread_id = (await _new_session(client)).thread_id
    assert await client.conversations.agent(thread_id) is None
    handoff = await client.conversations.hand_to(thread_id, "claude", str(tmp_path))
    assert (handoff.name, handoff.folder) == ("Claude Code", str(tmp_path))
    assert await client.conversations.agent(thread_id) == handoff
    with pytest.raises(HandoffError):
        await client.conversations.hand_to(thread_id, "claude", "relative/folder")
    with pytest.raises(HandoffError, match="isn't working on anything now"):
        await client.conversations.message_agent(thread_id, "skip the slow tests")
    with pytest.raises(HandoffError, match="isn't working on anything now"):
        await client.conversations.message_agent(thread_id, "", [Attachment("shot.png", "image/png", b"png")])
    with pytest.raises(HandoffError, match="isn't working on anything now"):
        await client.conversations.interrupt_agent(thread_id)
    await client.conversations.take_back(thread_id)
    assert await client.conversations.agent(thread_id) is None
    assert (await client.conversations.agent_folders()).recent == [str(tmp_path)]


async def test_the_folders_inside_one_are_listed_to_browse_to(client, tmp_path):
    from lo9i.core.agent import FolderError

    root = tmp_path / "browsed"
    (root / "project").mkdir(parents=True)
    listing = await client.conversations.child_folders(str(root))
    assert (listing.path, listing.children) == (str(root), [str(root / "project")])
    with pytest.raises(FolderError):
        await client.conversations.child_folders("relative")


async def test_facts_and_episodes_are_edited_and_deleted(client, service):
    from lo9i.core.agent import MemoryEditError, MemoryNotFoundError
    from lo9i.core.config import settings
    from lo9i.core.memory import episodes, facts
    from lo9i.core.memory.episodes import Episode

    fact_id = await facts.add(service.store, settings.owner_id, "likes jazz")
    await episodes.save(service.store, settings.owner_id, Episode("2026-10-01T09:00", "2026-10-01T10:00", "A trip"))
    edited = await client.memory.edit_fact(fact_id, "likes jazz and blues")
    assert [f.text for f in await client.memory.facts()] == ["likes jazz and blues"]
    with pytest.raises(MemoryEditError):
        await client.memory.edit_fact(edited.id, " ")
    await client.memory.delete_fact(edited.id)
    with pytest.raises(MemoryNotFoundError):
        await client.memory.delete_fact(edited.id)
    episode = (await client.memory.episodes())[0]
    assert (await client.memory.edit_episode(episode.id, "A trip to Rome")).summary == "A trip to Rome"
    await client.memory.delete_episode((await client.memory.episodes())[0].id)
    assert await client.memory.facts() == [] and await client.memory.episodes() == []


async def test_skills_from_other_agents_are_listed_and_imported(client, service, tmp_path, monkeypatch):
    from lo9i.core.config import settings
    from lo9i.core.conversation import agent_folders

    home, project = tmp_path / "home", tmp_path / "project"
    for folder, name in (
        (home / ".claude" / "skills" / "pdf", "pdf"),
        (project / ".agents" / "skills" / "ship", "ship"),
    ):
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: The {name} skill\n---\n\nDo it.\n")
    monkeypatch.setenv("HOME", str(home))
    await agent_folders.remember(service.store, settings.owner_id, project)

    found = await client.skills.importable()
    assert [(i.name, i.agent_name, i.project, i.state) for i in found.skills] == [
        ("pdf", "Claude Code", "", "new"),
        ("ship", "Codex", str(project), "new"),
    ]
    outcomes = await client.skills.import_skills([found.skills[1].id, str(tmp_path / "gone")])
    assert [(o.action, o.name) for o in outcomes] == [("imported", "ship"), ("failed", "")]
    assert [s.name for s in await client.skills.list()] == ["ship"]
    assert [i.state for i in (await client.skills.importable()).skills] == ["new", "imported"]


async def test_skills_are_pinned_to_a_conversation(client, isolated_settings, monkeypatch):
    from lo9i.core.agent import SkillError
    from lo9i.core.config import settings
    from lo9i.core.skills import store as skills

    monkeypatch.setattr(settings, "skills_dir", str(isolated_settings / "skills"))
    skills.save("coding", "Programming help", "Run the tests.")
    thread_id = (await _new_session(client)).thread_id
    assert await client.conversations.pin(thread_id, "coding") == ["coding"]
    assert await client.conversations.pinned(thread_id) == ["coding"]
    with pytest.raises(SkillError):
        await client.conversations.pin(thread_id, "nope")
    assert await client.conversations.unpin(thread_id, "coding") == []


async def test_a_conversation_gets_a_model_of_its_own(client, service, monkeypatch):
    from lo9i.core.agent import ModelChangeError, ModelOption
    from lo9i.core.agent import own_model as own_model_mixin

    async def available(provider, values):
        return [ModelOption("fast-1", "Fast One")]

    monkeypatch.setattr(own_model_mixin, "available", available)
    thread_id = (await _new_session(client)).thread_id
    assert (await client.conversations.model(thread_id)).main
    offered = await client.conversations.models()
    assert offered.main == "claude-opus-5-5" and [m.id for m in offered.models] == ["fast-1"]
    changed = await client.conversations.set_model(thread_id, "fast-1")
    assert (changed.model, changed.name, changed.main) == ("fast-1", "Fast One", False)
    with pytest.raises(ModelChangeError):
        await client.conversations.set_model(thread_id, "nope")
    assert (await client.conversations.set_model(thread_id, "")).main


async def test_skills_and_servers_are_installed_from_a_repository_and_updated(client, isolated_settings, monkeypatch):
    import shutil

    from lo9i.core.agent import McpServerError, RepositoryError, ServerValues, SkillError
    from lo9i.core.repositories import checkout

    remote = isolated_settings / "remote"
    (remote / "other" / "general" / "expenses" / "scripts").mkdir(parents=True)
    (remote / "other" / "general" / "expenses" / "SKILL.md").write_text(
        "---\nname: expenses\ndescription: Track\n---\n\nRun it"
    )
    (remote / "other" / "general" / "expenses" / "scripts" / "add.py").write_text("print(1)")
    (remote / "other" / "general" / "tasks").mkdir(parents=True)
    (remote / "other" / "general" / "tasks" / "server.yaml").write_text(
        "url: https://tasks.example.com/mcp\nfields: [{key: Authorization, label: Token, secret: true}]"
    )

    async def fetch(url: str, dest: Path, token: str = "") -> str:
        shutil.copytree(remote, dest)
        return "c1"

    async def latest_commit(url: str, token: str = "") -> str:
        return "c1"

    monkeypatch.setattr(checkout, "_fetch", fetch)
    monkeypatch.setattr(checkout, "latest_commit", latest_commit)
    url = "https://example.com/me/extras.git"
    contents = await client.repositories.browse(url)
    assert [s.name for s in contents.skills] == ["expenses"] and contents.servers[0].fields[0].secret
    installed = await client.repositories.install(["expenses"], [ServerValues("tasks", {"Authorization": "t"})], url)
    assert (installed.skills[0].files, installed.servers[0].header_keys) == (["scripts/add.py"], ["Authorization"])
    assert (await client.skills.update_installed("expenses")).source == url
    assert (await client.mcp.update_from_repository("tasks")).source == url
    with pytest.raises(RepositoryError, match="https://"):
        await client.repositories.browse("file:///tmp")
    with pytest.raises(SkillError, match="No skill"):
        await client.skills.update_installed("missing")
    with pytest.raises(McpServerError, match="No MCP server"):
        await client.mcp.update_from_repository("missing")


async def test_repositories_are_added_listed_and_removed(client, monkeypatch):
    from lo9i.core.agent import RepositoryError
    from lo9i.core.repositories import contents

    async def browse(store, url, token=""):
        if "broken" in url:
            raise RepositoryError("Couldn't get the repository: not found")
        return contents.RepositoryContents([], [])

    monkeypatch.setattr(contents, "browse", browse)
    mine = "https://github.com/me/plugins"
    assert [(r.name, r.official) for r in await client.repositories.list()] == [("lo9i/lo9i-assistant-extras", True)]
    assert (await client.repositories.add(mine)).official is False
    with pytest.raises(RepositoryError, match="not found"):
        await client.repositories.add("https://github.com/me/broken")
    read = await client.repositories.plugins()
    assert [(r.repository.name, r.contents is not None, r.error) for r in read] == [
        ("lo9i/lo9i-assistant-extras", True, ""),
        ("me/plugins", True, ""),
    ]
    with pytest.raises(RepositoryError, match="built in"):
        await client.repositories.remove(read[0].repository.url)
    await client.repositories.remove(mine)
    assert len(await client.repositories.list()) == 1


async def test_plugin_update_routes(client):
    assert await client.repositories.updates() == []  # the extras were never read
    assert await client.repositories.update_checks()
    assert not await client.repositories.set_update_checks(False)
    assert not await client.repositories.update_checks()


async def test_prompt_texts_are_listed_edited_and_reset(client):
    from lo9i.core.agent import PromptEditError, UnknownPromptError

    listed = await client.prompts.list()
    assert [s.name for s in listed] == ["persona", "operating", "channels"]
    assert not any(s.edited for s in listed)
    saved = await client.prompts.save("persona", "You are Lo9i.")
    assert saved.text == "You are Lo9i." and saved.edited and saved.default != saved.text
    assert saved.built_in_changes == "" and (await client.prompts.keep("persona")).text == "You are Lo9i."
    reset = await client.prompts.reset("persona")
    assert reset.text == reset.default and not reset.edited
    with pytest.raises(PromptEditError):
        await client.prompts.save("persona", " ")
    with pytest.raises(UnknownPromptError):
        await client.prompts.save("title", "x")
    with pytest.raises(UnknownPromptError):
        await client.prompts.reset("title")
    with pytest.raises(UnknownPromptError):
        await client.prompts.keep("title")


async def test_rename_the_assistant(client):
    assert await client.identity.name() == ""
    assert await client.identity.rename("  Max   Power ") == "Max Power"
    assert await client.identity.name() == "Max Power"
    with pytest.raises(InvalidNameError):
        await client.identity.rename("x" * 65)


async def test_cancel_stops_the_conversations_run(client, script, tmp_path):
    script.call("bash", purpose="For the test.", command="echo started > mark; sleep 30")
    session = await _new_session(client)
    run = asyncio.create_task(collect(client.send(session, "wait")))
    await written(tmp_path / "workspace" / "mark")
    assert await client.cancel(session)
    assert isinstance((await asyncio.wait_for(run, 10))[-1], Cancelled)
    assert not await client.cancel(session)


async def test_mcp_servers_through_the_client(client, service, monkeypatch, isolated_settings):
    from mcp import Client
    from mcp.server import MCPServer

    from lo9i.core.agent import McpServer, McpServerChanges, McpServerError

    fake = MCPServer("notes")

    @fake.tool()
    def add_note(text: str) -> str:
        """Add a note."""
        return text

    monkeypatch.setattr(
        service.mcp,
        "_factory",
        lambda server, handler, auth, extensions, in_flight=None: Client(fake, message_handler=handler),
    )
    server = McpServer(name="notes", command="notes-server", env={"TOKEN": "secret"})
    assert [t.name for t in (await client.mcp.probe(server)).tools] == ["add_note"]
    added = await client.mcp.add(server)
    assert added.env_keys == ["TOKEN"] and added.status == "off"  # the hub isn't running here
    changed = await client.mcp.change("notes", McpServerChanges(trusted=True, include=["add_note"]))
    assert changed.trusted and changed.include == ["add_note"]
    assert [s.name for s in await client.mcp.servers()] == ["notes"]
    data = isolated_settings / "data" / "notes"
    data.mkdir(parents=True)
    await client.mcp.remove("notes", delete_data=True)
    assert not data.exists()
    with pytest.raises(McpServerError):
        await client.mcp.remove("notes")


async def test_a_plugins_sign_in_through_the_client(client, service):
    from urllib.parse import parse_qs, urlparse

    from lo9i.core.agent import McpServer, McpServerError
    from lo9i.core.mcp import keys, plugin_oauth

    drive = McpServer(
        "drive",
        command="drive-mcp",
        env={plugin_oauth.ENV: ""},
        source="https://example.com/extras.git",
        keys=[plugin_oauth.ENV],
        oauth_provider="google",
        oauth_scopes=["https://www.googleapis.com/auth/drive"],
    )
    await keys.save(service.store, service.secrets, drive)
    redirect = "http://localhost:8765/app/oauth"
    page = await client.mcp.start_plugin_sign_in("drive", redirect, "client-1", "secret-1")
    query = parse_qs(urlparse(page).query)
    assert query["client_id"] == ["client-1"] and query["redirect_uri"] == [redirect]
    [status] = await client.mcp.servers()
    assert (status.oauth, status.signed_in_as) == ("google", "")
    assert (await client.mcp.sign_out_plugin("drive")).signed_in_as == ""
    with pytest.raises(McpServerError, match="client ID"):
        await client.mcp.start_plugin_sign_in("drive", redirect)
    with pytest.raises(McpServerError, match="No plugin named"):
        await client.mcp.start_plugin_sign_in("nope", redirect, "client-1")
    with pytest.raises(McpServerError, match="No MCP server named"):
        await client.mcp.sign_out_plugin("nope")


async def test_the_model_through_the_client(client, monkeypatch):
    from langchain_core.messages import AIMessage

    import lo9i.core.agent.model as model_module
    from lo9i.core.agent import ModelSettingsError

    class _Answers:
        async def ainvoke(self, messages, config=None):
            return AIMessage("OK")

    monkeypatch.setattr(model_module, "build_llm", lambda choice, model: _Answers())
    providers = {p.id: p for p in await client.model.providers()}
    assert list(providers)[:3] == ["anthropic", "copilot", "openai"] and "google_genai" in providers
    assert [f.key for f in providers["bedrock_converse"].fields] == [
        "region_name",
        "aws_access_key_id",
        "aws_secret_access_key",
    ]
    status = await client.model.set("copilot", {"api_key": "gh-token"}, "claude-opus-5.5", "claude-sonnet-5.5")
    assert status.source == "app" and status.secrets_set == ["api_key"] and status.model == "claude-opus-5.5"
    with pytest.raises(ModelSettingsError):
        await client.model.set("nope", {"api_key": "k"}, "m", "m")
    assert (await client.model.reset()).source == "env"


async def test_backup_models_through_the_client(client, monkeypatch):
    from langchain_core.messages import AIMessage

    import lo9i.core.agent.model as model_module
    from lo9i.core.agent import ModelSettingsError

    class _Answers:
        async def ainvoke(self, messages, config=None):
            return AIMessage("OK")

    monkeypatch.setattr(model_module, "build_llm", lambda choice, model: _Answers())
    first = await client.model.add_backup("anthropic", {"api_key": "k"}, "claude-sonnet-5-5")
    assert [(b.provider, b.model, b.uses_main_values) for b in first] == [("anthropic", "claude-sonnet-5-5", True)]
    both = await client.model.add_backup("openai", {"api_key": "sk-1"}, "gpt-5")
    assert both[1].secrets_set == ["api_key"] and not both[1].uses_main_values
    ordered = await client.model.order_backups([both[1].id])
    assert [b.model for b in ordered] == ["gpt-5", "claude-sonnet-5-5"]
    with pytest.raises(ModelSettingsError):
        await client.model.order_backups(["nope"])
    with pytest.raises(ModelSettingsError):
        await client.model.add_backup("anthropic", {}, " ")
    assert [b.model for b in await client.model.remove_backup(ordered[0].id)] == ["claude-sonnet-5-5"]
    assert [b.model for b in await client.model.backups()] == ["claude-sonnet-5-5"]


async def test_a_conversation_a_client_is_on_cant_be_deleted(client, service):
    from lo9i.core.agent import ConversationError

    session = await _new_session(client)
    await collect(client.send(session, "hello"))
    with pytest.raises(ConversationError, match="You're on this conversation"):
        await client.conversations.delete(session.thread_id)
    await client.new_thread("owner")
    await client.conversations.delete(session.thread_id)
    assert [c.thread_id for c in await client.conversations.recent()] == []
    with pytest.raises(ConversationError, match="No conversation"):
        await client.conversations.delete(session.thread_id)


async def test_files_through_the_client(client):
    from lo9i.core.attachments import Attachment

    session = await _new_session(client)
    await collect(client.send(session, "read this", [Attachment("notes.txt", "text/plain", b"buy milk")]))
    [listed] = await client.files.list()
    assert (listed.name, listed.size, listed.thread_id) == ("notes.txt", 8, session.thread_id)
    assert await client.files.of_conversation(session.thread_id) == [listed]
    assert await client.files.of_conversation("owner:other") == []
    assert await client.files.content(listed) == b"buy milk"
    from dataclasses import replace

    from lo9i.core.agent import FileUnavailableError

    with pytest.raises(FileUnavailableError):
        await client.files.content(replace(listed, path="../../lo9i.db"))


async def test_files_come_in_pages_and_searched_by_the_daemon(client):
    session = await _new_session(client)
    for name in ("a.txt", "b.txt", "shot.png"):
        await collect(client.send(session, "keep this", [Attachment(name, "text/plain", name.encode())]))
    every = await client.files.list()
    assert len(every) == 3
    pages = [await client.files.list(offset=offset, limit=2) for offset in (0, 2)]
    assert [len(page) for page in pages] == [2, 1] and pages[0] + pages[1] == every
    assert [f.name for f in await client.files.list("PNG")] == ["shot.png"]
    assert [f.name for f in await client.files.list("you", offset=2, limit=2)] == [every[2].name]
    assert await client.files.list("nothing like it") == []


async def test_files_are_counted_and_deleted_through_the_client(client):
    session = await _new_session(client)
    for name in ("a.txt", "b.txt"):
        await collect(client.send(session, "keep this", [Attachment(name, "text/plain", name.encode())]))
    assert await client.files.count() == 2
    assert await client.files.count("a.txt") == 1
    a = next(f for f in await client.files.list() if f.name == "a.txt")
    assert await client.files.delete([a.path, "../../lo9i.db"]) == [a.path]
    assert [f.name for f in await client.files.list()] == ["b.txt"]
    assert await client.files.count() == 1


async def test_files_to_delete_come_at_most_200_at_a_time(client):
    with pytest.raises(httpx.HTTPStatusError):
        await client.files.delete(["x"] * 201)


async def test_notifications_come_in_pages(client, service):
    for title in ("First", "Second", "Third"):
        await notifications.add(service.store, "owner", "reminder", title, "Do it.", True)
    every = await client.notifications.list()
    assert [n.title for n in every] == ["Third", "Second", "First"]
    assert await client.notifications.list(limit=2) == every[:2]
    assert await client.notifications.list(offset=2, limit=2) == every[2:]


async def test_a_page_has_at_most_200(client):
    with pytest.raises(httpx.HTTPStatusError):
        await client.notifications.list(limit=201)


async def test_token_usage_through_the_client(client, script):
    script.reply("hi", usage_metadata={"input_tokens": 50, "output_tokens": 5, "total_tokens": 55})
    await collect(client.send(await _new_session(client), "hello"))
    report = await client.usage.tokens(7)
    assert report.total.calls == 1 and report.total.input_tokens == 50 and report.by_purpose[0].name == "reply"


async def test_spending_limits_through_the_client(client):
    status = await client.usage.spending()
    assert status.limits == SpendingLimits() and status.spent_today == 0
    changed = await client.usage.set_limits(SpendingLimits(job_run=0.5, day=3.0))
    assert changed.limits == SpendingLimits(job_run=0.5, day=3.0)
    with pytest.raises(SpendingLimitsError, match="more than 0"):
        await client.usage.set_limits(SpendingLimits(conversation=-1.0))
    assert (await client.usage.spending()).limits.day == 3.0


async def test_conversation_stats_through_the_client(client, script):
    session = await _new_session(client)
    assert (await client.conversations.stats(session.thread_id)).messages == 0
    script.reply("hi", usage_metadata={"input_tokens": 50, "output_tokens": 5, "total_tokens": 55})
    await collect(client.send(session, "hello"))
    stats = await client.conversations.stats(session.thread_id)
    assert stats.thread_id == session.thread_id and stats.messages == 2 and stats.model_calls == 1
    assert stats.input_tokens == 50 and stats.output_tokens == 5 and stats.started_at is not None


async def test_a_delegate_calls_steps_reach_the_client_with_the_conversation(client, service, script):
    script.call("delegate", task="look").call("bash", purpose="For the test.", command="echo hi").reply("hi").reply(
        "ok"
    )
    session = await service.session("owner", "cli")
    await collect(service.send(session, "go"))
    call = next(m for m in await client.conversations.messages(session.thread_id) if m.role == "tool")
    assert call.steps == [ShownStep("bash", {"purpose": "For the test.", "command": "echo hi"}, "exit code: 0\nhi\n")]


async def test_a_tool_calls_preview_loads_in_full_through_the_client(client, service, script):
    script.call("bash", purpose="For the test.", command="seq 1 100").reply("Counted.")
    session = await service.session("owner", "cli")
    await collect(service.send(session, "count"))
    call = next(m for m in await client.conversations.messages(session.thread_id) if m.role == "tool")
    assert call.partial and call.detail == "seq 1 100"
    whole = await client.conversations.tool_call(session.thread_id, call.call_id)
    assert whole.args == {"purpose": "For the test.", "command": "seq 1 100"} and "\n100\n" in whole.output
    with pytest.raises(ConversationError):
        await client.conversations.tool_call(session.thread_id, "no/such call")


async def test_a_step_inside_a_delegate_call_loads_in_full_through_the_client(client, service, script):
    script.call("delegate", task="count").call("bash", purpose="For the test.", command="seq 1 100").reply(
        "Counted."
    ).reply("ok")
    session = await service.session("owner", "cli")
    await collect(service.send(session, "go"))
    call = next(m for m in await client.conversations.messages(session.thread_id) if m.role == "tool")
    assert call.steps[0].partial and "\n100\n" not in call.steps[0].output
    whole = await client.conversations.tool_call_step(session.thread_id, call.call_id, 0)
    assert whole.args == {"purpose": "For the test.", "command": "seq 1 100"} and "\n100\n" in whole.output
    with pytest.raises(ConversationError):
        await client.conversations.tool_call_step(session.thread_id, call.call_id, 1)


async def test_kept_keys_are_listed_and_deleted_through_the_client(client, service):
    from lo9i.core.agent import KeptKeys
    from lo9i.core.mcp import keys

    await keys.put(service.store, service.secrets, "hello", keys.Keys({"HELLO_TOKEN": "s3cret"}))
    assert await client.repositories.kept_keys() == [KeptKeys("hello", ["HELLO_TOKEN"])]
    await client.repositories.forget_keys(KeptKeys("hello", ["HELLO_TOKEN"]))
    assert await client.repositories.kept_keys() == []
