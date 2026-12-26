"""The log of the app in the database, for finding out later why something went wrong.

It takes everything that the modules log, what the user does (the kind of request, never what was
typed), errors of the pages, and once a minute how much of the laptop the app uses. While the
database cannot be reached, it waits in a file, which is read in afterwards.
"""

import asyncio
import contextlib
import json
import logging
import os
import re
import shutil
import time
import traceback
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

import asyncpg
import psutil
from pydantic import BaseModel

from . import credentials
from .config import PROJECT_ROOT
from .database import Database, DatabaseUnavailable
from .docker_host import run

log = logging.getLogger(__name__)

WRITE_SECONDS = 2.0
USAGE_SECONDS = 60.0
TIDY_SECONDS = 3600.0
KEEP, KEEP_PROBLEMS = timedelta(days=30), timedelta(days=90)
MOST_WAITING = 5000  # lines in memory
LONGEST = 4000  # characters of one text
SLOW = 2.0  # seconds: a request that takes longer is noted
BLOCKED = 1.0  # and so is a moment in which nothing else could run
ASLEEP = 90.0
DATABASE_ERRORS = (DatabaseUnavailable, asyncpg.PostgresError, asyncpg.InterfaceError, OSError)

Level = Literal["info", "warning", "error"]

URL = re.compile(r"(\w+://[^\s?\"'<>]+)\?[^\s\"'<>]*")
NUMBER = re.compile(r"(?<![\d.])\d{6,}(?![\d.]*\d)")  # an account number has six digits or more
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
USER = Path.home().name
HOME = re.compile(re.escape(str(Path.home())).replace(r"\\", r"[\\/]+"), re.IGNORECASE)


class Entry(BaseModel):
    id: int
    at: datetime
    run: str
    level: Level
    area: str
    message: str
    details: dict[str, Any] | None


class Cleaner:
    """Takes out what nobody else may read."""

    def __init__(self) -> None:
        self._secrets: list[str] = []

    def learn(self) -> None:
        """The saved keys and logins, so that they are found in any text."""
        found = set()
        for provider in credentials.PROVIDERS.values():
            with contextlib.suppress(Exception):  # Credential Manager can be locked
                values = credentials.read(provider) or {}
                found |= {v for v in values.values() if len(v) >= 5}
        self._secrets = sorted(found, key=len, reverse=True)

    def text(self, text: str) -> str:
        for secret in self._secrets:
            text = text.replace(secret, "[secret]")
        text = URL.sub(r"\1?[…]", text)
        text = text.encode("utf-8", "replace").decode()
        text = HOME.sub("~", text.replace("\0", ""))  # which the database does not take
        if len(USER) >= 4:
            text = text.replace(USER, "[user]")
        text = EMAIL.sub("[email]", text)
        return NUMBER.sub("[number]", text)[:LONGEST]

    def value(self, value: Any) -> Any:
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, dict):
            return {self.text(str(k)): self.value(v) for k, v in value.items()}
        if isinstance(value, list | tuple):
            return [self.value(v) for v in value]
        return value if isinstance(value, int | float | bool | None) else self.text(str(value))


