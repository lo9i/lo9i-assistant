"""Who may use the daemon.

The Unix socket is trusted: only the owner's user can open it. Every network request, on the
localhost port or HTTPS, must come from a paired device: a browser that entered a one-time code
from a trusted client and got a token, kept in a cookie. 127.0.0.1 isn't trusted, because port
forwarding and proxies make remote traffic arrive from there.

Without a device, the network only reaches /health, pairing (with a pairing code, or the setup code for the
first device), signing in with a passkey (daemon/passkeys.py) or an emailed link (daemon/sign_in.py), and the web
UI's files (its login page). Revoking a device ends its open event
streams.

A device the owner marked from the Unix socket as this computer's own browser (`Device.this_computer`) counts as
the owner too, but only on the localhost port from a loopback address (`on_this_computer`): the mark can't be set
over the network, and its token used anywhere else (over HTTPS, from another host) is an ordinary device's.

A channel plugin's process (core/channels/) sends the token the daemon gave it when it started
instead. That token reaches only its own channel's routes, `/channels/<name>/...`. A plugin that sends notices
(core/mcp/notices.py) or calls other plugins' tools (core/mcp/calls.py) sends its own (core/mcp/plugin_token.py),
which reaches only `POST /plugins/<name>/notices` and `POST /plugins/<name>/calls`.
"""

import asyncio
import contextlib
import ipaddress
import logging
import time
from collections import defaultdict, deque
from collections.abc import AsyncIterator, Callable, Iterator
from datetime import timedelta
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.requests import HTTPConnection
from starlette.types import ASGIApp, Receive, Scope, Send

from lo9i.core.agent import AssistantService, Device, DeviceError, PairingCode
from lo9i.core.config import settings
from lo9i.core.devices import UNUSED_LIFETIME
from lo9i.core.i18n import message, said
from lo9i.core.mcp import plugin_token
from lo9i.daemon.web_ui import is_web_ui

logger = logging.getLogger(__name__)

# The cookie's name before it was named after the installation; still read, and moved to the new name once used.
COOKIE = "lo9i_device"
_TRUSTED = "lo9i.trusted"
# A sign-in's last step comes from the browser that signed in, maybe unpaired; its one-time state
# proves it (core/oauth.py). A passkey proves the device it belongs to (core/passkeys.py), an emailed link's token
# that the owner's mailbox got it (core/sign_in_links.py).
_OPEN_PATHS = {
    "/health",
    "/auth/pair",
    "/auth/pair/token",
    "/oauth/finish",
    "/auth/passkey",
    "/auth/passkey/options",
    "/auth/sign-in",
    "/auth/link",
    "/auth/link/finish",
}


class ThisComputer(BaseModel):
    on: bool


class Marked(BaseModel):
    ok: bool = True


class PairRequest(BaseModel):
    code: str
    name: str


class PairedWithToken(BaseModel):
    device: Device
    # For a client that isn't a browser page (a browser extension): it sends it as Authorization:
    # Bearer, since a browser keeps the cookie from it. Shown once; revoked with the device.
    token: str


class Revoked(BaseModel):
    ok: bool = True


class Me(BaseModel):
    """The caller: a trusted client (Unix socket), or the paired device it is."""

    trusted: bool
    device: Device | None


def trusted(app: ASGIApp) -> ASGIApp:
    """Marks every request as trusted. Wraps the app on the Unix socket only."""

    async def marked(scope: Scope, receive: Receive, send: Send) -> None:
        await app({**scope, _TRUSTED: True} if scope["type"] == "http" else scope, receive, send)

    return marked


def is_trusted(request: Request) -> bool:
    return bool(request.scope.get(_TRUSTED))


def channel_of(request: Request) -> str | None:
    """The channel plugin making the request, when it carries a channel's token."""
    return getattr(request.state, "channel", None)


def plugin_of(request: Request) -> str | None:
    """The plugin making the request, when it carries a plugin's token (core/mcp/plugin_token.py)."""
    return getattr(request.state, "plugin", None)


def device_of(request: Request) -> Device | None:
    """The paired device making a network request; None on the Unix socket."""
    return getattr(request.state, "device", None)


def on_this_computer(request: Request) -> bool:
    """Whether the request is the owner's browser on this computer: a device the owner marked as such, on the
    localhost port (plain HTTP, never the HTTPS listener) from a loopback address."""
    device = device_of(request)
    server = request.scope.get("server") or ("", 0)
    return (
        device is not None
        and device.this_computer
        and request.url.scheme == "http"
        and server[1] == settings.daemon_port
        and _loopback(ip_of(request))
    )


def _loopback(ip: str) -> bool:
    try:
        return ipaddress.ip_address(ip).is_loopback
    except ValueError:
        return False


