import asyncio
import os
import uuid

import asyncpg
import keyring
import pytest
from keyring.backend import KeyringBackend
from keyring.errors import PasswordDeleteError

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


@pytest.fixture(autouse=True)
def memory_keyring():
    """Tests must never touch the real Windows Credential Manager."""
    original = keyring.get_keyring()
    backend = MemoryKeyring()
    keyring.set_keyring(backend)
    yield backend
    keyring.set_keyring(original)


@pytest.fixture
def offline_config():
    """Points at a port where nothing listens."""
    return Config(
        _env_file=None, db_port=1, db_password="unused", api_token=TOKEN, prices=False, news=False
    )


@pytest.fixture
async def db_config():
    """A throwaway database, so tests never touch the real one."""
    base = Config(api_token=TOKEN, prices=False, news=False)
    password = base.db_password.get_secret_value()
    name = f"mt_test_{os.getpid()}_{uuid.uuid4().hex[:8]}"
    admin = await asyncpg.connect(
        host=base.db_host,
        port=base.db_port,
        user=base.db_user,
        password=password,
        database="postgres",
    )
    try:
        await admin.execute(f'CREATE DATABASE "{name}"')
        try:
            yield base.model_copy(update={"db_name": name})
        finally:
            await admin.execute(f'DROP DATABASE "{name}" WITH (FORCE)')
    finally:
        await admin.close()


@pytest.fixture
async def database(db_config):
    db = Database(db_config)
    task = asyncio.create_task(db.supervise())
    async with asyncio.timeout(30):
        while db.status.state != "connected":
            assert db.status.state != "error", db.status.message
            await asyncio.sleep(0.05)
    yield db
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
