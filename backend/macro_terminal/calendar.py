"""Our own copy of MetaTrader 5's economic calendar.

Python cannot read that calendar, so a small service inside MetaTrader writes it into text files
(mql5/MacroTerminalCalendar.mq5). This module looks at the files and keeps them in the database.

MetaTrader shifts the times of all years by the clock difference its server has today, not by the
one at the time of the event. Checked on 25 December 2026: with a fixed difference all 238 US
inflation figures since 2007 come out at 08:30 in New York, in summer and winter. Whole days are
shifted too, so that they start at midnight UTC.
"""

import asyncio
import csv
import logging
import os
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple

import asyncpg

from .candles import ICMARKETS_CLOCK, ServerClock, utc_to_server
from .database import Database
from .far import HelperMissing
from .jobs import DATABASE_ERRORS

log = logging.getLogger(__name__)

LOOK_EVERY = 2.0  # seconds. The service writes within a second of a change
SILENT = timedelta(minutes=2)  # it says every 10 seconds that it is there
JUST_NOW = timedelta(hours=1)  # a release this fresh was seen as it came out

COLUMNS = (
    "id event_id event_time period revision actual forecast previous revised_previous impact"
).split()


class Value(NamedTuple):
    id: int
    event_id: int
    event_time: datetime
    period: date | None
    revision: int
    actual: float | None
    forecast: float | None
    previous: float | None
    revised_previous: float | None
    impact: str


class Status(NamedTuple):
    at: datetime
    ahead: timedelta  # of the server's clock before UTC


def folder_of(terminal: Path) -> Path | None:
    """Where the MetaTrader at this path lets its programs write files."""
    data = Path(os.environ["APPDATA"]) / "MetaQuotes" / "Terminal"
    for origin in data.glob("*/origin.txt"):
        try:
            path = origin.read_text(encoding="utf-16").strip()
        except OSError, UnicodeError:
            continue
        if Path(path) == terminal.parent:
            return origin.parent / "MQL5" / "Files" / "MacroTerminal"
    return None


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-16", newline="") as file:
        return list(csv.DictReader(file, delimiter="\t", quoting=csv.QUOTE_NONE))


def written_at(folder: Path) -> dict[str, datetime]:
    return {
        path.name: datetime.fromtimestamp(path.stat().st_mtime, UTC)
        for path in folder.glob("*.tsv")
        if path.name != "status.tsv"
    }


def read_status(path: Path) -> Status:
    row = read_rows(path)[0]
    utc, server = int(row["utc"]), int(row["server"])
    ahead = timedelta(minutes=30) * round((server - utc) / 1800)
    return Status(datetime.fromtimestamp(utc, UTC), ahead)


def clock_ahead(written_at: datetime, clock: ServerClock) -> timedelta:
    """What the server's clock was ahead of UTC when a file was written."""
    whole = written_at.replace(microsecond=0)
    return timedelta(seconds=utc_to_server(whole, clock) - whole.timestamp())


def _word(name: str) -> str:
    """CALENDAR_IMPORTANCE_HIGH -> high"""
    return name.split("_", 2)[2].lower()


def to_event(row: dict[str, str]) -> tuple[Any, ...]:
    return (
        int(row["id"]),
        row["country"],
        row["currency"],
        row["name"],
        row["code"],
        *(_word(row[c]) for c in ("type", "sector", "frequency", "time_mode")),
        _word(row["unit"]),
        _word(row["multiplier"]),
        int(row["digits"]),
        _word(row["importance"]),
        row["source_url"],
    )


def to_value(row: dict[str, str], ahead: timedelta) -> Value:
    def number(text: str) -> float | None:
        return int(text) / 1_000_000 if text else None

    period = int(row["period"])
    return Value(
        int(row["id"]),
        int(row["event_id"]),
        datetime.fromtimestamp(int(row["time"]), UTC) - ahead,
        datetime.fromtimestamp(period, UTC).date() if period else None,
        int(row["revision"]),
        number(row["actual"]),
        number(row["forecast"]),
        number(row["previous"]),
        number(row["revised_previous"]),
        _word(row["impact"]),
    )


