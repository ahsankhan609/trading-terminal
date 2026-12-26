"""Brings a backup back. The page does it in Settings, step by step:

1. The file is loaded into a new database. The app goes on with the present one.
2. The rows are counted again. The user sees what is in it.
3. The user says yes: the two databases change their names, and the app starts again.

The data from before stays as a database of its own until the user deletes it, or goes back to it.
Without the page, `python -m macro_terminal.restore FILE` does the same.
"""

import argparse
import asyncio
import contextlib
import logging
import os
import re
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import asyncpg
from pydantic import BaseModel

from . import backup_file
from .backup_file import Contents, connect_to
from .clouds import files
from .config import Config
from .database import MIGRATIONS_DIR
from .docker_host import NO_WINDOW, database_tool
from .jobs import JobFailed

log = logging.getLogger(__name__)

EXPECTED = "already exists"  # the extension, which has to be there before the data
DATE = "%Y%m%d_%H%M%S_%f"
END_WAIT = 10.0  # for connections to a database that is renamed


class RestoreFailed(Exception):
    """The message is written for the user."""


class Kept(BaseModel):
    """The data that was in use before a backup was brought back."""

    name: str
    until: datetime  # when it was put aside
    bytes: int


class RestoreStatus(BaseModel):
    state: Literal["none", "working", "ready", "failed"] = "none"
    message: str = ""
    contents: Contents | None = None  # of the backup that is ready
    kept: list[Kept] = []


def _run(config: Config, database: str, data) -> str:
    """Loads the data. Returns the errors that were not expected."""
    arguments = ["pg_restore", "-U", config.db_user, "-d", database, "--no-owner"]
    command, environment = database_tool(config, arguments, stdin=True)
    with tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(  # noqa: S603
            command,
            env=environment,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=errors,
            creationflags=NO_WINDOW,
        )
        try:
            backup_file.feed(process, data)
            process.wait()
        finally:
            process.kill()
        errors.seek(0)
        lines = errors.read().decode(errors="replace").splitlines()
    return "\n".join(x for x in lines if "error:" in x and EXPECTED not in x)


async def load(file: Path, name: str, config: Config) -> Contents:
    """Into a new database with this name. It is dropped again when anything is wrong."""
    admin = await connect_to(config, "postgres")
    try:
        if await admin.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", name):
            raise RestoreFailed(f"The database {name} exists already.")
        await admin.execute(f'CREATE DATABASE "{name}"')
        try:
            return await _load(file, name, config)
        except BaseException:
            await admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
            raise
    finally:
        await admin.close()


async def _load(file: Path, name: str, config: Config) -> Contents:
    conn = await connect_to(config, name)
    try:
        await conn.execute("CREATE EXTENSION IF NOT EXISTS timescaledb")
        await conn.fetchval("SELECT timescaledb_pre_restore()")
    finally:
        await conn.close()

    def read() -> str:
        with backup_file.opened(file) as data:
            return _run(config, name, data)

    errors = await asyncio.to_thread(read)
    conn = await connect_to(config, name)
    try:
        await conn.fetchval("SELECT timescaledb_post_restore()")
        rows = await backup_file.count_rows(conn)
        expected = backup_file.contents_of(file)
        if errors:
            log.error("restore: %s", errors[-800:])
        if not rows.get("schema_migrations") or (rows != expected.rows if expected else errors):
            raise RestoreFailed("The backup is not complete, so it is not used.")
        ours = {p.name for p in MIGRATIONS_DIR.glob("*.sql")}
        if {r["name"] for r in await conn.fetch("SELECT name FROM schema_migrations")} - ours:
            raise RestoreFailed(
                "This backup is from a newer version of the app. Update the app first."
            )
        await conn.execute("ANALYZE")  # without it, the first questions would be slow
        return expected or Contents(
            version="",
            code="",
            made_at=await conn.fetchval("SELECT coalesce(max(at), now()) FROM app_log"),
            newest_price=await conn.fetchval("SELECT max(ts) FROM candles"),
            newest_news=await conn.fetchval("SELECT max(published_at) FROM news"),
            rows=rows,
        )
    finally:
        await conn.close()


async def swap(config: Config, name: str) -> str:
    """The app uses this database from now on. Returns the name of the one from before.

    Nobody can connect to that one, so that nothing works in it any more.
    """
    now, before = config.db_name, f"{config.db_name}_before_{datetime.now(UTC):{DATE}}"
    admin = await connect_to(config, "postgres")
    try:
        for database in (now, name):
            await admin.execute(f'ALTER DATABASE "{database}" ALLOW_CONNECTIONS false')
        try:
            async with asyncio.timeout(END_WAIT):
                while await admin.fetchval(  # noqa: ASYNC110 - only the database knows it
                    "SELECT count(pg_terminate_backend(pid)) FROM pg_stat_activity"
                    " WHERE datname = ANY($1::text[])",
                    [now, name],
                ):
                    await asyncio.sleep(0.1)
            async with admin.transaction():
                await admin.execute(f'ALTER DATABASE "{now}" RENAME TO "{before}"')
                await admin.execute(f'ALTER DATABASE "{name}" RENAME TO "{now}"')
        except BaseException:
            for database in (now, name):
                await admin.execute(f'ALTER DATABASE "{database}" ALLOW_CONNECTIONS true')
            raise
        await admin.execute(f'ALTER DATABASE "{now}" ALLOW_CONNECTIONS true')
    finally:
        await admin.close()
    return before


