"""One backup is one zip file: the whole database, what is in it, and how to bring it back.

The rows are counted in the same moment of the database that is saved. Whoever brings the file back
counts again, so a file that lost something is noticed.
"""

import asyncio
import contextlib
import json
import logging
import shutil
import subprocess
import tempfile
import zipfile
from collections.abc import Iterator
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import IO

import asyncpg
from pydantic import BaseModel, ValidationError

from .config import Config, app_version
from .credentials import PROVIDERS
from .docker_host import NO_WINDOW, database_tool
from .jobs import JobFailed
from .logbook import code_version
from .updates import GITHUB

log = logging.getLogger(__name__)

DATA, CONTENTS, GUIDE = "database.dump", "contents.json", "HOW TO RESTORE.txt"
OLD_FILE = b"PGDMP"  # how the files start that were made before there was a zip
PIECE = 2**20


class Contents(BaseModel):
    version: str
    code: str
    made_at: datetime
    newest_price: datetime | None
    newest_news: datetime | None
    rows: dict[str, int]  # of every table


def guide() -> str:
    """For somebody who has only this file."""
    keys = "\n".join(f"   - {p.name}: {p.signup_url}" for p in PROVIDERS.values() if p.enabled)
    return f"""Macro Terminal {app_version()}, code version {code_version()}

This file holds everything of the app: prices, news, ratings, comments, drawings, chart layouts,
settings and the log. To get it back on a new computer:

1. Set the app up as the README says, step by step: {GITHUB}
2. Open Settings, "System and backup", and press "Bring back a backup". Choose this file.
   It does not have to be unpacked.
3. Enter your keys in Settings, "Connections and keys". They are never in a backup:
{keys}
"""


def connect_to(config: Config, database: str | None = None):
    return asyncpg.connect(
        host=config.db_host,
        port=config.db_port,
        database=database or config.db_name,
        user=config.db_user,
        password=config.db_password.get_secret_value(),
        timeout=30,
    )


async def count_rows(conn: asyncpg.Connection) -> dict[str, int]:
    tables = await conn.fetch(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"
    )
    return {
        t["tablename"]: await conn.fetchval(f'SELECT count(*) FROM "{t["tablename"]}"')  # noqa: S608
        for t in tables
    }


async def save(config: Config, target: Path) -> Contents:
    """The database as it is now. What is written meanwhile comes into the next backup."""
    conn = await connect_to(config)
    try:
        async with conn.transaction(isolation="repeatable_read", readonly=True):
            moment = await conn.fetchval("SELECT pg_export_snapshot()")
            contents = Contents(
                version=app_version(),
                code=code_version(),
                made_at=datetime.now(UTC),
                newest_price=await conn.fetchval("SELECT max(ts) FROM candles"),
                newest_news=await conn.fetchval("SELECT max(published_at) FROM news"),
                rows=await count_rows(conn),
            )
            await asyncio.to_thread(_pack, config, moment, contents, target)
    finally:
        await conn.close()
    await asyncio.to_thread(check, config, target)
    return contents


def _pack(config: Config, moment: str, contents: Contents, target: Path) -> None:
    arguments = ["-U", config.db_user, "-d", config.db_name, "-Fc", "--compress=zstd:1"]
    with zipfile.ZipFile(target, "w") as file:  # pg_dump has made it small already
        file.writestr(CONTENTS, contents.model_dump_json(indent=1))
        file.writestr(GUIDE, guide())
        with file.open(DATA, "w", force_zip64=True) as data:
            _run(config, ["pg_dump", *arguments, f"--snapshot={moment}"], output=data)


def check(config: Config, file: Path) -> None:
    """Reads it from the first to the last byte, as bringing it back does."""
    with opened(file) as data:
        _run(config, ["pg_restore", "--file=/dev/null"], given=data)


def _run(
    config: Config, arguments: list[str], *, given: IO[bytes] | None = None, output=None
) -> None:
    command, environment = database_tool(config, arguments, stdin=given is not None)
    with tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(  # noqa: S603
            command,
            env=environment,
            stdin=subprocess.PIPE if given else subprocess.DEVNULL,
            stdout=subprocess.PIPE if output else subprocess.DEVNULL,
            stderr=errors,
            creationflags=NO_WINDOW,
        )
        try:
            if output:
                shutil.copyfileobj(process.stdout, output, PIECE)
            if given:
                feed(process, given)
            code = process.wait()
        finally:
            process.kill()  # nothing when it has ended
        errors.seek(0)
        text = errors.read().decode(errors="replace")
    if code != 0:
        log.error("%s: %s", arguments[0], text[-500:])
        raise JobFailed(
            "The backup could not be read again, so it was not kept."
            if given
            else "The database could not be saved. It is tried again."
        )


def feed(process: subprocess.Popen, data: IO[bytes]) -> None:
    """Gives a program all of the data. It says itself what was wrong when it stops too early."""
    with contextlib.suppress(BrokenPipeError, OSError), process.stdin as pipe:
        while piece := data.read(PIECE):
            pipe.write(piece)
    while data.read(PIECE):  # the zip file finds out at its end whether it is damaged
        pass


@contextlib.contextmanager
def opened(file: Path) -> Iterator[IO[bytes]]:
    """The saved database in a backup of any age."""
    with file.open("rb") as start:
        old = start.read(len(OLD_FILE)) == OLD_FILE
    try:
        if old:
            with file.open("rb") as data:
                yield data
        else:
            with zipfile.ZipFile(file) as zipped, zipped.open(DATA) as data:
                yield data
    except (zipfile.BadZipFile, KeyError) as exc:
        raise JobFailed("This file is damaged, or it is no backup of Macro Terminal.") from exc


def contents_of(file: Path) -> Contents | None:
    """None for the files of before, which do not say it."""
    return _contents(file, file.stat().st_mtime_ns)


@lru_cache(maxsize=20)
def _contents(file: Path, _changed: int) -> Contents | None:
    try:
        with zipfile.ZipFile(file) as zipped:
            return Contents(**json.loads(zipped.read(CONTENTS)))
    except zipfile.BadZipFile, KeyError, ValueError, ValidationError:
        return None
