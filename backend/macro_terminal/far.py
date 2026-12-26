"""How the app in Docker asks the helper on Windows (helper.py) for what only Windows can do.

One connection for each question: a line of JSON with the token, the name and the arguments, and a
line with the answer. A connection to MetaTrader 5 stays open and carries its lines on.
"""

import asyncio
import json
import logging
import os
import shutil
import socket
import time
from pathlib import Path
from typing import Any

from keyring.backend import KeyringBackend
from keyring.errors import PasswordDeleteError

from .clouds import HOME as BACKUPS
from .clouds import Cloud
from .github import UpdateStatus
from .jobs import JobFailed
from .laptop import Laptop
from .mt5 import Mt5Link, Mt5Program, Mt5Status, Mt5Unavailable
from .updates import Update

log = logging.getLogger(__name__)

LONGEST_LINE = 2**24
CLOCKS_APART = 2.0  # seconds. Docker's clock can stay behind after the laptop slept
CONNECT_SECONDS = 15.0  # when nothing listens, it is refused at once
KEY_SECONDS = 60.0
NOT_THERE = (
    "The small window of Macro Terminal is not open on Windows."
    ' Double-click "Start Macro Terminal" in the folder of the app.'
)


class HelperMissing(OSError):
    """The message is written for the user."""

    def __init__(self) -> None:
        super().__init__(NOT_THERE)


class HelperFailed(Exception):
    """The helper answered that it could not do it. The message is written for the user."""


class Far:
    def __init__(self, address: str, token: str) -> None:
        host, _, port = address.rpartition(":")
        self._address = host, int(port)
        self._token = token

    def _question(self, name: str, arguments: tuple[Any, ...]) -> bytes:
        return json.dumps([self._token, name, *arguments]).encode() + b"\n"

    def ask(self, name: str, *arguments: Any, seconds: float = 10) -> Any:
        """Blocks until the answer is there."""
        try:
            with socket.create_connection(self._address, CONNECT_SECONDS) as connection:
                connection.settimeout(seconds)
                connection.sendall(self._question(name, arguments))
                with connection.makefile("rb") as answers:
                    line = answers.readline()
        except OSError:
            raise HelperMissing from None
        return _answer(line)

    async def connect(
        self, name: str, *arguments: Any
    ) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        try:
            async with asyncio.timeout(CONNECT_SECONDS):
                reader, writer = await asyncio.open_connection(*self._address, limit=LONGEST_LINE)
        except OSError:
            raise HelperMissing from None
        writer.write(self._question(name, arguments))
        return reader, writer


def _answer(line: bytes) -> Any:
    if not line:  # it closes the connection when the token is wrong
        raise HelperMissing
    answer = json.loads(line)
    if "error" in answer:
        raise HelperFailed(answer["error"])
    return answer["result"]


class _Child:
    """Looks to Mt5Link like the worker that it starts itself on Windows."""

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.stdout, self.stdin = reader, writer

    def kill(self) -> None:
        self.stdin.close()  # the helper then stops the worker

    async def wait(self) -> None:
        return


class FarLink(Mt5Link):
    def __init__(self, far: Far, provider: str) -> None:
        super().__init__(Path(), provider=provider)  # the helper knows which MetaTrader it is
        self._far = far

    def another(self) -> FarLink:
        return FarLink(self._far, self._provider)

    async def _is_running(self) -> bool:
        try:
            state = await asyncio.to_thread(self._far.ask, "mt5_state")
        except HelperMissing as exc:
            raise Mt5Unavailable("error", str(exc)) from None
        if state == "missing":
            raise Mt5Unavailable("error", "MetaTrader 5 of IC Markets is not installed.")
        return state == "open"

    async def _start(self) -> _Child:
        try:
            return _Child(*await self._far.connect("mt5"))
        except HelperMissing as exc:
            raise Mt5Unavailable("error", str(exc)) from None


class FarProgram(Mt5Program):
    def __init__(self, far: Far) -> None:
        super().__init__(Path())
        self._far = far

    def open(self) -> None:
        try:
            self.opened = self._far.ask("mt5_open") or self.opened
        except HelperMissing:
            pass  # the connection, which is tried next, says so

    def close(self) -> None:
        self._far.ask("mt5_close", seconds=30)
        self.opened = False

    def check(self, provider: str, *, log_in: bool) -> Mt5Status:
        try:
            return Mt5Status(**self._far.ask("mt5_check", provider, log_in, seconds=60))
        except HelperMissing as exc:
            return Mt5Status(ok=False, message=str(exc))