class Logbook(logging.Handler):
    def __init__(self, folder: Path | None = None) -> None:
        super().__init__(logging.INFO)
        self.run_id = f"{datetime.now(UTC):%Y%m%d-%H%M%S}"
        self.cleaner = Cleaner()
        self._folder = folder  # for what waits, and for what the desktop shell writes
        self._waiting: deque[dict[str, Any]] = deque(maxlen=MOST_WAITING)
        self._started = time.monotonic()

    # ------------------------------------------------------------- taking notes
    def note(
        self, level: Level, area: str, message: str, details: dict[str, Any] | None = None
    ) -> None:
        self._waiting.append(
            {
                "at": datetime.now(UTC).isoformat(),
                "run": self.run_id,
                "level": level,
                "area": area,
                "message": self.cleaner.text(message),
                "details": self.cleaner.value(details) if details else None,
            }
        )

    def emit(self, record: logging.LogRecord) -> None:
        try:
            level: Level = "info"
            if record.levelno >= logging.WARNING:
                level = "error" if record.levelno >= logging.ERROR else "warning"
            details = None
            if record.exc_info and record.exc_info[0]:
                details = {"traceback": "".join(traceback.format_exception(*record.exc_info))}
            self.note(level, record.name.rpartition(".")[2], record.getMessage(), details)
        except Exception:
            self.handleError(record)

    # ----------------------------------------------------- writing to the database
    async def write(self, db: asyncpg.Pool) -> None:
        lines = [*self._read_files(), *self._waiting]
        taken = len(self._waiting)
        if lines:
            await db.executemany(
                "INSERT INTO app_log (at, run, level, area, message, details)"
                " VALUES ($1, $2, $3, $4, $5, $6)",
                [
                    (
                        datetime.fromisoformat(x["at"]),
                        x["run"],
                        x["level"],
                        x["area"],
                        x["message"],
                        x["details"],
                    )
                    for x in lines
                ],
            )
        for _ in range(min(taken, len(self._waiting))):
            self._waiting.popleft()
        self._remove_files()

    def _files(self, taken: bool) -> list[Path]:
        if self._folder is None or not self._folder.is_dir():
            return []
        return sorted(self._folder.glob("waiting-*.reading" if taken else "waiting-*.jsonl"))

    def _read_files(self) -> list[dict[str, Any]]:
        """Lines from before the database was there, also those of the desktop shell."""
        for file in self._files(taken=False):
            with contextlib.suppress(OSError):  # it is being written, so it is read next time
                file.rename(file.with_name(f"{file.stem}-{time.time_ns()}.reading"))
        lines = []
        for file in self._files(taken=True):
            for line in file.read_text(encoding="utf-8", errors="replace").splitlines():
                with contextlib.suppress(ValueError, KeyError, TypeError):
                    x = json.loads(line)
                    # The desktop shell writes the seconds since 1970.
                    if isinstance(x["at"], int | float):
                        x["at"] = datetime.fromtimestamp(x["at"], UTC).isoformat()
                    datetime.fromisoformat(x["at"])
                    lines.append(
                        {
                            "at": x["at"],
                            "run": x.get("run") or self.run_id,
                            "level": x["level"],
                            "area": x["area"],
                            "message": self.cleaner.text(x["message"]),
                            "details": self.cleaner.value(x.get("details")),
                        }
                    )
        return lines

    def _remove_files(self) -> None:
        for file in self._files(taken=True):
            file.unlink(missing_ok=True)

    def keep_for_later(self) -> None:
        """Into a file, when the database is not there or the app ends."""
        if self._folder is None or not self._waiting:
            return
        with contextlib.suppress(OSError):
            with (self._folder / "waiting-backend.jsonl").open("a", encoding="utf-8") as file:
                while self._waiting:
                    file.write(json.dumps(self._waiting[0], ensure_ascii=False) + "\n")
                    self._waiting.popleft()

    # ---------------------------------------------------------------- the loops
    async def run(self, database: Database, usage: Callable[[], dict[str, Any]]) -> None:
        """Run until cancelled."""
        await asyncio.to_thread(self.cleaner.learn)
        measure = Usage()
        tidy_at = 0.0
        usage_at = time.monotonic() + USAGE_SECONDS
        while True:
            before, clock = time.monotonic(), time.time()
            await asyncio.sleep(WRITE_SECONDS)
            late = time.monotonic() - before - WRITE_SECONDS
            if time.time() - clock > ASLEEP:
                minutes = (time.time() - clock) / 60
                self.note("info", "app", f"The laptop slept for {minutes:.0f} minutes")
            elif late > BLOCKED:
                self.note("warning", "app", f"Nothing could run for {late:.1f} seconds")
            if time.monotonic() >= usage_at:
                usage_at = time.monotonic() + USAGE_SECONDS
                with contextlib.suppress(psutil.Error, OSError):
                    values = await asyncio.to_thread(measure.now) | usage()
                    self.note("info", "usage", _in_words(values), values)
            try:
                await self.write(database.pool)
                if time.monotonic() >= tidy_at:
                    tidy_at = time.monotonic() + TIDY_SECONDS
                    await tidy(database.pool)
            except asyncpg.DataError, ValueError:  # a line that can never be stored
                self._waiting.clear()
                self._remove_files()
                log.exception("lines of the log were lost")
            except DATABASE_ERRORS:
                self.keep_for_later()

    def started(self, version: str) -> None:
        self.note("info", "app", f"Started, version {version}", {"code": code_version()})

    def ended(self) -> None:
        hours = (time.monotonic() - self._started) / 3600
        self.note("info", "app", f"Closed after {hours:.1f} hours")
        self.keep_for_later()


async def tidy(db: asyncpg.Pool) -> None:
    now = datetime.now(UTC)
    await db.execute(
        "DELETE FROM app_log WHERE at < $1 AND (level = 'info' OR at < $2)",
        now - KEEP,
        now - KEEP_PROBLEMS,
    )


def code_version() -> str:
    """The commit that runs, and whether files were changed since."""

    code, commit = run(["git", "-C", str(PROJECT_ROOT), "rev-parse", "--short", "HEAD"], 10)
    if code != 0:
        return "unknown"
    code, changes = run(["git", "-C", str(PROJECT_ROOT), "status", "--porcelain"], 10)
    return f"{commit} with changes" if code == 0 and changes else commit


OWN_PROGRAMS = ("macro-terminal", "python", "msedgewebview2")


