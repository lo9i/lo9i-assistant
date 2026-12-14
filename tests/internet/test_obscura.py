"""web_extract sends the link straight to Obscura, and reads it with the plain download (and Playwright) only when
Obscura isn't there, fails, takes too long or finds almost nothing; Obscura's install checks the release's
SHA-256."""

import asyncio
import hashlib
import io
import json
import os
import tarfile

import httpx
import pytest

from lo9i.core.config import settings
from lo9i.core.internet import browser, obscura, service
from lo9i.core.internet.fetch import FetchError
from lo9i.core.internet.results import Page
from lo9i.core.internet.service import WebService
from lo9i.core.internet.url_safety import UnsafeUrlError

_URL = "https://news.test/article"
_DOWNLOADED = Page(_URL, "Plain", "static text " * 40)
_RENDERED_HTML = "<html><head><title>Rendered</title></head><body><article><p>{}</p></article></body></html>"
_RENDERED_TEXT = "Rendered by scripts. " * 40


def _printed(text: str = _RENDERED_TEXT, kind: str = "text/html", url: str = _URL) -> bytes:
    """What Obscura's --eval prints for a page."""
    html = _RENDERED_HTML.format(text) if "html" in kind else ""
    return json.dumps({"type": kind, "url": url, "html": html}).encode()


@pytest.fixture(autouse=True)
def public(monkeypatch):
    """Every test link counts as public, without asking DNS."""

    async def check(url):
        if "127.0.0.1" in url:
            raise UnsafeUrlError(f"private: {url}")

    monkeypatch.setattr(service, "check_url", check)


@pytest.fixture
def downloaded(monkeypatch):
    """The plain download, never the network: the page it gives (or the error it raises) and the links it got."""
    page = {"value": _DOWNLOADED, "urls": []}

    async def fetch(url):
        page["urls"].append(url)
        if isinstance(page["value"], Exception):
            raise page["value"]
        return page["value"]

    monkeypatch.setattr(service, "fetch_page", fetch)
    return page


@pytest.fixture
def installed(monkeypatch):
    """Obscura is in BROWSERS_DIR (fake binaries), rendering is on."""
    monkeypatch.setattr(settings, "web_render", True)
    obscura.folder().mkdir(parents=True)
    for name in ("obscura", "obscura-worker"):
        (obscura.folder() / name).write_text("#!/bin/sh\n")
        (obscura.folder() / name).chmod(0o755)
    monkeypatch.setattr(browser, "installed", lambda: False)


class _Process:
    def __init__(self, stdout=b"", stderr=b"", returncode=0, hangs=False):
        self.stdout, self.stderr, self.returncode, self._hangs = stdout, stderr, None, hangs
        self._code = returncode
        self.pid = 4242

    async def communicate(self):
        if self._hangs:
            await asyncio.sleep(3600)
        self.returncode = self._code
        return self.stdout, self.stderr

    async def wait(self):
        self.returncode = -9
        return self.returncode


@pytest.fixture
def runs(monkeypatch):
    """Obscura's process, faked: what it prints and the commands and environments it was started with."""
    seen = {"commands": [], "process": _Process(_printed())}

    async def start(*command, env, **kwargs):
        seen["commands"].append(list(command))
        seen["env"] = env
        return seen["process"]

    monkeypatch.setattr(asyncio, "create_subprocess_exec", start)
    monkeypatch.setattr(os, "killpg", lambda pid, sig: seen.setdefault("killed", pid))
    return seen


async def test_the_link_goes_straight_to_obscura_with_stealth(downloaded, installed, runs):
    text = await WebService().extract(_URL)
    assert "Rendered by scripts." in text and downloaded["urls"] == []
    command = runs["commands"][0]
    assert command[:4] == [str(obscura.folder() / "obscura"), "--stealth", "fetch", _URL]
    assert {"networkidle0", "--timeout", "--eval"} <= set(command)
    assert "--allow-private-network" not in command


