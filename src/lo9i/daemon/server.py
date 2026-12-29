"""Starts the daemon: opens the service, serves the API on a Unix socket, on localhost and, when
configured, over HTTPS for other hosts, and supervises its background tasks, including the chat
channels' processes. Stops cleanly on SIGINT or SIGTERM, and restarts or stops when asked (daemon/shutdown.py)."""

import asyncio
import logging
import os
import signal
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import httpx
from dotenv import dotenv_values, load_dotenv
from sse_starlette.sse import AppStatus

from lo9i.core import private_home
from lo9i.core.agent import AssistantService
from lo9i.core.channels.chat.conversations import ChannelChats
from lo9i.core.config import settings
from lo9i.core.conversation import held
from lo9i.core.internet import browser, obscura
from lo9i.core.logs import LogSource, LogWriter, configure, log_sources, output_path, process_output
from lo9i.core.migration import MigrationError, applying
from lo9i.core.migration.home import home as migration_home
from lo9i.daemon import https, launchd, managers, output, pages, systemd, updates
from lo9i.daemon.adapters import Adapter, supervise
from lo9i.daemon.anonymous import AnonymousConversations
from lo9i.daemon.api import create_app
from lo9i.daemon.auth import DeviceCookie, DeviceStreams, trusted
from lo9i.daemon.channel_runs import ChannelMirrors, ChannelRuns
from lo9i.daemon.checks import FollowUpChecks
from lo9i.daemon.held import HeldRuns
from lo9i.daemon.http_server import HttpServer, Listener
from lo9i.daemon.mail_watcher import MailWatcher
from lo9i.daemon.pages import create_pages_app
from lo9i.daemon.queued import QueuedMessages
from lo9i.daemon.runs import RunHub
from lo9i.daemon.scheduler import Scheduler
from lo9i.daemon.shutdown import Announce, Ending, Shutdown, exec_again, from_dotenv
from lo9i.daemon.startup import Startup
from lo9i.daemon.updates import Updates
from lo9i.daemon.voice_calls import VoiceCalls
from lo9i.daemon.web_build import WebBuildWatcher

logger = logging.getLogger(__name__)
# How long a stop runs before the log says what it still waits for, and again each time after.
_SLOW_STOP_SECONDS = 60
# How many of the coroutines a task waits through the log names, innermost last.
_WHERE_DEPTH = 4