class Calendar:
    def __init__(
        self,
        database: Database,
        folder: Path | None,
        clock: ServerClock = ICMARKETS_CLOCK,
        bring: Callable[[], Path | None] | None = None,
    ) -> None:
        self._bring = bring  # in Docker: copies the files from Windows, and says where they are
        self._database = database
        self._folder = folder
        self._clock = clock
        self._loaded: dict[str, datetime] | None = None
        self._known: set[int] = set()  # kinds of event
        self.problem = ""  # written for the user
        self.version = 0  # goes up when there is something new to show

    async def run(self) -> None:
        """Run until cancelled."""
        while True:
            try:
                problem = await self.look()
            except PermissionError, FileNotFoundError:  # it is being replaced at this moment
                problem = self.problem
            except HelperMissing as exc:
                problem = str(exc)
            except DATABASE_ERRORS:
                # At the start it is only not there yet.
                waiting = self._database.status.state == "connecting"
                problem = self.problem if waiting else "The database was not there."
            except Exception as exc:
                log.exception("the calendar could not be loaded")
                problem = f"The calendar could not be loaded ({type(exc).__name__})."
            if problem != self.problem:
                log.log(logging.WARNING if problem else logging.INFO, "%s", problem or "it is back")
                self.problem = problem
            await asyncio.sleep(LOOK_EVERY)

    async def look(self) -> str:
        """Load what is new. Returns what is wrong, or nothing."""
        folder = await asyncio.to_thread(self._bring) if self._bring else self._folder
        if folder is None or not (folder / "status.tsv").exists():
            return "The calendar service is not in MetaTrader 5 yet."
        status = await asyncio.to_thread(read_status, folder / "status.tsv")
        if clock_ahead(status.at, self._clock) != status.ahead:
            return "The clock of the laptop or of the broker is wrong, so event times would be too."
        if self._loaded is None:
            rows = await self._database.pool.fetch("SELECT name, written_at FROM calendar_files")
            self._loaded = {r["name"]: r["written_at"] for r in rows}
            await self._remember_kinds()
        await self._load_new(folder, self._loaded)
        if datetime.now(UTC) - status.at > SILENT:
            return "The calendar service in MetaTrader 5 does not answer."
        return ""

    async def _load_new(self, folder: Path, loaded: dict[str, datetime]) -> None:
        written = await asyncio.to_thread(written_at, folder)
        new = {n: at for n, at in written.items() if loaded.get(n) != at}
        # The kinds come first, then the oldest file: a newer one knows better.
        for name in sorted(new, key=lambda n: (n != "events.tsv", new[n], n)):
            rows = await asyncio.to_thread(read_rows, folder / name)
            if name == "events.tsv":
                changed = await self._save_kinds(rows)
            else:
                changed = await self._save_values(name, rows, new[name])
            await self._database.pool.execute(
                "INSERT INTO calendar_files VALUES ($1, $2)"
                " ON CONFLICT (name) DO UPDATE SET written_at = $2",
                name,
                new[name],
            )
            loaded[name] = new[name]
            if changed:
                self.version += 1
                log.info("%s: %d new or changed", name, changed)

    async def _remember_kinds(self) -> None:
        rows = await self._database.pool.fetch("SELECT id FROM calendar_events")
        self._known = {r["id"] for r in rows}

    async def _save_kinds(self, rows: list[dict[str, str]]) -> int:
        columns = (
            "country currency name code type sector frequency time_mode unit multiplier digits"
            " importance source_url"
        ).split()
        async with self._database.pool.acquire() as conn, conn.transaction():
            await conn.execute(
                "CREATE TEMP TABLE kinds (LIKE calendar_events) ON COMMIT DROP",
            )
            await conn.copy_records_to_table(
                "kinds", records=[to_event(r) for r in rows], columns=["id", *columns]
            )
            done = await conn.execute(
                f"INSERT INTO calendar_events AS e (id, {', '.join(columns)})"  # noqa: S608
                f" SELECT id, {', '.join(columns)} FROM kinds"
                " ON CONFLICT (id) DO UPDATE SET"
                f" {', '.join(f'{c} = EXCLUDED.{c}' for c in columns)}"
                f" WHERE ({', '.join(f'e.{c}' for c in columns)})"
                f" IS DISTINCT FROM ({', '.join(f'EXCLUDED.{c}' for c in columns)})"
            )
        await self._remember_kinds()
        return int(done.split()[-1])

    async def _save_values(self, name: str, rows: list[dict[str, str]], seen: datetime) -> int:
        ahead = clock_ahead(seen, self._clock)
        values = [to_value(r, ahead) for r in rows if int(r["event_id"]) in self._known]
        if not values:
            return 0
        async with self._database.pool.acquire() as conn, conn.transaction():
            await conn.execute(
                "CREATE TEMP TABLE read (id bigint, event_id bigint, event_time timestamptz,"
                " period date, revision smallint, actual float8, forecast float8, previous float8,"
                " revised_previous float8, impact text) ON COMMIT DROP"
            )
            await conn.copy_records_to_table("read", records=values, columns=COLUMNS)
            changed = await self._merge(conn, seen)
            if name == "recent.tsv":
                changed += await self._mark_gone(conn, seen)
        return changed

    @staticmethod
    async def _merge(conn: asyncpg.Connection, seen: datetime) -> int:
        compared = COLUMNS[1:]
        return await conn.fetchval(
            "WITH changed AS ("  # noqa: S608 (only our own column names)
            f" INSERT INTO calendar_values AS v ({', '.join(COLUMNS)}, first_seen_at, updated_at)"
            f" SELECT {', '.join(COLUMNS)}, $1, $1 FROM read"
            " ON CONFLICT (id) DO UPDATE SET"
            f" {', '.join(f'{c} = EXCLUDED.{c}' for c in compared)},"
            " updated_at = $1, gone_at = NULL"
            " WHERE v.updated_at < $1"
            f" AND ({', '.join(f'v.{c}' for c in compared)}, v.gone_at)"
            f" IS DISTINCT FROM ({', '.join(f'EXCLUDED.{c}' for c in compared)}, NULL)"
            " RETURNING v.*),"
            " noted AS (INSERT INTO calendar_changes"
            " SELECT id, $1, event_time, actual, forecast, previous, revised_previous, false"
            " FROM changed WHERE first_seen_at < $1 OR event_time > $1 - $2::interval)"
            " SELECT count(*) FROM changed",
            seen,
            JUST_NOW,
        )

    @staticmethod
    async def _mark_gone(conn: asyncpg.Connection, seen: datetime) -> int:
        """Coming events that are not in the newest file any more."""
        return await conn.fetchval(
            "WITH gone AS (UPDATE calendar_values v SET gone_at = $1, updated_at = $1"
            " WHERE event_time > $1 AND event_time <= (SELECT max(event_time) FROM read)"
            " AND gone_at IS NULL AND updated_at < $1"
            " AND NOT EXISTS (SELECT FROM read r WHERE r.id = v.id) RETURNING v.*),"
            " noted AS (INSERT INTO calendar_changes"
            " SELECT id, $1, event_time, actual, forecast, previous, revised_previous, true"
            " FROM gone)"
            " SELECT count(*) FROM gone",
            seen,
        )