class FarKeyring(KeyringBackend):
    """The Windows Credential Manager. The login of the broker can be saved, but never read."""

    priority = 1

    def __init__(self, far: Far) -> None:
        super().__init__()
        self._far = far
        self._known: dict[tuple[str, str], tuple[float, str | None]] = {}

    def get_password(self, service: str, username: str) -> str | None:
        """Remembered for a minute, and for longer while the helper does not answer."""
        key, now = (service, username), time.monotonic()
        read_at, value = self._known.get(key, (None, None))
        if read_at is not None and now - read_at < KEY_SECONDS:
            return value
        try:
            value = self._far.ask("key_get", service, username)
        except HelperMissing:
            if read_at is None:
                raise
        self._known[key] = now, value
        return value

    def set_password(self, service: str, username: str, password: str) -> None:
        self._known.pop((service, username), None)
        self._far.ask("key_set", service, username, password)

    def delete_password(self, service: str, username: str) -> None:
        self._known.pop((service, username), None)
        if not self._far.ask("key_delete", service, username):
            raise PasswordDeleteError(username)


class CalendarFiles:
    """A copy of the files that the calendar service writes in MetaTrader 5."""

    def __init__(self, far: Far, folder: Path) -> None:
        self._far, self._folder = far, folder

    def bring(self) -> Path | None:
        """Blocks. Fetches what is new, and returns the folder, or None without the service."""
        written = self._far.ask("calendar_files")
        if written is None:
            return None
        self._folder.mkdir(parents=True, exist_ok=True)
        for name, at in written.items():
            target = self._folder / Path(name).name
            if target.exists() and target.stat().st_mtime_ns == at:
                continue
            part = target.with_suffix(".part")
            part.write_bytes(self._far.ask("calendar_file", name, seconds=30).encode("utf-16"))
            os.utime(part, ns=(at, at))
            part.replace(target)
        return self._folder


class FarLaptop(Laptop):
    """Windows itself. `usage` counts this program as well, which runs in the memory of Docker."""

    def __init__(self, far: Far, backups: Path = Path("/")) -> None:
        super().__init__()
        self._far, self._backups = far, backups

    def usage(self) -> dict[str, Any]:
        started = time.time()
        values, own = self._far.ask("usage"), self._usage.now()
        for kind in ("processor", "memory_mb"):
            values[kind]["backend_and_window"] += own[kind]["backend_and_window"]
        behind = values.pop("time") - (started + time.time()) / 2
        if abs(behind) > CLOCKS_APART:
            log.warning("the clock of Docker is %.1f seconds away from that of Windows", behind)
        return values

    def disk_free(self) -> int:
        try:
            return self._far.ask("disk_free")
        except HelperMissing:  # the folder of the backups is on the disk of Windows as well
            return shutil.disk_usage(self._backups).free

    def clouds(self) -> list[Cloud]:
        return [Cloud(**c) for c in self._far.ask("clouds", seconds=20)]

    def put_in_cloud(self, name: str, home: Path, copy: str) -> str:
        try:
            return self._far.ask("put_in_cloud", name, copy, seconds=600)
        except (HelperFailed, HelperMissing) as exc:
            raise JobFailed(str(exc)) from None

    def name_of(self, folder: Path) -> str:
        try:
            return self._far.ask("backup_folder")
        except HelperMissing:
            return BACKUPS.name

    def open_folder(self, folder: Path) -> None:
        self._far.ask("open_backups")

    def open_google(self) -> bool:
        return self._far.ask("open_google")

    def newer_programs(self) -> list[Update]:
        return [Update(**u) for u in self._far.ask("newer_programs", seconds=90)]


class FarGitHub:
    """github.GitHub, which needs Git and the folder of the project."""

    def __init__(self, far: Far) -> None:
        self._far = far

    @property
    def status(self) -> UpdateStatus:
        return UpdateStatus(**self._far.ask("update_status"))

    def newest(self) -> str | None:
        return self._far.ask("newest", seconds=90)

    def update(self) -> None:
        self._far.ask("update")