async def serve(logs: Mapping[str, LogSource]) -> Ending | None:
    """Returns how the daemon ended: None when it couldn't start (another daemon was running, or a listener
    couldn't bind), STOP when stopped by a signal."""
    stop = _stop_event()
    socket_path = Path(settings.daemon_socket).expanduser()
    if await _already_running(socket_path):
        # One daemon at a time. Started at boot (launchd, systemd), this one is retried and takes over
        # once the other exits.
        logger.info("Another daemon is already running on %s; exiting.", socket_path)
        return None
    socket_path.unlink(missing_ok=True)
    # Before anything in the data home is opened.
    imported = await _apply_import()
    async with AssistantService.open() as service:
        await service.apply_log_level()
        # Before a browser can ask how to sign in.
        await service.prepare_setup_code()
        # Before any request, so no message lands in the home conversation it retires.
        if retired := await service.retire_home(settings.owner_id):
            logger.info("Kept the home conversation %s as an archived conversation; the inbox replaces it.", retired)
        # What a daemon before this one was asked for has happened.
        service.ending.clear_left_over()
        shutdown, updater = _ending(service, stop)
        await updater.recover()
        hub = RunHub(service.bus)
        streams = DeviceStreams()
        startup = Startup(stop, shutdown.relaunch)
        chats = ChannelChats(service, ChannelRuns(hub), service.channels_hub, service.approvals)
        calls = VoiceCalls(service, hub)
        cookie = DeviceCookie(await service.installation_id())
        app = create_app(
            service,
            hub,
            startup,
            shutdown,
            logs=logs,
            streams=streams,
            updates=updater,
            chats=chats,
            voice_calls=calls,
            cookie=cookie,
        )
        servers = _listeners(app, socket_path)
        page_servers = [HttpServer(create_pages_app(service, streams, cookie), at) for at in pages.listeners()]
        if not _bound([*servers, *page_servers]):
            socket_path.unlink(missing_ok=True)
            return None
        tasks = [asyncio.create_task(s.serve(stop), name="http server") for s in [*servers, *page_servers]]
        background = [asyncio.create_task(_catch_up_conversations(service)), asyncio.create_task(_prune(service))]
        if imported:
            background.append(asyncio.create_task(service.settle_import()))
        if https.enabled():
            background.append(asyncio.create_task(https.reload_on_renewal(servers[-1], page_servers[-1])))
        if sys.platform == "darwin":
            background.append(asyncio.create_task(launchd.keep_session_helper()))
        scheduler = Scheduler(service)
        tasks.append(_supervised(scheduler, stop))
        tasks.append(_supervised(MailWatcher(service, scheduler), stop))
        tasks.append(_supervised(service.mcp, stop))
        tasks.append(_supervised(service.pages, stop))
        tasks.append(_supervised(service.channels_hub, stop))
        tasks.append(_supervised(service.channel_processes, stop))
        tasks.append(_supervised(service.memory_index, stop))
        tasks.append(_supervised(service.conversation_index, stop))
        tasks.append(_supervised(service.memory_writer, stop))
        tasks.append(_supervised(service.task_ends, stop))
        tasks.append(_supervised(service.housekeeping, stop))
        tasks.append(_supervised(output.OutputRotation(output_path()), stop))
        tasks.append(_supervised(service.tasks_beside, stop))
        tasks.append(_supervised(service.background_subagents, stop))
        mirrors = ChannelMirrors(hub, chats, service.outbox)
        tasks.append(_supervised(QueuedMessages(service, hub, shutdown, mirrors), stop))
        tasks.append(_supervised(FollowUpChecks(service), stop))
        tasks.append(_supervised(AnonymousConversations(service), stop))
        tasks.append(_supervised(HeldRuns(service, hub, {held.CHAT: chats, held.JOB: scheduler}), stop))
        tasks.append(_supervised(service.update_checker, stop))
        tasks.append(_supervised(service.home_schedule, stop))
        tasks.append(_supervised(service.copilot_watch, stop))
        tasks.append(_supervised(service.doctor_schedule, stop))
        tasks.append(_supervised(service.proactive_schedule, stop))
        tasks.append(_supervised(WebBuildWatcher(service.bus), stop))
        tasks.append(_supervised(calls, stop))
        # Downloads once in the background; until then pages are read without rendering.
        install = asyncio.create_task(_install_renderers()) if settings.web_render else None
        logger.info("Daemon ready on %s and http://127.0.0.1:%s", socket_path, settings.daemon_port)
        if https.enabled():
            logger.info("Serving HTTPS for %s on %s:%s", settings.https_host, settings.https_bind, settings.https_port)
        await stop.wait()
        # An update in progress finishes or goes back before the daemon ends, however it was asked to end.
        updater.close()
        tasks.append(asyncio.create_task(updater.until_installed(), name="update"))
        if install is not None:
            install.cancel()
        for task in background:
            task.cancel()
        # The daemon handles signals itself, so sse_starlette never sees one; without this, open event
        # streams would hold the servers until their grace period ends (daemon/http_server.py).
        AppStatus.should_exit = True
        await until_done(tasks)
    socket_path.unlink(missing_ok=True)
    return shutdown.ending or Ending.STOP


async def _install_renderers() -> None:
    await asyncio.gather(obscura.install(), browser.install_browser())


async def _apply_import() -> bool:
    """Moves an import staged before the restart into place (core/migration/applying.py). One that fails is logged
    and left staged, and the daemon starts on what's there: the next start goes on with it."""
    try:
        applied = await asyncio.to_thread(applying.apply_staged, migration_home())
    except (OSError, MigrationError):
        logger.exception("Couldn't move the import into place; the next start tries again")
        return False
    if applied is None:
        return False
    logger.info(
        "Moved into place the export of %s from %s; what was here before is in %s.",
        applied.manifest.host,
        applied.manifest.exported_at,
        applied.set_aside or "nothing (there was nothing to replace)",
    )
    return True


def _supervised(adapter: Adapter, stop: asyncio.Event) -> asyncio.Task:
    return asyncio.create_task(supervise(adapter, stop), name=adapter.name)


