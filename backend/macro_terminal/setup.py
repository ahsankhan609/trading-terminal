"""The first start on a computer: the file .env, and the app in Docker. helper.py calls it.

It is safe to run every time. It never replaces an existing .env or a database.
"""

import contextlib
import logging
import os
import re
import secrets
import socket
import threading
import time
import urllib.request
from collections.abc import Callable, Iterator
from pathlib import Path

from .docker_host import DockerHost, run

log = logging.getLogger(__name__)

Say = Callable[[str], None]

IMAGE = "macro-terminal-app"
BUILD_TAKES = 3600.0
READY_TAKES = 180.0
PORTS = range(5434, 5500)


class SetupFailed(Exception):
    """The message is written for the user."""


def _free(port: int) -> bool:
    with socket.socket() as one:
        return one.connect_ex(("127.0.0.1", port)) != 0


def write_env(root: Path, *, free: Callable[[int], bool] = _free) -> bool:
    """Makes .env with random passwords. False when it was complete already."""
    file = root / ".env"
    text = file.read_text(encoding="utf-8") if file.exists() else ""
    before = text
    if not text:
        # Another PostgreSQL may use the usual ports.
        port = next((p for p in PORTS if free(p)), PORTS[0])
        text = (root / ".env.example").read_text(encoding="utf-8")
        text = text.replace("change-me", secrets.token_hex(24)).replace("5434", str(port))
    if not re.search(r"^MT_HELPER_TOKEN=\S{16,}", text, re.MULTILINE):
        text = f"{text.rstrip()}\nMT_HELPER_TOKEN={secrets.token_hex(24)}\n"
    if text == before:
        return False
    part = file.with_suffix(".part")
    part.write_text(text, encoding="utf-8")
    part.replace(file)
    return True


def code_version(root: Path) -> str:
    code, version = run(["git", "-C", str(root), "rev-parse", "--short", "HEAD"], 10)
    return version if code == 0 else "unknown"


def compose(root: Path, *arguments: str, seconds: float = BUILD_TAKES) -> None:
    code, output = run(["docker", "compose", "--project-directory", str(root), *arguments], seconds)
    if code != 0:
        log.error("docker compose %s: %s", arguments[0], output[-1500:])
        raise SetupFailed(
            "Docker could not do it. Is there internet? Details are in data\\helper.log."
        )


def build(root: Path) -> None:
    """The app of this version in Docker. The old one runs until it is there."""
    os.environ["MT_CODE"] = code_version(root)  # docker-compose.yml reads it
    compose(root, "build", "app")


@contextlib.contextmanager
def _patience(say: Say) -> Iterator[None]:
    """A line for every minute, so that nobody closes the window."""
    done = threading.Event()

    def tell() -> None:
        minutes = 0
        while not done.wait(60):
            minutes += 1
            say(f"  Still building. {minutes} min so far.")

    threading.Thread(target=tell, daemon=True).start()
    try:
        yield
    finally:
        done.set()


def start_app(root: Path, address: str, say: Say, *, host: DockerHost | None = None) -> bool:
    """Docker first, then what docker-compose.yml describes. True when it was the first time."""
    code, _ = run(["docker", "--version"], 30)
    if code != 0:
        raise SetupFailed("Docker Desktop is not installed yet. See the README.")
    (host or DockerHost(root)).ensure(say, database=False)
    first = run(["docker", "image", "inspect", IMAGE], 30)[0] != 0
    if first:
        say("Building the app. This happens only once, and takes 5 to 10 minutes.")
        with _patience(say):
            build(root)
    say("Starting the app.")
    compose(root, "up", "--detach")
    end = time.monotonic() + READY_TAKES
    while time.monotonic() < end:
        with contextlib.suppress(OSError), urllib.request.urlopen(address, timeout=3):  # noqa: S310
            return first
        time.sleep(1)
    raise SetupFailed("The app does not answer. Look at it in Docker Desktop, under Containers.")
