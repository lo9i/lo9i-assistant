"""Reads pages with Obscura (https://github.com/h4ckf0r0day/obscura, Apache-2.0), a headless browser in Rust
with V8, so pages built by JavaScript read like any other. It runs as a command per page: `obscura --stealth fetch`
with the link itself, printing the page's content type, address and, for an HTML page, its HTML after the scripts
ran, which the same extraction as a plain download turns into text. Anything else (a PDF, JSON, plain text) is left
to the plain download (core/internet/fetch.py), which reads those as before.

The daemon downloads a pinned release for this system into BROWSERS_DIR at start, checked against its SHA-256, so
nothing runs that wasn't the release looked at here. It's the stealth build, whose `--stealth` blocks trackers' and
ads' domains (the build without it only changes the fingerprint). Obscura refuses private, loopback and link-local
addresses itself, for the page, its redirects and every request it makes; it's never given
`--allow-private-network` or the variable that does the same.
"""

import asyncio
import contextlib
import hashlib
import json
import logging
import os
import platform
import shutil
import signal
import tarfile
from pathlib import Path

import httpx

from lo9i.core.config import settings
from lo9i.core.internet.fetch import NO_TEXT, html_title, html_to_markdown
from lo9i.core.internet.results import Page

logger = logging.getLogger(__name__)

VERSION = "0.2.9"
# Without screenshots (not needed for text, and smaller), with the stealth transport (tracker blocking).
_BUILD = "no-render-stealth"
# The release's archives of that build, by (system, machine).
_ARCHIVES = {
    ("macos", "aarch64"): "af9a491f0d091cd9781258c8facfb7fbc3db227e351ec3615a29949301692d92",
    ("macos", "x86_64"): "2c3802746e448e4e17f07abf60bc57300533f241ad95a0e56127a729b0d8af87",
    ("linux", "aarch64"): "d3b1528168a499b4899c2e1b3e90d9fcffb6bae02c6e82c113f9156e6b9a2809",
    ("linux", "x86_64"): "1183953f5858e351ac9236df6cfa9bffd45948a9238949994d4d5c3a242ab6da",
}
_RELEASES = "https://github.com/h4ckf0r0day/obscura/releases/download"
# `obscura` starts `obscura-worker` beside it, so both are kept together.
_BINARIES = ("obscura", "obscura-worker")
_SYSTEMS = {"Darwin": "macos", "Linux": "linux"}
_MACHINES = {"arm64": "aarch64", "aarch64": "aarch64", "x86_64": "x86_64", "amd64": "x86_64"}
_DOWNLOAD_TIMEOUT = 600
# Obscura's own limit for loading the page; the process gets a little more to settle and print it.
_PAGE_SECONDS = 20
_PROCESS_SECONDS = _PAGE_SECONDS + 10
# As much of a page's HTML as a plain download keeps (core/internet/fetch.py). What Obscura prints is the whole
# page in JSON, cut only after it's parsed; past _MAX_OUTPUT it's left to the plain download.
_MAX_HTML = 5_000_000
_MAX_OUTPUT = 32_000_000
# Would let pages reach private addresses; never passed on from the daemon's environment.
_PRIVATE_NETWORK_VARIABLE = "OBSCURA_ALLOW_PRIVATE_NETWORK"
# What the page holds once its scripts ran, as one line of JSON: the HTML only for an HTML page.
_READ_PAGE = (
    "JSON.stringify({type: document.contentType, url: location.href, "
    'html: /html/.test(document.contentType) ? document.documentElement.outerHTML : ""})'
)
_install_lock = asyncio.Lock()


class ObscuraError(Exception):
    pass


def _root() -> Path:
    return Path(settings.browsers_dir).expanduser() / "obscura"


def folder() -> Path:
    """Where this version's binaries are."""
    return _root() / f"{VERSION}-{_BUILD}"


def archive() -> tuple[str, str] | None:
    """This system's archive name and its SHA-256, or None where Obscura has no release."""
    key = (_SYSTEMS.get(platform.system(), ""), _MACHINES.get(platform.machine().lower(), ""))
    digest = _ARCHIVES.get(key)
    return (f"obscura-{key[1]}-{key[0]}-{_BUILD}.tar.gz", digest) if digest else None


def installed() -> bool:
    return all(os.access(folder() / name, os.X_OK) for name in _BINARIES)


def usable() -> bool:
    return settings.web_render and installed()