async def until_done(tasks: list[asyncio.Task]) -> None:
    """Waits for the daemon's tasks to end. Each minute some are still running, the log says which and where each
    waits, so a stop that hangs (a model call that never answers) says what it hangs on."""
    pending = set(tasks)
    while pending:
        _, pending = await asyncio.wait(pending, timeout=_SLOW_STOP_SECONDS)
        if pending:
            waiting = "; ".join(sorted(f"{t.get_name()} at {_where(t)}" for t in pending))
            logger.warning("Still stopping: waiting for %s", waiting)


def _where(task: asyncio.Task) -> str:
    """Where the task waits: the last coroutines it awaits through, innermost last, each with its line."""
    frames = []
    coro: Any = task.get_coro()
    while coro is not None and (frame := getattr(coro, "cr_frame", None) or getattr(coro, "ag_frame", None)):
        frames.append(f"{frame.f_code.co_name} ({Path(frame.f_code.co_filename).name}:{frame.f_lineno})")
        coro = getattr(coro, "cr_await", None) or getattr(coro, "ag_await", None)
    return " → ".join(frames[-_WHERE_DEPTH:]) or "an unknown place"


def _announcer(service: AssistantService) -> Announce:
    """Tells every app a restart or stop is coming (an `ending` event)."""
    return lambda pending, taken_back: service.bus.publish(
        "ending",
        ending=pending.ending.value,
        waiting_for_runs=pending.waiting_for_runs,
        waiting_for_update=pending.waiting_for_update,
        can_take_back=pending.can_take_back,
        needed_by=pending.needed_by,
        taken_back=taken_back,
    )


def _ending(service: AssistantService, stop: asyncio.Event) -> tuple[Shutdown, Updates]:
    """The restart or stop, which waits for an update in progress, and the updater, which asks for a restart once
    it installed one."""
    root = updates.repository_root()
    updater = Updates(
        root,
        updates.default_steps(root),
        # Bound when called: the shutdown below exists by the time an update is installed.
        restart=lambda: shutdown.restart_for_update(),
        announce=lambda: service.bus.publish("update"),
        runs=service,
    )
    shutdown = Shutdown(service, stop, managers.current(), _announcer(service), updater, service.ending)
    # The assistant's restart_daemon asks through it (core/ending.py), since core can't reach the daemon.
    service.ending.restarts_with(lambda by: shutdown.request(Ending.RESTART, by))
    return shutdown, updater


def _bound(servers: list[HttpServer]) -> bool:
    """Binds every listener before the daemon says it's ready. One that can't (its port is taken) is logged and
    the daemon doesn't start, so the service manager tries again; the ones bound before it are let go."""
    for done, server in enumerate(servers):
        try:
            server.bind()
        except OSError as e:
            logger.error("Couldn't listen on %s: %s. The daemon doesn't start.", server.address, e)
            for bound in servers[:done]:
                bound.unbind()
            return False
    return True


def _listeners(app, socket_path: Path) -> list[HttpServer]:
    """The Unix socket, localhost, and HTTPS when configured (last). Only the Unix socket is
    trusted; network requests need a paired device (daemon/auth.py)."""
    servers = [
        HttpServer(trusted(app), Listener(socket=str(socket_path))),
        HttpServer(app, Listener(host="127.0.0.1", port=settings.daemon_port)),
    ]
    if https.enabled():
        servers.append(HttpServer(app, https.listener(settings.https_port)))
    return servers


async def _prune(service: AssistantService) -> None:
    """Prunes the checkpoints of conversations saved before runs pruned their own (a catch-up)."""
    try:
        if pruned := await service.prune_checkpoints():
            logger.info("Pruned %s old checkpoints.", pruned)
    except Exception:
        logger.exception("Couldn't prune old checkpoints")


async def _settle_waiting(service: AssistantService) -> None:
    """Marks the conversations left waiting for the user's answer before this start (a catch-up)."""
    try:
        await service.settle_waiting(settings.owner_id)
    except Exception:
        logger.exception("Couldn't check which conversations wait for an answer")


