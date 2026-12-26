"""Live prices with a stand-in for the MT5 worker, so the real program is never opened."""

import asyncio
import sys
import time
from datetime import UTC, datetime, timedelta

import httpx
import psutil
import pytest
from conftest import TOKEN
from starlette.testclient import TestClient, WebSocketDisconnect

from macro_terminal import mt5, prices
from macro_terminal.api import create_app
from macro_terminal.candles import ICMARKETS_CLOCK, utc_to_server
from macro_terminal.mt5 import Mt5Link, Mt5RequestFailed, Mt5Unavailable
from macro_terminal.prices import Broker, Prices, Quote, SourceStatus, UnknownSymbol
from macro_terminal.yahoo import Yahoo

WORKER = """
import json, sys, time
for line in sys.stdin:
    name, *arguments = json.loads(line)
    if name == "hang":
        time.sleep(60)
    if name == "crash":
        sys.exit(1)
    answer = {
        "connect": {"result": {"ok": True, "message": "Connected to Test."}},
        "symbols": {"result": SYMBOLS},
        "select": {"result": arguments[0] if arguments else []},
        "quotes": {"result": [
            [s, QUOTE_TIME, 3648.1, 3648.3, 0.5] for s in PRICED
            if arguments and s in arguments[0]
        ]},
        "lost": {"error": "disconnected"},
    }.get(name, {"error": "error -1"})
    print(json.dumps(answer), flush=True)
"""


OLDER = 6 * 2  # the years before the broker's, for six instruments, in days and weeks
PRICED = ["XAUUSD", "GOLD", "XBRUSD", *prices.DXY_POWERS]
SYMBOLS = [
    ["XAUUSD", "Gold vs US Dollar", "Metals\\XAUUSD", 2],
    ["GOLD", "Barrick Gold Corporation", "Nasdaq\\Stock\\GOLD", 2],
    ["MARIGOLD", "", "Nasdaq\\Warrant\\MARIGOLD", 4],
    ["USDSEK", "US Dollar vs Swedish Krona", "Forex\\USDSEK", 5],
    ["USTEC", "US Tech 100 Index", "Indexes\\USTEC", 2],
]


@pytest.fixture
def running(monkeypatch):
    state = {"open": True}
    monkeypatch.setattr(mt5, "is_running", lambda _: state["open"])
    return state


class FakeProgram:
    def __init__(self, running):
        self.running = running
        self.opened = False

    def open(self):
        self.opened = self.running["open"] = True


@pytest.fixture
async def link(tmp_path, running):
    terminal, script = tmp_path / "terminal64.exe", tmp_path / "worker.py"
    terminal.touch()
    now = str(utc_to_server(datetime.now(UTC), ICMARKETS_CLOCK))
    script.write_text(
        WORKER.replace("QUOTE_TIME", now)
        .replace("SYMBOLS", repr(SYMBOLS))
        .replace("PRICED", repr(PRICED))
    )
    link = Mt5Link(terminal, [sys.executable, str(script)])
    yield link
    await link.stop()


def icmarkets(link, program=None):
    return Broker("icmarkets", "IC Markets", ICMARKETS_CLOCK, link, program)


async def test_a_hung_mt5_is_stopped_and_can_be_connected_again(link):
    assert await link.connect() == "Connected to Test."
    # On Windows a virtual environment's python.exe starts the real one as its own child.
    launcher = psutil.Process(link._child.pid)
    processes = [launcher, *launcher.children(recursive=True)]
    started = time.monotonic()
    with pytest.raises(Mt5Unavailable) as caught:
        await link.call("hang", timeout=0.5)
    assert caught.value.state == "busy"
    assert time.monotonic() - started < 5
    assert psutil.wait_procs(processes, timeout=3)[1] == [], "nothing is left running"
    assert not link.connected

    await link.connect()
    assert (await link.call("quotes", ["XAUUSD"], timeout=5))[0][0] == "XAUUSD"


async def test_a_refused_login_is_not_tried_again(link, monkeypatch):
    """Repeating a wrong password could lock the account."""
    asked = []

    async def call(action, terminal, provider, timeout):  # noqa: ASYNC109
        asked.append(provider)
        return {"ok": False, "message": "refused", "refused": True}

    monkeypatch.setattr(link, "_provider", "icmarkets")
    monkeypatch.setattr(link, "call", call)
    for _ in range(3):
        with pytest.raises(Mt5Unavailable):
            await link.connect()
    assert asked == ["icmarkets", "", ""]


