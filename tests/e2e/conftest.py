"""End-to-end fixtures: the built frontend served by `vite preview`, with /api proxied to
pytest-django's live server (test database, eager Celery, fake model provider)."""
import os
import shutil
import socket
import subprocess
import time
import urllib.request
from pathlib import Path

import pytest

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_for(url: str, process: subprocess.Popen, seconds: float = 30) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"vite preview exited with code {process.returncode}")
        try:
            with urllib.request.urlopen(url, timeout=1):
                return
        except OSError:
            time.sleep(0.2)
    raise RuntimeError(f"vite preview did not start at {url}")


@pytest.fixture(scope="session")
def frontend_url(live_server):
    """Build the frontend and serve it; /api goes to the live Django server."""
    npm = shutil.which("npm")
    if npm is None or not (FRONTEND / "node_modules").exists():
        pytest.skip("Node and the frontend packages are needed: cd frontend && npm install")
    build = subprocess.run([npm, "run", "build"], cwd=FRONTEND, capture_output=True, text=True)
    if build.returncode != 0:
        pytest.fail(f"Frontend build failed:\n{build.stdout[-3000:]}\n{build.stderr[-3000:]}")

    port = _free_port()
    env = {**os.environ, "API_TARGET": live_server.url}
    process = subprocess.Popen(
        [npm, "exec", "--", "vite", "preview", "--host", "127.0.0.1", "--port", str(port), "--strictPort"],
        cwd=FRONTEND,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        _wait_for(url, process)
        yield url
    finally:
        os.killpg(process.pid, 15)
        process.wait(timeout=10)


@pytest.fixture(scope="session", autouse=True)
def _allow_sync_db_with_playwright():
    """Playwright's sync API keeps an event loop in the test thread, which makes Django refuse
    database calls from that thread (creating the test database, the test's own queries).
    Allowed only while the e2e tests run; the setting is removed afterwards."""
    previous = os.environ.get("DJANGO_ALLOW_ASYNC_UNSAFE")
    os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
    yield
    if previous is None:
        del os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"]
    else:
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = previous


@pytest.fixture(scope="session")
def base_url(frontend_url):
    """Replaces pytest-base-url's fixture (deprecated in pytest 9): pages open on the frontend."""
    return frontend_url