class PairingLimiter:
    """Wrong codes allowed per IP and in total within a window, so a code can't be guessed."""

    def __init__(
        self,
        per_ip: int = 5,
        total: int = 20,
        window_seconds: float = 900,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._per_ip, self._total, self._window, self._clock = per_ip, total, window_seconds, clock
        self._failures: dict[str, deque[float]] = defaultdict(deque)

    def blocked(self, ip: str) -> bool:
        self._forget_old()
        return len(self._failures[ip]) >= self._per_ip or self._count() >= self._total

    def failed(self, ip: str) -> None:
        self._failures[ip].append(self._clock())

    def _count(self) -> int:
        return sum(len(times) for times in self._failures.values())

    def _forget_old(self) -> None:
        oldest = self._clock() - self._window
        for times in self._failures.values():
            while times and times[0] < oldest:
                times.popleft()


class DeviceStreams:
    """The event streams each device has open, so revoking it ends them at once."""

    def __init__(self) -> None:
        self._ends: dict[str, set[asyncio.Event]] = defaultdict(set)

    async def guard[T](self, events: AsyncIterator[T], device: Device | None) -> AsyncIterator[T]:
        if device is None:
            async for item in events:
                yield item
            return
        with self.watching(device.id) as ended:
            async for item in _until(events, ended):
                yield item

    @contextlib.contextmanager
    def watching(self, device_id: str) -> Iterator[asyncio.Event]:
        """An event set when the device is revoked, for a connection that stays open (a page's
        WebSocket, daemon/page_sockets.py)."""
        ended = asyncio.Event()
        self._ends[device_id].add(ended)
        try:
            yield ended
        finally:
            self._ends[device_id].discard(ended)

    def end(self, device_id: str) -> None:
        for ended in self._ends.pop(device_id, set()):
            ended.set()


class DeviceCookie:
    """The browser cookie that keeps a device's token, named after this installation (core/devices.py
    `installation_id`), so another lo9i on the same host never replaces it; without one, the old shared name."""

    def __init__(self, installation: str = "") -> None:
        self.name = f"{COOKIE}_{installation}" if installation else COOKIE

    def token(self, request: HTTPConnection) -> str:
        """The token the browser keeps for this installation, or under the old name."""
        return request.cookies.get(self.name) or request.cookies.get(COOKIE, "")

    def set(self, response: Response, token: str) -> None:
        """Sent back only over HTTPS, to this site, and never to scripts."""
        lifetime = int(UNUSED_LIFETIME / timedelta(seconds=1))
        response.set_cookie(self.name, token, max_age=lifetime, path="/", secure=True, httponly=True, samesite="strict")

    def kept(self, request: Request, response: Response, token: str) -> None:
        """Kept for as long as the device is in use. A token under the old name moves to this one, and only then is
        the old one deleted: another lo9i on this host may be using it."""
        if request.cookies.get(self.name) == token:
            self.set(response, token)
        elif request.cookies.get(COOKIE) == token:
            self.set(response, token)
            self._forget_old(response)

    def clear(self, request: Request, response: Response) -> None:
        """Signed out: its cookie goes, and the old name's when it held this device's token."""
        response.delete_cookie(self.name, path="/")
        if request.cookies.get(COOKIE) == self.token(request):
            self._forget_old(response)

    def _forget_old(self, response: Response) -> None:
        if self.name != COOKIE:
            response.delete_cookie(COOKIE, path="/")


def require_device(app: FastAPI, service: AssistantService, cookie: DeviceCookie) -> None:
    @app.middleware("http")
    async def check(request: Request, call_next):
        if is_trusted(request) or request.url.path in _OPEN_PATHS or is_web_ui(request.url.path):
            return await call_next(request)
        token = token_of(request, cookie)
        if token and (channel := service.channels_hub.channel_for(token)) is not None:
            return await _as_channel(request, call_next, channel)
        if token and (plugin := plugin_token.plugin_for(token)) is not None:
            return await _as_plugin(request, call_next, plugin)
        device = await service.device_for_token(token, ip_of(request)) if token else None
        if device is None:
            return JSONResponse({"detail": "This device isn't paired."}, status_code=401)
        request.state.device = device
        response = await call_next(request)
        cookie.kept(request, response, token)
        return response


async def _as_channel(request: Request, call_next, channel: str):
    if not request.url.path.startswith(f"/channels/{channel}/"):
        return JSONResponse({"detail": "A channel's token reaches only its own channel's routes."}, status_code=403)
    request.state.channel = channel
    return await call_next(request)


async def _as_plugin(request: Request, call_next, plugin: str):
    own = {f"/plugins/{plugin}/notices", f"/plugins/{plugin}/calls"}
    if request.method != "POST" or request.url.path not in own:
        return JSONResponse({"detail": "A plugin's token reaches only its own notices and calls."}, status_code=403)
    request.state.plugin = plugin
    return await call_next(request)


def add_device_routes(app: FastAPI, service: AssistantService, streams: DeviceStreams, cookie: DeviceCookie) -> None:
    limiter = PairingLimiter()

    async def paired(body: PairRequest, request: Request) -> tuple[Device, str]:
        ip = ip_of(request)
        if limiter.blocked(ip):
            raise HTTPException(429, said("Too many wrong codes. Wait a few minutes and try again."))
        try:
            device, token = await service.pair_device(body.code, body.name, ip)
        except DeviceError as e:
            limiter.failed(ip)
            logger.warning("Wrong pairing code from %s", ip)
            raise HTTPException(400, message(e)) from e
        logger.info("Paired device %s (%s) from %s", device.name, device.id, ip)
        return device, token

    @app.post("/auth/pair")
    async def pair(body: PairRequest, request: Request, response: Response) -> Device:
        """Pairs this browser with a code from a trusted client, and sets its token cookie."""
        device, token = await paired(body, request)
        cookie.set(response, token)
        return device

    @app.post("/auth/pair/token")
    async def pair_for_token(body: PairRequest, request: Request) -> PairedWithToken:
        """Pairs a client that keeps its own token (a browser extension, whose requests carry no
        cookie of the browser's) with a code from a trusted client, and gives it the token."""
        device, token = await paired(body, request)
        return PairedWithToken(device=device, token=token)

    @app.get("/auth/me")
    async def me(request: Request) -> Me:
        return Me(trusted=is_trusted(request), device=device_of(request))

    @app.post("/auth/logout")
    async def logout(request: Request, response: Response) -> Me:
        """Unpairs the calling device."""
        device = device_of(request)
        if device is not None:
            await _revoke(service, streams, device.id)
        cookie.clear(request, response)
        return Me(trusted=is_trusted(request), device=None)

    _add_device_list_routes(app, service, streams)


def _add_device_list_routes(app: FastAPI, service: AssistantService, streams: DeviceStreams) -> None:
    @app.get("/devices")
    async def device_list() -> list[Device]:
        return await service.list_devices()

    @app.post("/devices/pairing")
    async def open_pairing() -> PairingCode:
        """A one-time code for pairing another device."""
        return await service.open_device_pairing()

    @app.put("/devices/{device_id}/this-computer")
    async def mark_this_computer(device_id: str, body: ThisComputer, request: Request) -> Marked:
        """Marks a device as this computer's own browser, or takes the mark away. Only on the Unix socket: a device
        can't vouch for itself."""
        if not is_trusted(request):
            raise HTTPException(403, said("Only the app on this computer can mark a device as this computer's."))
        try:
            await service.mark_this_computer(device_id, body.on)
        except DeviceError as e:
            raise HTTPException(404, message(e)) from e
        logger.info("Device %s %s this computer's browser", device_id, "marked as" if body.on else "no longer")
        return Marked()

    @app.delete("/devices/{device_id}")
    async def revoke(device_id: str) -> Revoked:
        await _revoke(service, streams, device_id)
        return Revoked()


async def _revoke(service: AssistantService, streams: DeviceStreams, device_id: str) -> None:
    try:
        await service.revoke_device(device_id)
    except DeviceError as e:
        raise HTTPException(404, message(e)) from e
    streams.end(device_id)
    logger.info("Revoked device %s", device_id)


async def _until[T](events: AsyncIterator[T], ended: asyncio.Event) -> AsyncIterator[T]:
    """The events until `ended` is set."""
    iterator = aiter(events)
    stop = asyncio.ensure_future(ended.wait())
    following: asyncio.Future[Any] | None = None
    try:
        while True:
            following = asyncio.ensure_future(anext(iterator))
            await asyncio.wait({following, stop}, return_when=asyncio.FIRST_COMPLETED)
            if not following.done():
                return
            try:
                item = following.result()
            except StopAsyncIteration:
                return
            yield item
    finally:
        stop.cancel()
        await _stop(following)


async def _stop(following: asyncio.Future[Any] | None) -> None:
    """Ends a pending read of the guarded stream, so its cleanup runs. Left pending, the task would hold
    the stream open after its reader left (a disconnected browser stayed listed as a connected client)."""
    if following is None or following.done():
        return
    following.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await following


def token_of(request: HTTPConnection, cookie: DeviceCookie) -> str:
    """The device token a request or WebSocket carries: the browser's cookie, or a bearer token."""
    bearer = request.headers.get("authorization", "")
    return cookie.token(request) or bearer.removeprefix("Bearer ").strip()


def ip_of(request: Request) -> str:
    """The address the request came from, as the device's last use records it."""
    return request.client.host if request.client else ""
