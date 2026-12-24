import asyncio

import httpx
import pytest
from conftest import TOKEN

from macro_terminal.api import create_app

EMA = {"key": "a", "id": "ema", "inputs": {"length": 50}, "colours": ["#4da3ff"]}
SYNC = {"symbol": False, "timeframe": False, "crosshair": True, "range": False}
GOLD = {
    "name": "Gold macro",
    "grid": "2h",
    "cells": [
        {"symbol": "GOLD", "timeframe": "1d", "studies": [EMA]},
        {"symbol": "DXY", "timeframe": "1mo", "studies": []},
    ],
    "sync": SYNC,
}


@pytest.fixture
async def client(database, db_config):
    app = create_app(db_config)
    transport = httpx.ASGITransport(app)
    headers = {"X-MT-Token": TOKEN}
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=transport, base_url="http://api", headers=headers) as c,
    ):
        for _ in range(200):
            if (await c.get("/health")).json()["state"] == "connected":
                break
            await asyncio.sleep(0.05)
        yield c


async def test_a_layout_is_saved_replaced_and_deleted(client):
    assert (await client.get("/layouts")).json() == []
    saved = (await client.put("/layouts", json=GOLD)).json()
    assert saved == GOLD | {"id": saved["id"]}
    await client.put("/layouts", json=GOLD | {"name": "aud pairs"})
    names = [layout["name"] for layout in (await client.get("/layouts")).json()]
    assert names == ["aud pairs", "Gold macro"]

    replaced = (
        await client.put("/layouts", json=GOLD | {"name": " GOLD macro ", "grid": "2v"})
    ).json()
    assert (replaced["id"], replaced["name"], replaced["grid"]) == (saved["id"], "GOLD macro", "2v")

    assert (await client.delete(f"/layouts/{saved['id']}")).status_code == 200
    assert [layout["name"] for layout in (await client.get("/layouts")).json()] == ["aud pairs"]


async def test_a_wrong_layout_is_refused(client):
    for wrong in (
        {"name": "  "},
        {"name": "x" * 41},
        {"grid": "9"},
        {"cells": []},
        {"cells": GOLD["cells"] * 3},
        {"cells": [{"symbol": "GOLD", "timeframe": "7m", "studies": []}]},
        {"more": 1},
    ):
        assert (await client.put("/layouts", json=GOLD | wrong)).status_code == 422, wrong
    assert (await client.get("/layouts")).json() == []
