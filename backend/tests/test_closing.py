import asyncio
from types import SimpleNamespace

import httpx
import pytest
from conftest import TOKEN
from fastapi import FastAPI

from macro_terminal import closing
from macro_terminal.api import create_app


class Program:
    def __init__(self, opened: bool) -> None:
        self.opened = opened
        self.closed = 0
        self.connected = self.used = True

    def give_up(self) -> None:
        self.used = False

    async def stop(self) -> None:
        self.connected = self.used

    def close(self) -> None:
        assert not self.connected, "a connection would open it again"
        self.closed += 1


def make(state: str = "connected", opened: bool = False):
    app, program = FastAPI(), Program(opened)
    database = SimpleNamespace(status=SimpleNamespace(state=state))
    closing.add_routes(
        app,
        [SimpleNamespace(program=program, give_up=program.give_up, stop=program.stop)],
        database,
    )
    release = asyncio.Event()

    @app.put("/slow")
    async def slow() -> None:
        await release.wait()

    client = httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://api")
    return client, program, release


async def test_waits_for_a_change_that_is_being_written():
    client, _, release = make()
    async with client:
        writing = asyncio.create_task(client.put("/slow"))
        await asyncio.sleep(0.05)
        saving = asyncio.create_task(client.post("/closing/database"))
        await asyncio.sleep(0.2)
        assert not saving.done()
        release.set()
        assert (await saving).json() == {"ok": True, "message": "All changes are stored."}
        await writing


async def test_does_not_wait_for_ever(monkeypatch):
    monkeypatch.setattr(closing, "WAIT_SECONDS", 0.1)
    client, _, release = make()
    async with client:
        writing = asyncio.create_task(client.put("/slow"))
        await asyncio.sleep(0.05)
        assert (await client.post("/closing/database")).json()["ok"] is False
        release.set()
        await writing


async def test_says_when_the_database_is_not_there():
    client, _, _ = make(state="error")
    async with client:
        assert (await client.post("/closing/database")).json()["ok"] is False


@pytest.mark.parametrize(("opened", "closed"), [(True, 1), (False, 0)])
async def test_closes_only_a_metatrader_that_the_app_opened(opened, closed):
    client, program, _ = make(opened=opened)
    async with client:
        assert (await client.post("/closing/metatrader")).json()["ok"] is True
    assert program.closed == closed


async def test_the_app_has_the_steps_and_they_need_the_token(offline_config):
    transport = httpx.ASGITransport(create_app(offline_config))
    async with httpx.AsyncClient(transport=transport, base_url="http://api") as client:
        assert (await client.post("/closing/database")).status_code == 401
        answer = await client.post("/closing/database", headers={"X-MT-Token": TOKEN})
        assert answer.status_code == 200
