import asyncio
import contextlib
import os
import shutil
import subprocess
import uuid
from pathlib import Path

import asyncpg
import keyring
import pytest
from keyring.backend import KeyringBackend
from keyring.errors import PasswordDeleteError

from macro_terminal import ai_models, ai_use
from macro_terminal.config import Config
from macro_terminal.database import Database

TOKEN = "test-token-0123456789"


class MemoryKeyring(KeyringBackend):
    priority = 1

    def __init__(self):
        super().__init__()
        self.values = {}

    def get_password(self, service, username):
        return self.values.get((service, username))

    def set_password(self, service, username, password):
        self.values[service, username] = password

    def delete_password(self, service, username):
        if self.values.pop((service, username), None) is None:
            raise PasswordDeleteError(username)


@pytest.fixture(scope="session", autouse=True)
def engine():
    """The ORB engine as its source is now. This takes no time when nothing changed."""
    if cargo := shutil.which("cargo"):
        folder = Path(__file__).parents[2] / "engine"
        subprocess.run([cargo, "build", "--release", "--quiet"], cwd=folder, check=True)  # noqa: S603


@pytest.fixture(autouse=True)
def memory_keyring():
    """Tests must never touch the real Windows Credential Manager."""
    original = keyring.get_keyring()
    backend = MemoryKeyring()
    keyring.set_keyring(backend)
    yield backend
    keyring.set_keyring(original)


@pytest.fixture(autouse=True)
def no_metatrader(monkeypatch, tmp_path):
    """Tests must never open the real MetaTrader 5."""
    monkeypatch.setenv("MT_ICMARKETS_TERMINAL", str(tmp_path / "no-terminal64.exe"))


@pytest.fixture(autouse=True)
def rested_models():
    """No test finds a model at its limit because of the tests before it."""
    ai_use.USE.__init__()
    ai_models.PLAN.chosen = {}


@pytest.fixture
def offline_config():
    """Points at a port where nothing listens."""
    return Config(
        _env_file=None, db_port=1, db_password="unused", api_token=TOKEN, prices=False, news=False
    )


async def _admin(config):
    return await asyncpg.connect(
        host=config.db_host,
        port=config.db_port,
        user=config.db_user,
        password=config.db_password.get_secret_value(),
        database="postgres",
    )


@pytest.fixture(scope="session")
def ready_made():
    """A database with all migrations. A copy of it is there much sooner than a new one."""
    config = Config(api_token=TOKEN, prices=False, news=False)
    name = f"mt_test_{os.getpid()}_ready"

    async def make():
        admin = await _admin(config)
        try:
            await admin.execute(f'CREATE DATABASE "{name}"')
            async with _connected(config.model_copy(update={"db_name": name})):
                pass
            # Nothing may be connected while it is copied, not even the jobs of TimescaleDB.
            await admin.execute(f'ALTER DATABASE "{name}" ALLOW_CONNECTIONS false')
            await admin.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = $1", name
            )
        finally:
            await admin.close()

    async def drop():
        admin = await _admin(config)
        try:
            await admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        finally:
            await admin.close()

    try:
        asyncio.run(make())
        yield name
    finally:
        asyncio.run(drop())


@pytest.fixture
async def db_config(ready_made):
    """A throwaway database, so tests never touch the real one."""
    base = Config(api_token=TOKEN, prices=False, news=False)
    name = f"mt_test_{os.getpid()}_{uuid.uuid4().hex[:8]}"
    admin = await _admin(base)
    try:
        await admin.execute(f'CREATE DATABASE "{name}" TEMPLATE "{ready_made}"')
        try:
            yield base.model_copy(update={"db_name": name})
        finally:
            await admin.execute(f'DROP DATABASE "{name}" WITH (FORCE)')
    finally:
        await admin.close()


@contextlib.asynccontextmanager
async def _connected(config):
    db = Database(config)
    task = asyncio.create_task(db.supervise())
    try:
        async with asyncio.timeout(60):
            while db.status.state != "connected":
                assert db.status.state != "error", db.status.message
                await asyncio.sleep(0.05)
        yield db
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@pytest.fixture
async def database(db_config):
    async with _connected(db_config) as db:
        yield db
