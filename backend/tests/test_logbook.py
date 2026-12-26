import json
import logging
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from conftest import TOKEN

from macro_terminal import credentials, logbook
from macro_terminal.api import create_app
from macro_terminal.credentials import PROVIDERS
from macro_terminal.laptop import OWN_PROGRAMS, Laptop
from macro_terminal.logbook import Cleaner, Logbook

AUTH = {"X-MT-Token": TOKEN}


async def stored(database) -> list[logbook.Entry]:
    return await logbook.entries(database.pool)


# ------------------------------------------------------- nothing private is written
@pytest.fixture
def cleaner(memory_keyring):
    credentials.write(PROVIDERS["finnhub"], {"api_key": "abc-very-secret"})
    credentials.write(
        PROVIDERS["icmarkets"], {"login": "51234", "password": "pass!word", "server": "Demo-3"}
    )
    cleaner = Cleaner()
    cleaner.learn()
    return cleaner


@pytest.mark.parametrize(
    ("text", "clean"),
    [
        ("key abc-very-secret refused", "key [secret] refused"),
        ("login 51234 at Demo-3", "login [secret] at [secret]"),
        ("account 12345678 connected", "account [number] connected"),
        ("GET https://x.com/api?token=zzz&a=1 failed", "GET https://x.com/api?[…] failed"),
        ("write to someone@example.com", "write to [email]"),
        ("gold 3637.02, 11759434.5 candles", "gold 3637.02, 11759434.5 candles"),
        ("odd \0 character", "odd  character"),
    ],
)
def test_private_details_are_taken_out(cleaner, text, clean):
    assert cleaner.text(text) == clean


def test_the_home_folder_is_not_shown(cleaner):
    path = str(logbook.Path.home() / "Desktop" / "file.py")
    assert cleaner.text(path).startswith("~")
    assert logbook.USER not in cleaner.text(repr(path))


def test_details_are_cleaned_too(cleaner):
    assert cleaner.value({"a": ["abc-very-secret", 12345678], "b": None}) == {
        "a": ["[secret]", 12345678],
        "b": None,
    }


# ------------------------------------------------------------------ writing
async def test_what_modules_log_is_stored(database):
    book = Logbook()
    logger = logging.getLogger("macro_terminal.test_only")
    logger.addHandler(book)
    try:
        logger.warning("it %s", "rains")
        try:
            raise ValueError("no")
        except ValueError:
            logger.exception("it broke")
    finally:
        logger.removeHandler(book)
    await book.write(database.pool)
    await book.write(database.pool)  # nothing is written twice
    broke, rains = await stored(database)
    assert (rains.level, rains.area, rains.message) == ("warning", "test_only", "it rains")
    assert broke.level == "error"
    assert "ValueError: no" in broke.details["traceback"]


async def test_lines_wait_in_a_file_while_there_is_no_database(database, tmp_path):
    first = Logbook(tmp_path)
    first.note("info", "app", "before")
    first.ended()
    shell = {
        "at": datetime.now(UTC).isoformat(),
        "level": "error",
        "area": "app",
        "message": "The backend stopped, 12345678",
    }
    (tmp_path / "waiting-shell.jsonl").write_text(json.dumps(shell) + "\nbroken line\n")
    second = Logbook(tmp_path)
    second.note("info", "app", "after")
    await second.write(database.pool)
    entries = await stored(database)
    assert {e.message.split(" after")[0] for e in entries} == {
        "before",
        "Closed",
        "The backend stopped, [number]",
        "after",
    }
    assert next(e for e in entries if e.message == "before").run == first.run_id
    assert not list(tmp_path.iterdir())


async def test_old_lines_are_deleted_and_problems_stay_longer(database):
    book = Logbook()
    for level in ("info", "error"):
        for days in (1, 40, 100):
            book.note(level, "app", f"{level} {days}")
            book._waiting[-1]["at"] = (datetime.now(UTC) - timedelta(days=days)).isoformat()
    await book.write(database.pool)
    await logbook.tidy(database.pool)
    assert {e.message for e in await stored(database)} == {"info 1", "error 1", "error 40"}


async def test_filters_and_pages(database):
    book = Logbook()
    book.note("info", "usage", "App 3%")
    book.note("info", "news", "loaded")
    book.note("error", "prices", "Lost")
    await book.write(database.pool)

    async def found(**asked) -> list[str]:
        return [e.message for e in await logbook.entries(database.pool, **asked)]

    assert await found() == ["Lost", "loaded"]
    assert await found(problems=True) == ["Lost"]
    assert await found(area="task") == ["loaded"]
    assert await found(area="usage") == ["App 3%"]
    assert await found(search="LO") == ["Lost", "loaded"]
    newest = (await stored(database))[0]
    assert await found(before=newest.id) == ["loaded"]


def test_usage_of_this_laptop():
    values = Laptop().usage()
    assert values["memory_mb"]["backend_and_window"] > 0
    assert values["disk_free_gb"] > 0
    assert "of one core" in logbook._in_words(values)
    # The user's browser is a child of the app when a website was opened from it.
    assert "msedgewebview2.exe".startswith(OWN_PROGRAMS)
    assert not "msedge.exe".startswith(OWN_PROGRAMS)


# ------------------------------------------------------------------ the API
async def test_actions_are_noted_without_what_was_typed(offline_config, memory_keyring):
    book = Logbook()
    transport = httpx.ASGITransport(create_app(offline_config, book=book))
    async with httpx.AsyncClient(transport=transport, base_url="http://api") as client:
        await client.put("/credentials/fred", headers=AUTH, json={"api_key": "my-own-key"})
        await client.get("/credentials", headers=AUTH)
        await client.post("/log", headers=AUTH, json={"message": "TypeError", "details": "at x"})
    noted = [(x["level"], x["area"], x["message"]) for x in book._waiting]
    assert noted == [
        ("info", "action", "PUT /credentials/{provider_id}"),
        ("error", "page", "TypeError"),
    ]
    assert "my-own-key" not in str(list(book._waiting))
    assert book.cleaner.text("my-own-key") == "[secret]"