async def test_mt5_is_not_used_again_when_the_app_ends(link):
    """It still runs for some seconds, and connecting to it would open it again."""
    broker = icmarkets(link)
    await link.connect()
    connecting = asyncio.create_task(broker.history_link.connect())
    await asyncio.sleep(0)
    broker.give_up()
    await broker.stop()
    for ended in (connecting, link.connect(), broker.look_link.connect()):
        with pytest.raises(Mt5Unavailable):
            await ended
    assert not any(li.connected for li in (link, broker.history_link, broker.look_link))


async def test_a_closed_mt5_is_not_opened(link, running):
    running["open"] = False
    with pytest.raises(Mt5Unavailable) as caught:
        await link.connect()
    assert caught.value.state == "closed"
    assert not link.connected


async def test_closing_mt5_while_connected(link, running):
    await link.connect()
    running["open"] = False
    with pytest.raises(Mt5Unavailable) as caught:
        await link.call("lost", timeout=5)
    assert caught.value.state == "closed"


async def test_a_failed_request_keeps_the_connection_but_a_crash_does_not(link):
    await link.connect()
    with pytest.raises(Mt5RequestFailed):
        await link.call("anything", timeout=5)
    assert link.connected
    with pytest.raises(Mt5Unavailable):
        await link.call("crash", timeout=5)
    assert not link.connected


async def test_quotes_arrive_and_go_stale_when_mt5_closes(database, link, running, monkeypatch):
    monkeypatch.setattr(prices, "MT5_QUOTE_SECONDS", 0.1)
    offline = Yahoo(httpx.MockTransport(lambda _: httpx.Response(429)))
    program = FakeProgram(running)
    running["open"] = False
    service = Prices(database, [icmarkets(link, program)], offline)
    task = asyncio.create_task(service.run())

    async def until(condition):
        async with asyncio.timeout(20):
            while not condition(service.snapshot()):
                await asyncio.sleep(0.05)
        return service.snapshot()

    now = await until(lambda s: s.quotes and s.yahoo.state == "error")
    gold = now.quotes[0]
    assert (gold.symbol, gold.bid, gold.ask, gold.state) == ("GOLD", 3648.1, 3648.3, "live")
    assert abs(gold.time - datetime.now(UTC)) < timedelta(minutes=1)
    assert now.brokers[0].state == "ok"
    assert program.opened, "a closed MT5 is opened when the app starts"
    assert now.history.total == 15 * 8 + OLDER, "13 from this broker and 2 from Yahoo"
    assert "too many requests" in now.yahoo.message

    running["open"] = False
    await link.stop()
    now = await until(lambda s: s.brokers[0].state == "closed")
    assert now.quotes[0].state == "stale"
    assert now.quotes[0].bid == 3648.1
    assert not running["open"], "an MT5 closed later is not opened again"

    running["open"] = True
    await until(lambda s: s.brokers[0].state == "ok" and s.quotes[0].state == "live")
    verified = "SELECT symbol_verified_at FROM instruments WHERE symbol = 'GOLD'"
    assert await database.pool.fetchval(verified)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert not link.connected, "no worker is left behind"