async def test_the_page_is_kept_under_the_address_it_ended_at(downloaded, installed, runs, monkeypatch):
    runs["process"] = _Process(_printed(url="https://news.test/moved"))
    page = await WebService()._read(_URL)
    assert (page.url, page.title) == ("https://news.test/moved", "Rendered")


async def test_obscura_never_gets_the_variable_that_opens_private_addresses(downloaded, installed, runs, monkeypatch):
    monkeypatch.setenv("OBSCURA_ALLOW_PRIVATE_NETWORK", "1")
    await WebService().extract(_URL)
    assert "OBSCURA_ALLOW_PRIVATE_NETWORK" not in runs["env"]


async def test_an_unsafe_link_reaches_neither_engine(downloaded, installed, runs):
    with pytest.raises(UnsafeUrlError):
        await WebService().extract("http://127.0.0.1:8765/")
    assert runs["commands"] == [] and downloaded["urls"] == []


async def test_without_obscura_the_download_stands(downloaded, runs, monkeypatch):
    monkeypatch.setattr(settings, "web_render", True)
    monkeypatch.setattr(browser, "installed", lambda: False)
    assert await WebService().extract(_URL) == _DOWNLOADED.text
    assert runs["commands"] == []


async def test_rendering_off_leaves_obscura_out(downloaded, installed, runs, monkeypatch):
    monkeypatch.setattr(settings, "web_render", False)
    assert await WebService().extract(_URL) == _DOWNLOADED.text
    assert runs["commands"] == []


async def test_a_page_that_isnt_html_goes_to_the_download(downloaded, installed, runs):
    """A PDF, JSON or plain text: Obscura wraps it in a page of its own, so the download reads it as before."""
    runs["process"] = _Process(_printed(kind="application/pdf"))
    downloaded["value"] = FetchError("Unsupported content type application/pdf")
    with pytest.raises(FetchError, match="application/pdf"):
        await WebService().extract(_URL)
    assert downloaded["urls"] == [_URL]


async def test_a_page_past_the_download_limit_is_cut_after_it_is_parsed(downloaded, installed, runs, monkeypatch):
    monkeypatch.setattr(obscura, "_MAX_HTML", 600)
    assert len(_printed()) > 600
    page = await WebService()._read(_URL)
    assert page.title == "Rendered" and "Rendered by scripts." in page.text and downloaded["urls"] == []


async def test_output_past_its_ceiling_goes_to_the_download(downloaded, installed, runs, monkeypatch):
    monkeypatch.setattr(obscura, "_MAX_OUTPUT", 100)
    assert await WebService().extract(_URL) == _DOWNLOADED.text


async def test_obscura_failing_falls_back_to_the_download(downloaded, installed, runs):
    runs["process"] = _Process(stderr=b"Error: Failed to navigate\n", returncode=1)
    assert await WebService().extract(_URL) == _DOWNLOADED.text


async def test_obscura_printing_no_page_falls_back(downloaded, installed, runs):
    runs["process"] = _Process(b"undefined")
    assert await WebService().extract(_URL) == _DOWNLOADED.text


async def test_obscura_taking_too_long_is_stopped_and_falls_back(downloaded, installed, runs, monkeypatch):
    monkeypatch.setattr(obscura, "_PROCESS_SECONDS", 0.01)
    runs["process"] = _Process(hangs=True)
    assert await WebService().extract(_URL) == _DOWNLOADED.text
    assert runs["killed"] == 4242


async def test_obscura_finding_almost_nothing_falls_back(downloaded, installed, runs):
    runs["process"] = _Process(_printed("Accept cookies"))
    assert await WebService().extract(_URL) == _DOWNLOADED.text


async def test_a_thin_obscura_read_is_kept_when_the_download_finds_less(downloaded, installed, runs):
    downloaded["value"] = Page(_URL, "Plain", "Loading…")
    runs["process"] = _Process(_printed("A short rendered note."))
    assert await WebService().extract(_URL) == "A short rendered note."


async def test_a_thin_obscura_read_is_kept_when_the_download_fails(downloaded, installed, runs):
    downloaded["value"] = FetchError("HTTP 403 for " + _URL)
    runs["process"] = _Process(_printed("A short rendered note."))
    assert await WebService().extract(_URL) == "A short rendered note."


