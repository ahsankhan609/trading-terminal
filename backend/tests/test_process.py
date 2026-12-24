"""The real process, started the way the desktop app starts it."""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from conftest import TOKEN

VENV_PYTHON = Path(sys.prefix) / "Scripts" / "python.exe"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def process():
    port = _free_port()
    env = os.environ | {
        "MT_API_PORT": str(port),
        "MT_API_TOKEN": TOKEN,
        "MT_PARENT_WATCH": "1",
        "MT_PRICES": "false",  # never open the real MT5
        "MT_DB_PORT": "1",
        "MT_DB_PASSWORD": "unused",
    }
    child = subprocess.Popen(  # noqa: S603
        [VENV_PYTHON, "-m", "macro_terminal"],
        cwd=Path(__file__).parents[1],
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    yield child, f"http://127.0.0.1:{port}"
    child.kill()


def test_starts_without_a_database_and_exits_with_its_parent(process):
    child, url = process
    deadline = time.monotonic() + 60
    while True:
        try:
            health = httpx.get(f"{url}/health", headers={"X-MT-Token": TOKEN}).json()
            if health["state"] == "error":
                break
        except httpx.TransportError:
            pass
        assert time.monotonic() < deadline, "backend did not start"
        time.sleep(0.1)
    assert "Docker Desktop" in health["message"]

    child.stdin.close()  # what Windows does when the desktop app ends or crashes
    child.wait(timeout=10)
    with pytest.raises(httpx.TransportError):
        httpx.get(f"{url}/health")