async def test_instruments_are_added_and_removed(database, link):
    offline = Yahoo(httpx.MockTransport(lambda _: httpx.Response(429)))
    service = Prices(database, [icmarkets(link)], offline)
    task = asyncio.create_task(service.run())

    async def until(condition):
        async with asyncio.timeout(20):
            while not condition():
                await asyncio.sleep(0.05)

    def quoted():
        return {q.symbol for q in service.snapshot().quotes}

    await until(lambda: service.can_search and "GOLD" in quoted())
    found = service.search("gold")
    assert [s.symbol for s in found] == ["XAUUSD", "GOLD", "MARIGOLD"], "our own GOLD first"
    assert [s.asset_class for s in found] == ["metal", "stock", "other"]
    assert [s.added_as for s in found] == ["GOLD", None, None]
    assert service.search("krona")[0].symbol == "USDSEK"
    assert service.search("nothing like this") == []
    with pytest.raises(UnknownSymbol):
        await service.add("krona", "icmarkets")

    # Our GOLD is the metal, so the share needs another name. A double click adds it once.
    names = await asyncio.gather(service.add("GOLD", "icmarkets"), service.add("GOLD", "icmarkets"))
    assert names == ["GOLD.STOCK"] * 2
    assert await service.add("XAUUSD", "icmarkets") == "GOLD"
    assert service.snapshot().history.total == 16 * 8 + OLDER
    await until(lambda: "GOLD.STOCK" in quoted())

    await service.remove("GOLD.STOCK")
    await service.remove("DXY")
    await service.remove("US100")
    assert service.snapshot().history.total == 13 * 8 + OLDER - 2
    assert "GOLD.STOCK" not in quoted()
    dxy = service.search("usdx")[0]
    assert (dxy.label, dxy.source, dxy.added_as) == ("DXY", "yahoo", None)
    assert await service.add(dxy.symbol, "yahoo") == "DXY"
    us100 = service.search("us100")[0]
    assert (us100.symbol, us100.added_as) == ("USTEC", None), "found by our name for it"
    assert await service.add(us100.symbol, "icmarkets") == "US100"
    assert await service.add("GOLD", "icmarkets") == "GOLD.STOCK", "the same instrument as before"
    assert service.snapshot().history.total == 16 * 8 + OLDER
    assert await database.pool.fetchval("SELECT count(*) FROM instruments") == 34 + 1
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


async def test_quote_states(offline_config, link):
    broker = icmarkets(link)
    service = Prices(None, [broker], Yahoo())
    ok = SourceStatus(state="ok", message="")
    broker.status = service._yahoo_status = ok
    now = datetime.now(UTC)

    def state(source, minutes):
        service._order = ["X"]
        service._quotes = {
            "X": Quote(
                symbol="X",
                source=source,
                bid=1,
                ask=None,
                change_pct=None,
                time=now - timedelta(minutes=minutes),
            )
        }
        return service.snapshot().quotes[0].state

    assert state("icmarkets", 1) == "live"
    assert state("icmarkets", 20) == "idle"
    assert state("yahoo", 20) == "delayed"
    assert state("yahoo", 45) == "idle"

    broker.request_started = time.monotonic() - 10
    assert service.snapshot().brokers[0].state == "downloading"
    assert state("icmarkets", 1) == "live"


async def test_changes_are_measured_from_the_last_closes(offline_config, link):
    """Of the day, week and month before the quote. Days start at 17:00 in New York."""
    service = Prices(None, [icmarkets(link)], Yahoo())
    monday = datetime(2026, 12, 21, tzinfo=UTC)
    closes = {  # days from that Monday
        "GOLD": {-21: 90.0, -20: 95.0, -4: 96.0, -3: 100.0, 0: 101.0, 1: 102.0},
        "US10Y": {-3: 4.979, 1: 5.011, 2: 5.028, 3: 5.024},
    }
    service._closes = {
        symbol: [((monday + timedelta(days=d)).date(), close) for d, close in days.items()]
        for symbol, days in closes.items()
    }

    def changes(symbol, source, time):
        service._order = [symbol]
        service._quotes[symbol] = Quote(
            symbol=symbol, source=source, bid=5.024, ask=None, change_pct=None, time=time
        )
        quote = service.snapshot().quotes[0]
        return quote.change_pct, quote.week_close, quote.month_close

    thursday = monday + timedelta(days=3, hours=14)
    assert changes("GOLD", "icmarkets", thursday) == (None, 100.0, 90.0)
    today, week, month = changes("US10Y", "yahoo", thursday)
    assert today == pytest.approx((5.024 / 5.028 - 1) * 100), "yesterday, not two days ago"
    assert (week, month) == (4.979, None), "nothing is guessed when candles are not loaded"
    # The new week starts on Sunday at 17:00 in New York, which is 22:00 UTC in winter.
    assert changes("GOLD", "icmarkets", monday - timedelta(hours=3))[1] is None
    assert changes("GOLD", "icmarkets", monday - timedelta(hours=1))[1] == 100.0