class Restore:
    def __init__(self, config: Config, start_again: Callable[[], None]) -> None:
        self._config = config
        self._start_again = start_again
        self._new = f"{config.db_name}_new"
        self._kept = re.compile(rf"{re.escape(config.db_name)}_before_(\d{{8}}_\d{{6}}_\d{{6}})")
        self._status = RestoreStatus()
        self._busy = threading.Lock()

    @property
    def upload(self) -> Path:
        """Where the page puts the file."""
        return self._config.backups / "brought-back.part"

    def claim(self) -> bool:
        """True for the one who may go on. `begin` or `give_up` has to follow."""
        if self._status.state == "ready" or not self._busy.acquire(blocking=False):
            return False
        self._status = RestoreStatus(state="working", message="Receiving the file")
        return True

    def give_up(self) -> None:
        self.upload.unlink(missing_ok=True)
        self._status = RestoreStatus()
        self._busy.release()

    def begin(self, file: Path) -> None:
        """Blocks for some minutes. The result is in the status."""
        self._status = RestoreStatus(
            state="working", message="Loading the backup beside your present data"
        )
        try:
            contents = asyncio.run(self._load(file))
            self._status = RestoreStatus(state="ready", contents=contents)
            log.info("a backup of %s is ready to be used", contents.made_at)
        except (RestoreFailed, JobFailed) as exc:
            self._status = RestoreStatus(state="failed", message=str(exc))
        except Exception as exc:
            log.exception("the backup could not be brought back")
            self._status = RestoreStatus(
                state="failed",
                message=f"It could not be loaded ({type(exc).__name__}). Your data is as before.",
            )
        finally:
            self.upload.unlink(missing_ok=True)
            self._busy.release()

    async def _load(self, file: Path) -> Contents:
        await self._drop(self._new)  # left from an app that was stopped meanwhile
        return await load(file, self._new, self._config)

    async def _drop(self, name: str) -> None:
        admin = await connect_to(self._config, "postgres")
        try:
            await admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        finally:
            await admin.close()

    async def status(self) -> RestoreStatus:
        with contextlib.suppress(OSError, asyncpg.PostgresError):
            self._status.kept = await self.kept()
        return self._status

    async def kept(self) -> list[Kept]:
        admin = await connect_to(self._config, "postgres")
        try:
            rows = await admin.fetch(
                "SELECT datname, pg_database_size(datname) AS bytes FROM pg_database"
            )
        finally:
            await admin.close()
        found = [
            Kept(
                name=r["datname"],
                until=datetime.strptime(match[1], DATE).replace(tzinfo=UTC),
                bytes=r["bytes"],
            )
            for r in rows
            if (match := self._kept.fullmatch(r["datname"]))
        ]
        return sorted(found, key=lambda k: k.until, reverse=True)

    async def cancel(self) -> None:
        """The backup that is ready is not wanted."""
        if self._status.state == "ready":
            await self._drop(self._new)
        if self._status.state != "working":
            self._status = RestoreStatus()

    async def use(self) -> bool:
        if self._status.state != "ready":
            return False
        await self._change(self._new)
        return True

    async def go_back(self, name: str) -> bool:
        if self._status.state == "working" or name not in {k.name for k in await self.kept()}:
            return False
        await self._change(name)
        return True

    async def _change(self, name: str) -> None:
        before = await swap(self._config, name)
        log.info("%s is used now, and %s is kept", name, before)
        self._status = RestoreStatus()
        self._start_again()  # nothing of the old data may stay in the memory

    async def delete(self, name: str) -> bool:
        if name not in {k.name for k in await self.kept()}:
            return False
        await self._drop(name)
        return True


def newest(folder: Path) -> Path:
    found = sorted(
        files(folder, "full") + files(folder, "before-update"),
        key=lambda f: f.stat().st_mtime,
    )
    if not found:
        raise RestoreFailed(f"There is no backup in {folder}.")
    return found[-1]


def main() -> None:
    config = Config(api_token="0" * 16)
    parser = argparse.ArgumentParser(description="Bring a backup back, while the app is stopped.")
    parser.add_argument("file", nargs="?", type=Path, help="a backup, or a folder with some")
    given: Path = parser.parse_args().file or config.backups
    new = f"{config.db_name}_new"

    async def bring_back(file: Path) -> str:
        await load(file, new, config)
        return await swap(config, new)

    try:
        file = newest(given) if given.is_dir() else given
        print(f"Loading {file.name}. This takes a few minutes.")
        print(f"Done. The data from before is kept in {asyncio.run(bring_back(file))}.")
    except (RestoreFailed, JobFailed) as exc:
        sys.exit(str(exc))


def end_program() -> None:
    """Docker starts the app again at once. The page still gets its answer, and waits."""
    threading.Timer(0.3, os._exit, [0]).start()


if __name__ == "__main__":
    main()