async def _index_conversations(service: AssistantService) -> None:
    """Lists conversations saved before the conversation list existed, records the channels of
    those listed before channels were, the summaries of those summarized before summaries were kept
    apart and the files of those listed before the files were indexed, and adds messages not yet searchable to
    the search index (a catch-up; after it, all of this happens as conversations go)."""
    try:
        added = await service.index_conversations(settings.owner_id)
        filled = await service.fill_channels(settings.owner_id)
        summarized = await service.fill_summaries(settings.owner_id)
        with_files = await service.fill_file_index(settings.owner_id)
        searchable = await service.index_messages(settings.owner_id)
    except Exception:
        logger.exception("Couldn't catch up on earlier conversations")
        return
    if added or filled or summarized or with_files or searchable:
        logger.info(
            "Added %s earlier conversations to the list, recorded channels for %s, summaries for %s and files for"
            " %s, and made %s messages searchable.",
            added,
            filled,
            summarized,
            with_files,
            searchable,
        )


async def _mark_page_conversations(service: AssistantService) -> None:
    """Marks the conversations asked from plugins' pages before their records said so (a catch-up, once)."""
    try:
        if marked := await service.mark_page_conversations(settings.owner_id):
            logger.info("Took %s conversations of plugins' pages off the lists.", marked)
    except Exception:
        logger.exception("Couldn't tell which conversations are of plugins' pages")


async def _catch_up_conversations(service: AssistantService) -> None:
    """The conversations' catch-up, titling last: it waits on the worker model, which may not answer."""
    await _mark_page_conversations(service)
    await _index_conversations(service)
    await _settle_waiting(service)
    await _title_untitled(service)


async def _title_untitled(service: AssistantService) -> None:
    """Titles the conversations without a title or tags (core/agent/titles.py)."""
    try:
        if titled := await service.title_untitled(settings.owner_id):
            logger.info("Titled %s earlier conversations.", titled)
    except Exception:
        logger.exception("Couldn't title earlier conversations")


async def _already_running(socket_path: Path) -> bool:
    if not socket_path.exists():
        return False
    transport = httpx.AsyncHTTPTransport(uds=str(socket_path))
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://lo9i", timeout=2) as http:
            return (await http.get("/health")).status_code == 200
    except httpx.TransportError:
        return False


def _stop_event() -> asyncio.Event:
    stop = asyncio.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(sig, _stopped_by, sig, stop)
    return stop


def _stopped_by(sig: signal.Signals, stop: asyncio.Event) -> None:
    """A signal stops the daemon at once; the log says which, since a stop from the apps ends the same way."""
    logger.info("Stopping: %s received (from a service manager, a script or Ctrl+C).", sig.name)
    stop.set()


def run() -> None:
    private_home.make_home()  # before anything writes in it, so it's made private
    moved = launchd.move_legacy_output()
    rotated = output.rotate(output_path())
    # Settings read .env themselves, but the model and tracing SDKs read their keys from the
    # environment, and the daemon may be started from a shell that doesn't have them.
    # A restart re-launches this process with its environment, so the keys .env added are noted and dropped
    # before it (exec_again): the new daemon reads .env afresh, and a line removed from it is gone.
    from_dotenv.update(key for key in dotenv_values(".env") if key not in os.environ)
    load_dotenv(".env", override=False)
    writer = LogWriter()
    configure(writer)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    if moved:
        logger.info(
            "Sending output to %s: the LaunchDaemon sends it to %s until start at boot is turned off and on.",
            output_path(),
            launchd.LEGACY_OUTPUT,
        )
    if rotated:
        logger.info("The output file was full: the output before is in %s.", output.kept(output_path()))
    logs = log_sources(writer, process_output(systemd.SERVICE))
    end(asyncio.run(serve(logs)))


def end(ending: Ending | None) -> None:
    """Restarts in place, or exits: cleanly when stopped, so launchd leaves it stopped (launchd.py), and when its
    service manager starts it again from new settings (a relaunch)."""
    if ending is Ending.RESTART:
        logger.info("Restarting the daemon.")
        exec_again()
    if ending is Ending.RELAUNCH:
        logger.info("Exiting, so the service manager starts the daemon from its new settings.")
        return
    if ending is None:
        # Not a clean stop, so launchd and systemd try again and this one takes over once the other exits.
        sys.exit(os.EX_TEMPFAIL)
    logger.info("The daemon stopped.")
