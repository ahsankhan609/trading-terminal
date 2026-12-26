"""The app in Docker and the helper on Windows, talking to each other over a real connection."""

import asyncio
import os
import sys
from types import SimpleNamespace

import pytest

from macro_terminal import credentials, far, helper, mt5
from macro_terminal.config import HelperConfig
from macro_terminal.credentials import PROVIDERS
from macro_terminal.far import (
    CalendarFiles,
    Far,
    FarKeyring,
    FarLaptop,
    FarLink,
    FarProgram,
    HelperFailed,
    HelperMissing,
)
from macro_terminal.jobs import JobFailed
from macro_terminal.laptop import Laptop
from macro_terminal.mt5 import CLOSED, Mt5Unavailable

TOKEN = "helper-token-0123456789"

WORKER = """
import json, sys
for line in sys.stdin:
    name, *rest = json.loads(line)
    if name == "connect":
        answer = {"result": {"ok": rest[0].endswith("terminal64.exe"), "message": "Connected."}}
    elif name == "fail":
        answer = {"error": "disconnected"}
    else:
        answer = {"result": [name, *rest, "x" * 200_000]}
    print(json.dumps(answer), flush=True)
"""


class FakeLaptop(Laptop):
    def clouds(self):
        return []

    def newer_programs(self):
        return []


@pytest.fixture
def running(monkeypatch):
    state = {"open": True}
    monkeypatch.setattr(mt5, "is_running", lambda _: state["open"])
    return state


@pytest.fixture
async def there(tmp_path, monkeypatch, running):
    """The helper, with a MetaTrader that only pretends."""
    terminal, script = tmp_path / "terminal64.exe", tmp_path / "worker.py"
    terminal.touch()
    script.write_text(WORKER)
    config = HelperConfig(_env_file=None, helper_token=TOKEN, icmarkets_terminal=terminal)
    it = helper.Helper(config, FakeLaptop())
    start = mt5.Mt5Link._start

    async def pretend(link):
        link._command = [sys.executable, str(script)]
        return await start(link)

    monkeypatch.setattr(mt5.Mt5Link, "_start", pretend)
    server = await asyncio.start_server(it.serve, "127.0.0.1", 0, limit=helper.LONGEST_LINE)
    port = server.sockets[0].getsockname()[1]
    async with server:
        yield SimpleNamespace(helper=it, far=Far(f"127.0.0.1:{port}", TOKEN), port=port)


async def ask(there, *question):
    return await asyncio.to_thread(there.far.ask, *question)


async def test_without_the_token_nothing_is_answered(there, memory_keyring):
    stranger = Far(f"127.0.0.1:{there.port}", "wrong")
    with pytest.raises(HelperMissing):
        await asyncio.to_thread(stranger.ask, "mt5_state")
    reader, writer = await asyncio.open_connection("127.0.0.1", there.port)
    writer.write(
        b"POST / HTTP/1.1\r\nHost: evil.example\r\n\r\n"
    )  # a website that guesses the port
    assert await reader.read() == b""
    writer.close()


async def test_a_helper_that_is_not_there():
    nobody = Far("127.0.0.1:1", TOKEN)
    with pytest.raises(HelperMissing, match="small window"):
        await asyncio.to_thread(nobody.ask, "usage")
    with pytest.raises(Mt5Unavailable) as caught:
        await FarLink(nobody, "icmarkets").connect()
    assert caught.value.state == "error"
    program = FarProgram(nobody)
    await asyncio.to_thread(program.open)
    assert not program.opened


async def test_metatrader_through_the_helper(there, running):
    link = FarLink(there.far, "icmarkets")
    assert await link.connect() == "Connected."
    name, symbol, long = await link.call("quotes", "XAUUSD", timeout=5)
    assert (name, symbol, len(long)) == ("quotes", "XAUUSD", 200_000)
    second = link.another()
    await second.connect()
    await second.stop()
    assert link.connected, "each has a worker of its own"
    running["open"] = False
    with pytest.raises(Mt5Unavailable, match=CLOSED):
        await link.call("fail", timeout=5)
    with pytest.raises(Mt5Unavailable) as caught:
        await link.connect()
    assert caught.value.state == "closed"


async def test_the_worker_ends_with_the_connection(there, monkeypatch):
    workers = []
    start = mt5.Mt5Link._start

    async def remember(link):
        workers.append(await start(link))
        return workers[-1]

    monkeypatch.setattr(mt5.Mt5Link, "_start", remember)
    link = FarLink(there.far, "icmarkets")
    await link.connect()
    await link.stop()
    async with asyncio.timeout(5):
        await workers[0].wait()


