"""Renders pages with Obscura (https://github.com/h4ckf0r0day/obscura, Apache-2.0), a headless browser in Rust
with V8, so pages built by JavaScript read like any other. It runs as a command per page: `obscura fetch` with the
page's HTML on stdout, which the same extraction as a plain download turns into text.

The daemon downloads a pinned release for this system into BROWSERS_DIR at start, checked against its SHA-256, so
nothing runs that wasn't the release looked at here. Obscura blocks private and internal addresses itself, for the
page and every request it makes; it can't apply the user's domain blocklist to those requests, so it isn't used
while one is set (core/internet/policy.py) and Playwright, which can, renders instead (core/internet/browser.py).
"""

import asyncio
import contextlib
import hashlib
import logging
import os
import platform
import shutil
import signal
import tarfile
from pathlib import Path

import httpx

from lo9i.core.config import settings
from lo9i.core.internet.fetch import html_title, html_to_markdown
from lo9i.core.internet.results import Page

logger = logging.getLogger(__name__)

VERSION = "0.2.9"
# The release's archives without screenshots (not needed for text, and smaller), by (system, machine).
_ARCHIVES = {
    ("macos", "aarch64"): "b3de912fbe7a890cf1e148d19f3e97133a6fe2f2df7f54e9619d9a92f482777f",
    ("macos", "x86_64"): "5bd8b067e2fabd0989496b91c543f74a1ec00e44499e29018553b0152a69ec11",
    ("linux", "aarch64"): "2e3257b1d6c73c5dd39d37bc5565442cb806140427b35042d479da9d8b1235d0",
    ("linux", "x86_64"): "49e252e1d030f367fd1c8cbf62a456b70cbacf4be5e848cb96f39eaec3b5aad5",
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
_MAX_BYTES = 5_000_000
# Would let pages reach private addresses; never passed on from the daemon's environment.
_PRIVATE_NETWORK_VARIABLE = "OBSCURA_ALLOW_PRIVATE_NETWORK"
_install_lock = asyncio.Lock()


class ObscuraError(Exception):
    pass


def _root() -> Path:
    return Path(settings.browsers_dir).expanduser() / "obscura"


def folder() -> Path:
    """Where this version's binaries are."""
    return _root() / VERSION


def archive() -> tuple[str, str] | None:
    """This system's archive name and its SHA-256, or None where Obscura has no release."""
    key = (_SYSTEMS.get(platform.system(), ""), _MACHINES.get(platform.machine().lower(), ""))
    digest = _ARCHIVES.get(key)
    return (f"obscura-{key[1]}-{key[0]}-no-render.tar.gz", digest) if digest else None


def installed() -> bool:
    return all(os.access(folder() / name, os.X_OK) for name in _BINARIES)


def usable() -> bool:
    """Rendering is on, no domain is blocked (which Obscura couldn't apply to a page's requests), and it's here."""
    return settings.web_render and not settings.web_blocked_domains and installed()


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
    partial = _root() / f".{VERSION}.partial"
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
    """The page after its scripts ran. Raises ObscuraError when it fails or takes too long."""
    html = await _fetch_html(url)
    return Page(url, html_title(html), await asyncio.to_thread(html_to_markdown, html, url))


async def _fetch_html(url: str) -> str:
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
    return stdout[:_MAX_BYTES].decode(errors="replace")


def _command(url: str) -> list[str]:
    return [
        str(folder() / "obscura"),
        "fetch",
        url,
        "--dump",
        "html",
        "--quiet",
        "--wait-until",
        "networkidle0",
        "--timeout",
        str(_PAGE_SECONDS),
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
