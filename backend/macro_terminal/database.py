"""Connection pool, migrations, and a supervisor that reconnects when Docker comes back."""

import asyncio
import hashlib
import json
import logging
from pathlib import Path
from typing import Literal

import asyncpg
from pydantic import BaseModel

from .config import Config

log = logging.getLogger(__name__)

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
MIGRATION_LOCK = 727_001
RETRY_SECONDS = 2
PING_SECONDS = 5


class DatabaseStatus(BaseModel):
    state: Literal["connecting", "connected", "error"]
    message: str
    postgres: str | None = None
    timescaledb: str | None = None
    pgvector: str | None = None


class DatabaseUnavailable(Exception):
    pass


class MigrationError(Exception):
    pass


async def _init_connection(conn: asyncpg.Connection) -> None:
    await conn.set_type_codec("jsonb", encoder=json.dumps, decoder=json.loads, schema="pg_catalog")


def _load_migrations(directory: Path) -> list[tuple[str, str]]:
    return [(p.name, p.read_text(encoding="utf-8")) for p in sorted(directory.glob("*.sql"))]


async def migrate(conn: asyncpg.Connection, directory: Path = MIGRATIONS_DIR) -> list[str]:
    """Apply new migrations in order, each in its own transaction. Returns those applied."""
    applied: list[str] = []
    await conn.execute("SELECT pg_advisory_lock($1)", MIGRATION_LOCK)
    try:
        await conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            " name text PRIMARY KEY, checksum text NOT NULL,"
            " applied_at timestamptz NOT NULL DEFAULT now())"
        )
        done = {
            r["name"]: r["checksum"]
            for r in await conn.fetch("SELECT name, checksum FROM schema_migrations")
        }
        for name, sql in _load_migrations(directory):
            checksum = hashlib.sha256(sql.encode()).hexdigest()
            if name in done:
                if done[name] != checksum:
                    raise MigrationError(
                        f"{name} was edited after it was applied. "
                        "Restore it and put the change in a new migration."
                    )
                continue
            async with conn.transaction():
                await conn.execute(sql)
                await conn.execute(
                    "INSERT INTO schema_migrations (name, checksum) VALUES ($1, $2)",
                    name,
                    checksum,
                )
            applied.append(name)
            log.info("applied migration %s", name)
    finally:
        await conn.execute("SELECT pg_advisory_unlock($1)", MIGRATION_LOCK)
    return applied


def _explain(exc: Exception) -> str:
    match exc:
        case MigrationError():
            return str(exc)
        case asyncpg.InvalidPasswordError():
            return "The database rejected the password in .env."
        case asyncpg.CannotConnectNowError():
            return "The database is starting up."
        case asyncpg.PostgresError():
            return f"Database error: {exc}"
        case OSError() | TimeoutError() | asyncpg.InterfaceError():
            return "Can't reach the database. Check that Docker Desktop is running."
        case _:
            return f"Unexpected database error ({type(exc).__name__})."


class Database:
    def __init__(self, config: Config) -> None:
        self._config = config
        self._pool: asyncpg.Pool | None = None
        self.status = DatabaseStatus(state="connecting", message="Connecting to the database.")

    @property
    def pool(self) -> asyncpg.Pool:
        if self._pool is None:
            raise DatabaseUnavailable(self.status.message)
        return self._pool

    async def supervise(self) -> None:
        """Run until cancelled: connect, then ping, and reconnect after any failure."""
        try:
            while True:
                try:
                    if self._pool is None:
                        await self._connect()
                    else:
                        await self._pool.fetchval("SELECT 1", timeout=5)
                except Exception as exc:
                    message = _explain(exc)
                    if message != self.status.message:
                        log.warning("%s", message)
                    self._drop_pool()
                    self.status = DatabaseStatus(state="error", message=message)
                await asyncio.sleep(PING_SECONDS if self._pool else RETRY_SECONDS)
        finally:
            self._drop_pool()

    async def _connect(self) -> None:
        c = self._config
        pool = await asyncpg.create_pool(
            host=c.db_host,
            port=c.db_port,
            database=c.db_name,
            user=c.db_user,
            password=c.db_password.get_secret_value(),
            min_size=1,
            max_size=8,
            timeout=5,
            command_timeout=30,
            init=_init_connection,
        )
        try:
            async with pool.acquire() as conn:
                await migrate(conn)
                versions = dict(
                    await conn.fetch(
                        "SELECT extname, extversion FROM pg_extension"
                        " WHERE extname IN ('timescaledb', 'vector')"
                    )
                )
                postgres = await conn.fetchval("SHOW server_version")
        except BaseException:
            pool.terminate()
            raise
        self._pool = pool
        self.status = DatabaseStatus(
            state="connected",
            message="Connected.",
            postgres=postgres.split()[0],
            timescaledb=versions.get("timescaledb"),
            pgvector=versions.get("vector"),
        )
        log.info("database connected")

    def _drop_pool(self) -> None:
        if self._pool is not None:
            self._pool.terminate()
            self._pool = None