async def test_closes_are_read_from_the_daily_candles(database, link):
    service = Prices(database, [icmarkets(link)], Yahoo())
    midnight = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    noon = midnight - timedelta(days=2, hours=12)
    await database.pool.execute(
        "INSERT INTO candles (instrument_id, timeframe, ts, bid_open, bid_high, bid_low, bid_close)"
        " SELECT id, '1d', t, 1, 1, 1, 7 FROM instruments, unnest($1::timestamptz[]) t"
        " WHERE symbol IN ('GOLD', 'GOLD.MQ')",
        [noon, noon - timedelta(days=60)],
    )
    await service._read_closes()
    assert service._closes == {"GOLD": [(noon.date(), 7.0)]}


def test_the_live_connection_needs_the_token(offline_config):
    with TestClient(create_app(offline_config)) as client:
        for protocols in (None, ["wrong"]):
            with (
                pytest.raises(WebSocketDisconnect),
                client.websocket_connect("/live", subprotocols=protocols),
            ):
                pass
        with client.websocket_connect("/live", subprotocols=[TOKEN]) as socket:
            message = socket.receive_json()
        assert message["quotes"] == []
        assert [b["id"] for b in message["brokers"]] == ["icmarkets"]
        assert message["brokers"][0]["state"] == "connecting"


async def test_which_source_each_price_comes_from(database, link):
    """Older history of other sources stays in the database, out of sight."""
    offline = Yahoo(httpx.MockTransport(lambda _: httpx.Response(429)))
    service = Prices(database, [icmarkets(link)], offline)
    task = asyncio.create_task(service.run())
    async with asyncio.timeout(20):
        while not (service.can_search and {"GOLD", "BRENT", "DXY"} <= service._quotes.keys()):
            await asyncio.sleep(0.05)

    quotes = {q.symbol: q for q in service.snapshot().quotes}
    assert quotes["GOLD"].source == quotes["BRENT"].source == "icmarkets"
    assert quotes["DXY"].source == "calculated"
    names = {s.name for x in service._loaders.values() for s in x.series}
    assert not any(name.endswith((".IC", ".MQ")) for name in names)
    assert not any("." in name for name in quotes)
    # Yahoo fills in the years before the broker's, but only with candles that go back far enough.
    older = {
        (s.name, s.timeframe) for x in service._loaders.values() for s in x.series if "." in s.name
    }
    symbols = ("GOLD", "SILVER", "BRENT", "WTI", "US100", "US500")
    assert older == {(f"{s}.YAHOO", tf) for s in symbols for tf in ("1d", "1w")}
    assert not any(s.label.endswith(".YAHOO") for s in service.search("yahoo"))
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


def test_the_dollar_index_formula():
    rates = {"EURUSD": 1, "USDJPY": 1, "GBPUSD": 1, "USDCAD": 1, "USDSEK": 1, "USDCHF": 1}
    rows = [[s, 1_800_000_000, r, r, 0.0] for s, r in rates.items()]
    assert prices._dollar_index(rows, ICMARKETS_CLOCK).bid == 50.143
    rows[0][2:] = [2, 2, 100.0]  # the euro doubled today
    quote = prices._dollar_index(rows, ICMARKETS_CLOCK)
    assert quote.bid == round(50.14348112 / 2**0.576, 3)
    assert quote.change_pct == pytest.approx((2**-0.576 - 1) * 100, abs=1e-3)
    assert prices._dollar_index(rows[1:], ICMARKETS_CLOCK) is None


def test_the_folders_of_both_brokers():
    def asset_class(path):
        return prices._broker_symbol("icmarkets", "X", "", path, 2).asset_class

    assert asset_class("Metals\\XAUUSD") == "metal"
    assert asset_class("Commodities\\Metals 24/7\\XAUUSD-24_7") == "metal"
    assert asset_class("Commodities\\Energies\\Energies Spot\\XBRUSD") == "energy"
    assert asset_class("Indices\\Indices Futures\\DXY_H7") == "index"
    assert asset_class("Stock CFD's\\Nasdaq\\24HR NAS\\NVDA.NAS-24") == "stock"
    assert asset_class("Crypto\\Crypto Alts\\ADAUSD") == "crypto"
    assert asset_class("Commodities\\Softs\\Coffee") == "other"
