"""Starts Docker and the database for the user, and stops them if they were started here.

Everything in here blocks, so it runs in a thread.
"""

import logging
import os
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path

import psutil

from .config import Config

log = logging.getLogger(__name__)

CONTAINER = "macro-terminal-db"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # only on Windows
DESKTOP = Path(os.environ.get("ProgramFiles", "")) / "Docker" / "Docker" / "Docker Desktop.exe"
PROCESSES = {"docker desktop.exe", "com.docker.backend.exe"}
INSTALLER = "docker desktop installer"
ENGINE_TAKES = 240.0  # seconds: 25 is normal, but not when Windows itself has just started
UPDATE_TAKES = 1800.0
OPEN_AGAIN = 20.0  # seconds without any process of Docker, before it is opened once more
FIRST_DOWNLOAD = 3600.0
STOP_TAKES = 60.0

Say = Callable[[str], None]


class DockerProblem(Exception):
    """The message is written for the user."""


def run(arguments: list[str], timeout: float) -> tuple[int, str]:
    """The exit code and the output. Never raises: a program that is missing or hangs gives 1."""
    try:
        done = subprocess.run(  # noqa: S603
            arguments,
            # Not the pipe from the desktop app: Git waits for ever on that one.
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=NO_WINDOW,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, type(exc).__name__
    return done.returncode, (done.stdout + done.stderr).strip()


def database_tool(
    config: Config, arguments: list[str], *, stdin: bool = False
) -> tuple[list[str], dict[str, str]]:
    """How to run a program of PostgreSQL: the arguments and the environment.

    On Windows those in the container of the database are used, in Docker those beside the app.
    """
    if not config.helper:
        return ["docker", "exec", *(["-i"] if stdin else []), CONTAINER, *arguments], {**os.environ}
    return arguments, {
        **os.environ,
        "PGHOST": config.db_host,
        "PGPORT": str(config.db_port),
        "PGPASSWORD": config.db_password.get_secret_value(),
    }


def _names() -> list[str]:
    return [(p.info["name"] or "").lower() for p in psutil.process_iter(["name"])]


def processes_exist() -> bool:
    return any(name in PROCESSES for name in _names())


def is_updating() -> bool:
    """Docker replaces its own files now. Opened too early, it stops with an error and stays so."""
    return any(name.startswith(INSTALLER) for name in _names())


class DockerHost:
    def __init__(self, project: Path, desktop: Path = DESKTOP) -> None:
        self._project = project  # where docker-compose.yml is
        self._desktop = desktop
        self._lock = threading.Lock()  # the app may close while Docker is starting
        self._closing = threading.Event()
        self._started_docker = False
        self._started_database = False

    def ensure(self, say: Say, *, database: bool = True) -> None:
        """Returns when Docker and the database run. Raises DockerProblem if that is impossible."""
        with self._lock:
            if self._closing.is_set():
                return
            if not self._engine_answers():
                self._start_engine(say)
            if database and not self._closing.is_set():
                self._start_database(say)

    def stop(self) -> None:
        """Stop what was started here. The database first, so that it can save its files."""
        self._closing.set()
        with self._lock:
            if self._started_database:
                run(["docker", "stop", "--time", "30", CONTAINER], STOP_TAKES)
                log.info("database stopped")
            if not self._started_docker:
                return
            code, others = run(["docker", "ps", "--quiet"], 15)
            if code == 0 and others:
                return  # something else uses Docker now
            run(["docker", "desktop", "stop"], STOP_TAKES)
            log.info("Docker stopped")

    @staticmethod
    def _engine_answers() -> bool:
        return run(["docker", "version", "--format", "{{.Server.Version}}"], 10)[0] == 0

    def _start_engine(self, say: Say) -> None:
        if not self._desktop.is_file():
            raise DockerProblem(
                "Docker Desktop is not installed. See the README for how to add it."
            )
        say("Starting Docker. This takes about half a minute.")
        started = began = time.monotonic()
        opened = None
        while not self._closing.is_set():
            now = time.monotonic()
            if now - began < UPDATE_TAKES and is_updating():
                say("Docker is updating itself. This can take a few minutes.")
                started = opened = now  # its installer opens it again
                self._closing.wait(1)
                continue
            if now - started > ENGINE_TAKES:
                raise DockerProblem("Docker does not start. Open Docker Desktop to see why.")
            # It may be closing at this moment, so it can also be necessary later.
            if not processes_exist() and (opened is None or now - opened > OPEN_AGAIN):
                self._open(again=opened is not None)
                opened = now
            if self._engine_answers():
                log.info("Docker is ready after %.0f seconds", now - started)
                return
            self._closing.wait(1)

    def _open(self, *, again: bool) -> None:
        log.info("starting Docker Desktop")
        self._started_docker = True
        # The command does not show Docker's window. It is not always right about what is running.
        if again or run(["docker", "desktop", "start", "--detach"], 30)[0] != 0:
            os.startfile(self._desktop)  # noqa: S606

    def _start_database(self, say: Say) -> None:
        code, state = run(["docker", "inspect", "-f", "{{.State.Status}}", CONTAINER], 15)
        if code == 0 and state == "running":
            return
        say(
            "Starting the database."
            if code == 0
            else "Preparing the database. The first time this takes several minutes."
        )
        # It also creates the container if it is gone. The data is in a volume and is never touched.
        code, output = run(
            ["docker", "compose", "--project-directory", str(self._project), "up", "--detach"],
            FIRST_DOWNLOAD,
        )
        if code != 0:
            log.error("docker compose failed: %s", output[-500:])
            if "port is already allocated" in output or "ports are not available" in output:
                raise DockerProblem("Another program uses the port of the database.")
            raise DockerProblem("Docker could not start the database. It is tried again.")
        self._started_database = True
        log.info("database started")