class Usage:
    """How much of the laptop the app uses."""

    GROUPS = {
        "backend_and_window": ("macro-terminal.exe",),
        "metatrader": ("terminal64.exe",),
        "docker": ("vmmem", "vmmemwsl", "com.docker.backend.exe", "docker desktop.exe"),
    }

    def __init__(self) -> None:
        self._before: dict[int, tuple[float, float]] = {}  # process: created, processor seconds
        self._at = time.monotonic()

    def now(self) -> dict[str, Any]:
        root = self._root()
        ours = {root.pid, *(p.pid for p in root.children(recursive=True))}
        names = {n: group for group, listed in self.GROUPS.items() for n in listed}
        seconds, memory = dict.fromkeys(self.GROUPS, 0.0), dict.fromkeys(self.GROUPS, 0)
        after = {}
        for p in psutil.process_iter(["pid", "name", "cpu_times", "memory_info", "create_time"]):
            info = p.info
            name = (info["name"] or "").lower()
            group = names.get(name)
            # A website that was opened is a child too, in the user's own browser.
            if info["pid"] in ours and name.startswith(OWN_PROGRAMS):
                group = "backend_and_window"
            if group is None or info["cpu_times"] is None or info["memory_info"] is None:
                continue
            used = info["cpu_times"].user + info["cpu_times"].system
            after[info["pid"]] = info["create_time"], used
            created, earlier = self._before.get(info["pid"], (None, used))
            if created == info["create_time"]:
                seconds[group] += used - earlier
            memory[group] += info["memory_info"].rss
        passed = max(0.1, time.monotonic() - self._at)
        self._before, self._at = after, time.monotonic()
        return {
            "processor": {g: round(s / passed * 100, 1) for g, s in seconds.items()},
            "memory_mb": {g: round(m / 2**20) for g, m in memory.items()},
            "memory_free_mb": round(psutil.virtual_memory().available / 2**20),
            "disk_free_gb": round(shutil.disk_usage(PROJECT_ROOT).free / 2**30, 1),
        }

    @staticmethod
    def _root() -> psutil.Process:
        """The desktop app if it started this backend."""
        me = psutil.Process(os.getpid())
        for parent in me.parents():
            if parent.name().lower() == "macro-terminal.exe":
                return parent
        return me


def _in_words(values: dict[str, Any]) -> str:
    app, memory = values["processor"]["backend_and_window"], values["memory_mb"]
    return (
        f"App {app:.0f}% of one core and {memory['backend_and_window']} MB,"
        f" {values['memory_free_mb'] / 1024:.1f} GB of memory"
        f" and {values['disk_free_gb']:.0f} GB on the disk are free"
    )


# ------------------------------------------------------------------ reading it
async def entries(
    db: asyncpg.Pool,
    *,
    problems: bool = False,
    area: str | None = None,
    search: str = "",
    before: int | None = None,
    after: datetime | None = None,
    limit: int = 200,
) -> list[Entry]:
    """The newest first. The usage of each minute only when it is asked for."""
    rows = await db.fetch(
        "SELECT id, at, run, level, area, message, details FROM app_log"
        " WHERE (NOT $1 OR level <> 'info')"
        " AND CASE WHEN $2::text IS NULL THEN area <> 'usage'"
        "  WHEN $2 = 'task' THEN area = ANY($7) ELSE area = $2 END"
        " AND ($3 = '' OR strpos(lower(message), lower($3)) > 0)"
        " AND ($4::bigint IS NULL OR (at, id) < (SELECT at, id FROM app_log WHERE id = $4))"
        " AND ($5::timestamptz IS NULL OR at >= $5)"
        " ORDER BY at DESC, id DESC LIMIT $6",
        problems,
        area,
        search,
        before,
        after,
        limit,
        TASKS,
    )
    return [Entry(**r) for r in rows]


TASKS = (
    "tasks news sentiment comments ai alerts jobs figures backup updates history yahoo github"
    " calendar"
).split()


async def report(db: asyncpg.Pool, state: dict[str, Any]) -> str:
    """Text to send with a question: what is wrong now, and what went wrong in the last days."""
    problems = await entries(db, problems=True, after=datetime.now(UTC) - timedelta(days=3))
    lately = await entries(db, limit=80)
    usage = await entries(db, area="usage", limit=5)
    parts = ["Macro Terminal report", json.dumps(state, indent=1, default=str)]
    for title, listed in (("PROBLEMS", problems), ("LATELY", lately), ("USAGE", usage)):
        parts.append(f"{title} (UTC, the newest first)")
        parts += [_line(e) for e in listed] or ["none"]
    return "\n".join(parts)


def _line(e: Entry) -> str:
    more = ""
    if e.details:
        text = e.details.get("traceback")
        more = "\n" + text.strip()[-1500:] if text else " " + json.dumps(e.details, default=str)
    return f"{e.at:%Y-%m-%d %H:%M:%S} {e.level} {e.area}: {e.message}{more}"