async def install() -> None:
    """Downloads this system's release once; safe to call repeatedly. A failure is logged, and pages are read
    without Obscura until the next start."""
    async with _install_lock:
        if installed() or (found := archive()) is None:
            return
        try:
            await _install(*found)
        except (httpx.HTTPError, OSError, tarfile.TarError, ObscuraError) as e:
            logger.error("Obscura install failed: %s", e)


async def _install(name: str, digest: str) -> None:
    logger.info("Installing Obscura %s for page rendering into %s", VERSION, folder())
    _root().mkdir(parents=True, exist_ok=True)
    download = _root() / f".{name}"
    try:
        await _download(f"{_RELEASES}/v{VERSION}/{name}", download, digest)
        await asyncio.to_thread(_unpack, download)
    finally:
        download.unlink(missing_ok=True)


async def _download(url: str, to: Path, digest: str) -> None:
    sha = hashlib.sha256()
    async with (
        httpx.AsyncClient(timeout=_DOWNLOAD_TIMEOUT, follow_redirects=True) as client,
        client.stream("GET", url) as response,
    ):
        response.raise_for_status()
        with to.open("wb") as file:
            async for chunk in response.aiter_bytes():
                sha.update(chunk)
                await asyncio.to_thread(file.write, chunk)
    if sha.hexdigest() != digest:
        raise ObscuraError(f"{url} doesn't match its SHA-256")


def _unpack(download: Path) -> None:
    """Both binaries into a folder of their own, moved into place whole; older versions go."""
    partial = _root() / f".{folder().name}.partial"
    shutil.rmtree(partial, ignore_errors=True)
    with tarfile.open(download, "r:gz") as tar:
        for name in _BINARIES:
            tar.extract(tar.getmember(name), partial, filter="data")
            (partial / name).chmod(0o755)
    shutil.rmtree(folder(), ignore_errors=True)
    partial.rename(folder())
    for old in _root().iterdir():
        if old.is_dir() and old != folder():
            shutil.rmtree(old, ignore_errors=True)


async def render(url: str) -> Page:
    """The HTML page at `url` as text, after its scripts ran. Raises ObscuraError when it fails, takes too long,
    isn't an HTML page or has no readable text."""
    read = _parsed(await _run(url), url)
    text = await asyncio.to_thread(html_to_markdown, read["html"], read["url"])
    if text == NO_TEXT:
        raise ObscuraError(f"No readable text in {url}")
    return Page(read["url"], html_title(read["html"]), text)


def _parsed(output: str, url: str) -> dict[str, str]:
    try:
        read = json.loads(output)
    except ValueError as e:
        raise ObscuraError(f"Obscura printed no page for {url}") from e
    if not isinstance(read, dict) or not all(isinstance(read.get(k), str) for k in ("type", "url", "html")):
        raise ObscuraError(f"Obscura printed no page for {url}")
    if not read["html"]:
        raise ObscuraError(f"{url} isn't an HTML page ({read['type'] or 'unknown type'})")
    return read | {"html": read["html"][:_MAX_HTML]}


async def _run(url: str) -> str:
    proc = await asyncio.create_subprocess_exec(
        *_command(url),
        env={k: v for k, v in os.environ.items() if k != _PRIVATE_NETWORK_VARIABLE},
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        # Its own process group, so its worker goes with it on a timeout or a cancel.
        start_new_session=True,
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=_PROCESS_SECONDS)
    except TimeoutError as e:
        raise ObscuraError(f"Obscura took over {_PROCESS_SECONDS}s for {url}") from e
    finally:
        await _stop(proc)
    if proc.returncode != 0:
        raise ObscuraError(_first_line(stderr) or f"Obscura exited with {proc.returncode} for {url}")
    if len(stdout) > _MAX_OUTPUT:
        raise ObscuraError(f"{url} is over {_MAX_OUTPUT // 1_000_000} MB")
    return stdout.decode(errors="replace")


def _command(url: str) -> list[str]:
    return [
        str(folder() / "obscura"),
        "--stealth",
        "fetch",
        url,
        "--quiet",
        "--wait-until",
        "networkidle0",
        "--timeout",
        str(_PAGE_SECONDS),
        "--eval",
        _READ_PAGE,
    ]


async def _stop(proc: asyncio.subprocess.Process) -> None:
    if proc.returncode is not None:
        return
    with contextlib.suppress(ProcessLookupError):
        os.killpg(proc.pid, signal.SIGKILL)
    await proc.wait()


def _first_line(stderr: bytes) -> str:
    lines = [line for line in stderr.decode(errors="replace").splitlines() if line.strip()]
    return lines[0][:300] if lines else ""