async def test_keys_are_kept_on_windows(there, memory_keyring, monkeypatch):
    mine = FarKeyring(there.far)
    monkeypatch.setattr(credentials.keyring, "get_password", mine.get_password)
    # The helper runs in the same process here, so it gets the store of the test itself.
    monkeypatch.setattr(helper.keyring, "get_password", memory_keyring.get_password)
    fred, broker = PROVIDERS["fred"], PROVIDERS["icmarkets"]
    name = credentials.service(fred, fred.fields[0])
    await asyncio.to_thread(mine.set_password, name, "api_key", "a-key")
    assert await asyncio.to_thread(mine.get_password, name, "api_key") == "a-key"
    login = credentials.service(broker, broker.fields[1])
    await asyncio.to_thread(mine.set_password, login, "password", "investor-secret")
    assert memory_keyring.values[login, "password"] == "investor-secret"
    assert await asyncio.to_thread(mine.get_password, login, "password") == helper.HIDDEN
    memory_keyring.values["Bank", "me"] = "private"
    with pytest.raises(HelperFailed):
        await asyncio.to_thread(mine.get_password, "Bank", "me")
    await asyncio.to_thread(mine.delete_password, name, "api_key")
    assert (name, "api_key") not in memory_keyring.values


async def test_calendar_files_are_copied_when_they_change(there, tmp_path, monkeypatch):
    source, target = tmp_path / "source", tmp_path / "copy"
    source.mkdir()
    monkeypatch.setattr(helper, "folder_of", lambda _: source)
    files = CalendarFiles(there.far, target)
    assert await asyncio.to_thread(files.bring) is None, "the service is not there yet"
    for name in ("status.tsv", "values.tsv"):
        (source / name).write_text(f"{name}\r\n1\t€\r\n", encoding="utf-16", newline="")
    os.utime(source / "values.tsv", ns=(10**18, 10**18))
    assert await asyncio.to_thread(files.bring) == target
    assert (target / "values.tsv").read_bytes() == (source / "values.tsv").read_bytes()
    assert (target / "values.tsv").stat().st_mtime_ns == 10**18
    asked = []
    real = there.helper.actions["calendar_file"]
    there.helper.actions["calendar_file"] = lambda name: asked.append(name) or real(name)
    (source / "values.tsv").write_text("new", encoding="utf-16")
    await asyncio.to_thread(files.bring)
    assert asked == ["values.tsv"]
    with pytest.raises(HelperFailed):
        await ask(there, "calendar_file", "..\\..\\secret.txt")


async def test_a_backup_is_only_copied_by_its_name(there, tmp_path, monkeypatch):
    (tmp_path / "macro-terminal-full-2026-12-26_1200.zip").touch()
    there.helper._home = tmp_path
    laptop = FarLaptop(there.far)
    with pytest.raises(JobFailed, match="no such backup"):
        await asyncio.to_thread(laptop.put_in_cloud, "google", tmp_path, "..\\.env")
    monkeypatch.setattr(there.helper._laptop, "put_in_cloud", lambda *given: str(given[1:]))
    copied = await asyncio.to_thread(
        laptop.put_in_cloud, "google", tmp_path, "macro-terminal-full-2026-12-26_1200.zip"
    )
    assert copied == str((tmp_path, "macro-terminal-full-2026-12-26_1200.zip"))
    assert await asyncio.to_thread(laptop.name_of, tmp_path) == str(tmp_path)


async def test_what_the_laptop_uses(there, caplog):
    laptop = FarLaptop(there.far)
    values = await asyncio.to_thread(laptop.usage)
    assert values["memory_free_mb"] > 0
    assert "time" not in values
    assert not caplog.records
    monkey = far.CLOCKS_APART
    far.CLOCKS_APART = -1
    try:
        await asyncio.to_thread(laptop.usage)
    finally:
        far.CLOCKS_APART = monkey
    assert "clock of Docker" in caplog.text


async def test_the_free_space_is_known_without_the_helper(tmp_path):
    laptop = FarLaptop(Far("127.0.0.1:1", TOKEN), tmp_path)
    assert await asyncio.to_thread(laptop.disk_free) > 0


async def test_an_error_in_the_helper_says_nothing_private(there):
    def fails():
        raise RuntimeError("C:\\Users\\somebody")

    there.helper.actions["disk_free"] = fails
    with pytest.raises(HelperFailed) as caught:
        await ask(there, "disk_free")
    assert "somebody" not in str(caught.value)
    with pytest.raises(HelperFailed):
        await ask(there, "format_the_disk")


async def test_keys_are_remembered_while_the_helper_is_away(there, memory_keyring, monkeypatch):
    monkeypatch.setattr(helper.keyring, "get_password", memory_keyring.get_password)
    fred = PROVIDERS["fred"]
    name = credentials.service(fred, fred.fields[0])
    memory_keyring.values[name, "api_key"] = "a-key"
    mine = FarKeyring(there.far)
    assert await asyncio.to_thread(mine.get_password, name, "api_key") == "a-key"
    mine._far = Far("127.0.0.1:1", TOKEN)
    monkeypatch.setattr(far, "KEY_SECONDS", 0)
    assert await asyncio.to_thread(mine.get_password, name, "api_key") == "a-key"
    with pytest.raises(HelperMissing):
        await asyncio.to_thread(mine.get_password, name, "another")
