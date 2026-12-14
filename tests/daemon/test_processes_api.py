import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import httpx
import psutil
import pytest

from lo9i.core.config import settings
from lo9i.core.processes import Labels, ProcessSampler, Worker, ending
from lo9i.daemon.api import create_app
from lo9i.daemon.auth import trusted
from lo9i.daemon.runs import RunHub
from lo9i.protocol import CLIENT_HEADER

# The test's own process stands in for the daemon: the service reads the process it runs in.
DAEMON = os.getpid()


@pytest.fixture
async def http(service):
    transport = httpx.ASGITransport(app=trusted(create_app(service, RunHub())))
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1", headers={CLIENT_HEADER: "t"}) as h:
        yield h


@pytest.fixture
def spawned() -> Iterator[list[subprocess.Popen]]:
    started: list[subprocess.Popen] = []
    yield started
    for process in started:
        process.kill()
        process.wait()


def _start(spawned: list[subprocess.Popen], code: str, cwd: Path | None = None) -> subprocess.Popen:
    process = subprocess.Popen([sys.executable, "-c", code], cwd=cwd)
    spawned.append(process)
    return process


async def _rows(http: httpx.AsyncClient) -> dict[int, dict]:
    response = await http.get("/system/processes")
    assert response.status_code == 200
    return {row["pid"]: row for row in response.json()["processes"]}


async def test_the_tree_has_the_daemon_and_what_it_started(http, spawned):
    child = _start(spawned, "import time; time.sleep(60)")
    rows = await _rows(http)
    daemon = rows[DAEMON]
    assert (daemon["kind"], daemon["label"], daemon["parent"], daemon["depth"], daemon["killable"]) == (
        "daemon",
        "lo9i daemon",
        None,
        0,
        False,
    )
    row = rows[child.pid]
    assert (row["parent"], row["depth"], row["kind"], row["killable"]) == (DAEMON, 1, "command", True)
    assert "time.sleep(60)" in row["command"] and row["rss"] > 0 and row["running_seconds"] >= 0
    assert os.getppid() not in rows


async def test_a_plugins_process_is_named_after_its_plugin(http, spawned):
    folder = Path(settings.mcp_dir).expanduser() / "weather"
    folder.mkdir(parents=True)
    child = _start(spawned, "import time; time.sleep(60)", cwd=folder)
    row = (await _rows(http))[child.pid]
    assert (row["kind"], row["label"]) == ("plugin", "weather")


async def test_the_daemon_is_never_killed(http):
    started = psutil.Process(DAEMON).create_time()
    response = await http.post(f"/system/processes/{DAEMON}/kill", json={"started_at": started})
    assert response.status_code == 403
    assert psutil.pid_exists(DAEMON)


async def test_a_process_not_lo9is_is_never_killed(http):
    parent = psutil.Process(os.getppid())
    response = await http.post(f"/system/processes/{parent.pid}/kill", json={"started_at": parent.create_time()})
    assert response.status_code == 404
    assert parent.is_running()


async def test_a_pid_taken_by_another_process_since_is_refused(http, spawned):
    child = _start(spawned, "import time; time.sleep(60)")
    response = await http.post(f"/system/processes/{child.pid}/kill", json={"started_at": 1.0})
    assert response.status_code == 404
    assert child.poll() is None


async def test_a_child_ends_on_sigterm(http, spawned):
    child = _start(spawned, "import time; time.sleep(60)")
    started = (await _rows(http))[child.pid]["started_at"]
    response = await http.post(f"/system/processes/{child.pid}/kill", json={"started_at": started})
    assert response.json() == {"pid": child.pid, "how": "terminated"}
    assert child.wait(5) != 0


async def test_a_child_that_ignores_sigterm_is_killed_with_what_it_started(http, spawned, monkeypatch):
    monkeypatch.setattr(ending, "GRACE_SECONDS", 0.5)
    stubborn = "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); "
    grandchild_code = stubborn + "time.sleep(60)"
    code = (
        f"{stubborn}import subprocess, sys; p = subprocess.Popen([sys.executable, '-c', {grandchild_code!r}]);"
        " print(p.pid, flush=True); time.sleep(60)"
    )
    child = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    spawned.append(child)
    assert child.stdout is not None
    grandchild = psutil.Process(int(child.stdout.readline()))
    started = (await _rows(http))[child.pid]["started_at"]
    response = await http.post(f"/system/processes/{child.pid}/kill", json={"started_at": started})
    assert response.json() == {"pid": child.pid, "how": "killed"}
    assert child.wait(5) == -9
    grandchild.wait(5)
    assert not grandchild.is_running()


def test_a_coding_agents_worker_is_a_root_of_its_own(tmp_path):
    folder = tmp_path / "tasks" / "t1"
    # Started as workers are: through a shell that exits at once, so the worker belongs to no one.
    started = subprocess.run(
        [
            "/bin/sh",
            "-c",
            '"$@" </dev/null >/dev/null 2>&1 & echo $!',
            "sh",
            sys.executable,
            "-c",
            "import time; time.sleep(60)",
            str(folder),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    worker = psutil.Process(int(started.stdout))
    try:
        labels = Labels([Worker(worker.pid, "Claude Code", "t1", "Fix the tests", str(folder))])
        sampler = ProcessSampler()
        row = next(r for r in sampler.tree(labels).processes if r.pid == worker.pid)
        assert (row.parent, row.depth, row.kind, row.label, row.killable) == (None, 0, "agent", "Claude Code", True)
        assert row.detail == "t1 · Fix the tests"
        # Another process with the worker's pid but not its folder isn't the worker.
        assert all(
            r.pid != worker.pid
            for r in sampler.tree(Labels([Worker(worker.pid, "C", "t1", "", "/elsewhere")])).processes
        )
    finally:
        worker.kill()
        worker.wait(5)