async def test_the_download_failing_after_obscura_failed_says_why(downloaded, installed, runs):
    runs["process"] = _Process(stderr=b"Error: boom\n", returncode=1)
    downloaded["value"] = FetchError("HTTP 404 for " + _URL)
    with pytest.raises(FetchError, match="HTTP 404"):
        await WebService().extract(_URL)


async def test_a_thin_page_obscura_cant_read_goes_to_playwright(downloaded, installed, runs, monkeypatch):
    downloaded["value"] = Page(_URL, "Plain", "Loading…")
    runs["process"] = _Process(stderr=b"Error: boom\n", returncode=1)
    monkeypatch.setattr(browser, "installed", lambda: True)

    async def render(self, url):
        return Page(url, "Chromium", "Rendered by Chromium. " * 20)

    monkeypatch.setattr(browser.BrowserRenderer, "render", render)
    assert (await WebService().extract(_URL)).startswith("Rendered by Chromium.")


def _archive(names=("obscura", "obscura-worker")) -> bytes:
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as tar:
        for name in names:
            body = f"#!/bin/sh\necho {name}\n".encode()
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(body), 0o644
            tar.addfile(info, io.BytesIO(body))
    return data.getvalue()


@pytest.fixture
def release(monkeypatch):
    """GitHub, faked: the archive it serves, and the digest this system's release is pinned to."""
    served = {"body": _archive(), "urls": []}
    monkeypatch.setattr(
        obscura, "archive", lambda: ("obscura-aarch64-macos-no-render-stealth.tar.gz", served["digest"])
    )
    served["digest"] = hashlib.sha256(served["body"]).hexdigest()

    def handler(request):
        served["urls"].append(str(request.url))
        return httpx.Response(200, content=served["body"])

    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    return served


async def test_install_puts_both_binaries_together(release):
    old = obscura.folder().parent / "0.1.0"
    old.mkdir(parents=True)
    await obscura.install()
    assert obscura.installed()
    assert release["urls"] == [
        f"https://github.com/h4ckf0r0day/obscura/releases/download/v{obscura.VERSION}/obscura-aarch64-macos-no-render-stealth.tar.gz"
    ]
    assert sorted(p.name for p in obscura.folder().parent.iterdir()) == [obscura.folder().name]
    await obscura.install()
    assert len(release["urls"]) == 1


async def test_an_archive_that_doesnt_match_its_digest_is_never_installed(release):
    release["digest"] = "0" * 64
    await obscura.install()
    assert not obscura.installed()
    assert [p.name for p in obscura.folder().parent.iterdir()] == []


async def test_a_system_without_a_release_installs_nothing(release, monkeypatch):
    monkeypatch.setattr(obscura, "archive", lambda: None)
    await obscura.install()
    assert not obscura.installed() and release["urls"] == []


def test_each_supported_system_has_its_archive(monkeypatch):
    for system, machine, name in [
        ("Darwin", "arm64", "obscura-aarch64-macos-no-render-stealth.tar.gz"),
        ("Darwin", "x86_64", "obscura-x86_64-macos-no-render-stealth.tar.gz"),
        ("Linux", "aarch64", "obscura-aarch64-linux-no-render-stealth.tar.gz"),
        ("Linux", "x86_64", "obscura-x86_64-linux-no-render-stealth.tar.gz"),
    ]:
        monkeypatch.setattr("platform.system", lambda s=system: s)
        monkeypatch.setattr("platform.machine", lambda m=machine: m)
        found = obscura.archive()
        assert found is not None and found[0] == name
    monkeypatch.setattr("platform.system", lambda: "Windows")
    assert obscura.archive() is None


@pytest.mark.live
async def test_live_obscura_reads_a_javascript_page(monkeypatch):
    if not obscura.archive():
        pytest.skip("no Obscura release for this system")
    monkeypatch.setattr(settings, "web_render", True)
    await obscura.install()
    text = await WebService().extract("https://quotes.toscrape.com/js/")
    assert "Einstein" in text
