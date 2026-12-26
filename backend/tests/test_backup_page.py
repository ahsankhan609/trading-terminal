"""Downloading a backup, bringing one back, and the choices of the browser, through the API."""

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from macro_terminal import api, choices
from macro_terminal.api import create_app
from tests.conftest import TOKEN

NAME = "macro-terminal-full-2026-12-26_1200.zip"
LOGIN = {"X-MT-Token": TOKEN}


@pytest.fixture
async def page(offline_config, tmp_path):
    (tmp_path / NAME).write_bytes(b"data")
    app = create_app(offline_config.model_copy(update={"backups": tmp_path}))
    async with AsyncClient(transport=ASGITransport(app), base_url="http://test") as it:
        yield it


async def test_a_download_needs_a_ticket(page, monkeypatch):
    assert (await page.post(f"/backups/{NAME}/ticket")).status_code == 401
    assert (await page.post("/backups/other.zip/ticket", headers=LOGIN)).status_code == 404
    path = (await page.post(f"/backups/{NAME}/ticket", headers=LOGIN)).json()
    answer = await page.get(path)
    assert (answer.status_code, answer.content) == (200, b"data")
    assert NAME in answer.headers["content-disposition"]
    assert (await page.get("/backups/file/guess")).status_code == 404
    monkeypatch.setattr(api, "TICKET_SECONDS", -1)
    late = (await page.post(f"/backups/{NAME}/ticket", headers=LOGIN)).json()
    assert (await page.get(late)).status_code == 404


async def test_a_file_that_is_no_backup(page, tmp_path):
    assert (await page.put("/restore/file", content=b"holiday")).status_code == 401
    assert (await page.put("/restore/file", content=b"x", headers=LOGIN)).status_code == 202
    status = (await page.get("/restore", headers=LOGIN)).json()
    assert status["state"] == "failed"  # there is no database here at all
    assert [f.name for f in tmp_path.iterdir()] == [NAME], "the file is not left behind"
    assert (await page.post("/restore/use", headers=LOGIN)).status_code == 409
    await page.delete("/restore", headers=LOGIN)
    assert (await page.get("/restore", headers=LOGIN)).json()["state"] == "none"


async def test_no_space_for_it(page, monkeypatch):
    monkeypatch.setattr(api, "SPACE_LEFT", 2**60)
    answer = await page.put("/restore/file", content=b"x", headers=LOGIN)
    assert (answer.status_code, "space" in answer.json()["detail"]) == (507, True)


async def test_the_choices_of_a_browser(database):
    db = database.pool
    assert await choices.load(db) == choices.Choices(at=None, values={})
    first = await choices.save(db, choices.Changes(values={"indicators:GOLD": "[]"}))
    await choices.save(db, choices.Changes(values={"indicators:GOLD": "[1]", "chart-news": "0"}))
    now = await choices.load(db)
    assert now.values == {"indicators:GOLD": "[1]", "chart-news": "0"}
    assert now.at > first
    with pytest.raises(ValidationError):
        choices.Changes(values={"<b>": "1"})
