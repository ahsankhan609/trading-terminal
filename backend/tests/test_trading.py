from datetime import UTC, date, datetime, timedelta
from importlib.resources import files

import httpx
import pytest
from conftest import TOKEN

from macro_terminal import paper
from macro_terminal.api import create_app
from macro_terminal.candles import ICMARKETS_CLOCK, Candle, utc_to_server
from macro_terminal.hours import share_hours
from macro_terminal.mt5 import Mt5RequestFailed, Mt5Unavailable
from macro_terminal.orb import (
    CURRENCIES,
    EMERGENCY,
    ORB_ASIA,
    ORB_LONDON,
    ORB_NEW_YORK,
    STEP,
    session,
)
from macro_terminal.trading import (
    Market,
    Trading,
    in_hours,
    in_session,
    is_split,
    last_close,
    trades_on,
)
from macro_terminal.yahoo import YahooRefused, YahooUnavailable

DAY = date(2026, 12, 16)
OPENS = session(DAY)[0]
BOX = [(100, 102, 98, 100)] * 6
FLAT = (101, 101.5, 100.5, 101)
UP, DOWN = (101, 103.2, 101, 103), (99, 99, 96.8, 97)
WON, LOST = (103, 108, 102.9, 107), (103, 103, 99, 100)
BACK = (103, 103, 102, 102)  # it closes beyond the entry of a buy, but above its stop


class FakeLink:
    """MetaTrader 5 with the candles that a test gives it."""

    ended = False
    connected = True

    def __init__(self):
        self.candles = {}
        self.asked = []
        self.online, self.broken = True, set()
        self.clock = None  # of the broker

    def give(self, symbol, *prices, start=OPENS, spread=0.0):
        self.candles.setdefault(symbol, {}).update(
            {start + n * STEP: (*p, 1, spread) for n, p in enumerate(prices)}
        )

    async def call(self, action, *arguments, timeout):  # noqa: ASYNC109
        self.asked.append(action)
        if action == "quotes":
            if not self.online:
                raise Mt5Unavailable("error", "MT5 has no connection to its broker.")
            return [["NVDA.NAS-24", utc_to_server(self.clock, ICMARKETS_CLOCK), 103, 103.5, 0]]
        assert action == "candles_between"
        symbol, timeframe, start, end = arguments
        assert timeframe == "5m"
        if symbol in self.broken:
            raise Mt5RequestFailed("error 4301")
        rows = [
            [utc_to_server(ts, ICMARKETS_CLOCK), *row]
            for ts, row in sorted(self.candles.get(symbol, {}).items())
        ]
        return [r for r in rows if start <= r[0] < end]


class FakeYahoo:
    """The exchange has the prices of the broker, or those that a test gives it."""

    def __init__(self, link):
        self._link = link
        self.candles_of, self.error, self.asked = {}, None, 0

    async def candles(self, symbol, timeframe, start, end):
        self.asked += 1
        if self.error:
            raise self.error
        found = self.candles_of.get(symbol, self._link.candles.get(f"{symbol}.NAS-24", {}))
        return [Candle(ts, *row) for ts, row in sorted(found.items()) if start <= ts < end]


@pytest.fixture
async def trading(database, monkeypatch):
    monkeypatch.setattr("macro_terminal.trading.ASK_FOR", 0)
    monkeypatch.setattr("macro_terminal.trading.LOADS", 0)
    found = Trading(database, link := FakeLink(), FakeYahoo(link))
    # One account that takes everything in New York, instead of the two that the app begins with.
    await database.pool.execute("DELETE FROM paper_accounts")
    await database.pool.execute(
        "INSERT INTO paper_accounts (id, name, currency, start_balance, sessions, risk, most_risk,"
        " commission, commission_buy, commission_sell, slippage, nights, created_at)"
        " OVERRIDING SYSTEM VALUE VALUES (1, 'playground', 'USD', 100000, '{new-york}', 0.0025,"
        " 0.05, 'order', 1, 1, 0, true, $1)",
        OPENS,
    )
    # Few markets are enough, and quicker.
    await database.pool.execute(
        "DELETE FROM trade_markets WHERE symbol NOT IN ('NVDA', 'GOLD', 'EURUSD', 'GBPUSD', 'AAPL')"
    )
    found._prepared = True
    rows = await database.pool.fetch(
        "SELECT id, symbol, broker_symbol, name, kind, decimals FROM trade_markets ORDER BY id"
    )
    found._markets = [Market(**r) for r in rows]
    return found


async def go_to(trading, end, monkeypatch, late=timedelta(seconds=5), broker=None):
    """As if the clock stood just after `end`."""
    trading._link.clock = broker or end + late

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return end + late

    with monkeypatch.context() as patch:
        patch.setattr("macro_terminal.trading.datetime", Clock)
        await trading.step(end)


async def rows(database, table):
    return [dict(r) for r in await database.pool.fetch(f"SELECT * FROM {table} ORDER BY id")]  # noqa: S608


NVDA = "NVDA.NAS-24"


async def test_a_signal_is_traded_and_closed(trading, database, monkeypatch):
    trading._link.give(NVDA, *BOX, UP, spread=0.5)
    await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    (signal,) = await rows(database, "signals")
    assert (signal["side"], signal["entry"], signal["late"]) == (1, 103.5, False)
    (trade,) = await rows(database, "paper_trades")
    # A quarter of a percent of 100,000 is 250, and each share risks 3.50.
    assert (trade["state"], trade["units"], trade["risked"]) == ("open", 71, 248.5)
    (note,) = await trading.notes()
    assert (note.title, note.about) == ("ORB New York: NVDA buy", "signals")

    trading._link.give(NVDA, (103, 109, 103, 109), start=OPENS + 7 * STEP, spread=0.5)
    await go_to(trading, OPENS + 8 * STEP, monkeypatch)
    (signal,) = await rows(database, "signals")
    assert (signal["result"], signal["trail"]) == (
        None,
        103.5,
    )  # 1.5R: it follows, but still far away
    trading._link.give(NVDA, (109, 109, 103, 103.5), start=OPENS + 8 * STEP, spread=0.5)
    await go_to(trading, OPENS + 9 * STEP, monkeypatch)
    (trade,) = await rows(database, "paper_trades")
    assert trade["state"] == "closed"
    assert trade["commission"] == 3  # one dollar to buy, and one to sell each half
    assert (trade["half_units"], trade["half_exit"]) == (35, 107)
    assert trade["profit"] == pytest.approx(35 * 3.5 - 3)  # the rest went back to the entry
    assert trade["balance"] == pytest.approx(100_000 + trade["profit"])
    assert await trading.notes() == []


async def test_a_half_is_closed_at_1r_and_the_rest_at_the_entry(client, trading, monkeypatch):
    database = trading._database
    await database.pool.execute("UPDATE paper_accounts SET nights = false")
    trading._link.give(NVDA, *BOX, UP)
    await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    trading._link.give(NVDA, (103, 106, 103, 105), start=OPENS + 7 * STEP)
    await go_to(trading, OPENS + 8 * STEP, monkeypatch)
    (trade,) = await rows(database, "paper_trades")
    assert (trade["state"], trade["half_units"], trade["half_profit"]) == ("open", 41, 41 * 3 - 1)
    account = (await client.get("/paper")).json()[0]
    (shown,) = (await client.get("/paper/1/trades?state=open")).json()["rows"]
    # The first half is in the balance at once. The rest, 42 shares, is worth 2 dollars each.
    assert (account["balance"], account["open_risk"]) == (100_122, 0)
    assert account["equity"] == pytest.approx(100_122 + 42 * 2 - 1)
    assert shown["profit"] == pytest.approx(122 + 42 * 2 - 1)

    trading._link.give(NVDA, (105, 105, 102, 104), start=OPENS + 8 * STEP)
    await go_to(trading, OPENS + 9 * STEP, monkeypatch)
    (trade,) = await rows(database, "paper_trades")
    assert trade["state"] == "open"  # it only touched the entry
    trading._link.give(NVDA, (104, 104, 102, 103), start=OPENS + 9 * STEP)
    await go_to(trading, OPENS + 10 * STEP, monkeypatch)
    (trade,) = await rows(database, "paper_trades")
    assert (trade["state"], trade["exit"], trade["commission"]) == ("closed", 103, 3)
    assert (trade["profit"], trade["balance"]) == (41 * 3 - 3, 100_120)
    found = (await client.get("/paper/1")).json()
    assert (found["score"]["wins"], found["score"]["halves"], found["score"]["win_rate"]) == (
        1,
        1,
        1,
    )
    assert found["account"]["win_rate"] == 1
    assert [balance for _, balance, _ in found["curve"]] == [100_000, 100_122, 100_120]
    total = (await client.get("/signals")).json()["total"]
    assert (total["buys_won"], total["buys_half"], total["r"]) == (1, 1, 0.5)
    for wanted, count in (("won", 1), ("half", 1), ("win", 0), ("loss", 0)):
        assert (await client.get(f"/signals?result={wanted}")).json()["count"] == count


async def test_a_corrected_candle_takes_the_half_back(trading, database, monkeypatch):
    trading._link.give(NVDA, *BOX, UP, (103, 106, 103, 105))
    await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    await go_to(trading, OPENS + 8 * STEP, monkeypatch)
    assert (await rows(database, "paper_trades"))[0]["half_units"] == 41
    trading._link.give(NVDA, (103, 105, 103, 105), LOST, start=OPENS + 7 * STEP)
    await go_to(trading, OPENS + 9 * STEP, monkeypatch)
    (trade,) = await rows(database, "paper_trades")
    assert (trade["half_units"], trade["profit"]) == (None, -83 * 3 - 2)
    assert trade["balance"] == 100_000 - 83 * 3 - 2


async def test_a_trade_that_cannot_be_halved_is_skipped(trading, database, monkeypatch):
    await database.pool.execute("UPDATE paper_accounts SET risk = 0.00004")  # 4 dollars: 1 share
    trading._link.give(NVDA, *BOX, UP)
    await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    (trade,) = await rows(database, "paper_trades")
    assert (trade["state"], "half" in trade["reason"]) == ("skipped", True)


async def test_only_the_rest_costs_nights_after_the_half(trading, database, monkeypatch):
    trading._link.give("XAUUSD", *BOX, UP)
    await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    first, second = OPENS + timedelta(days=1), OPENS + timedelta(days=2)
    trading._link.give("XAUUSD", (103, 106, 103, 105), start=first)
    trading._link.give("XAUUSD", (105, 105, 102, 103), start=second)
    await go_to(trading, second + 7 * STEP, monkeypatch)
    (trade,) = await rows(database, "paper_trades")
    assert trade["nights"] == pytest.approx((83 + 42) * 103 * 0.00014719)
    assert trade["profit"] == pytest.approx(41 * 3 - 3 - trade["nights"])


async def test_the_new_rule_is_used_for_older_trades_too(trading, database, monkeypatch):
    trading._link.give(NVDA, *BOX, UP, (103, 106, 103, 105), (105, 105, 102, 103))
    for n in (7, 8, 9):
        await go_to(trading, OPENS + n * STEP, monkeypatch)
    after = await rows(database, "signals"), await rows(database, "paper_trades")
    # What the migration does to them.
    text = (files("macro_terminal") / "migrations/0053_shares_close_with_their_day.sql").read_text(
        "utf-8"
    )
    again = text[text.index("DELETE FROM") :]
    await database.pool.execute(again)
    assert (await rows(database, "signals"))[0]["result"] is None
    await trading.evaluate(OPENS + 10 * STEP)
    now = await rows(database, "signals"), await rows(database, "paper_trades")
    assert now[0] == after[0]
    assert [t | {"id": 0} for t in now[1]] == [t | {"id": 0} for t in after[1]]


async def test_an_emergency_exit_is_stored_with_its_reason(client, trading, database, monkeypatch):
    """A touch of 1.5R against the trade is enough, and the candle closed above the stop."""
    trading._link.give(NVDA, *BOX, UP)
    await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    (signal,) = await rows(database, "signals")
    assert signal["emergency"] == signal["entry"] - EMERGENCY * (103 - 100)
    assert signal["ended_by"] is None
    trading._link.give(NVDA, (103, 103, 98.4, 102), start=OPENS + 7 * STEP)
    await go_to(trading, OPENS + 8 * STEP, monkeypatch)
    row = (await client.get(f"/signals/{signal['id']}")).json()["row"]
    assert (row["result"], row["ended_by"], row["r"]) == ("loss", "emergency", -1.5)
    assert row["exit"] == row["emergency"] == 98.5


async def test_a_doubted_trade_can_be_reviewed(client, trading, database, monkeypatch):
    """It closed a hair above the stop, went on and won."""
    path = (103, 103, 99.9, 100.05), (100, 108, 100, 107), (107, 107, 103, 103)
    trading._link.give(NVDA, *BOX, UP, *path)
    await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    assert (await client.get("/strategies/orb/doubts")).json()["doubted"] == 0
    await go_to(trading, OPENS + 10 * STEP, monkeypatch)

    async def ask(**filters):
        return (await client.get("/strategies/orb/doubts", params=filters)).json()

    page = await ask(state="open")
    (trade,) = page["rows"]
    assert (trade["symbol"], trade["doubts"], trade["verdict"]) == ("NVDA", ["hair"], None)
    assert (page["trades"], page["doubted"], page["kinds"]) == (1, 1, {"hair": 1})
    assert (await ask(doubt="hole"))["rows"] == (await ask(source="backtest"))["rows"] == []

    wanted = {name: trade[name] for name in ("symbol", "session", "at")} | {"source": "live"}
    put = "/strategies/orb/reviews"
    judged = wanted | {"verdict": "wrong", "note": " It has to stop here. "}
    assert (await client.put(put, json=judged)).status_code == 204
    assert (await ask(state="open"))["rows"] == []
    (trade,) = (await ask(state="wrong"))["rows"]
    assert trade["note"] == "It has to stop here."
    opened = (await client.get(f"/signals/{trade['id']}")).json()
    assert opened["review"] == {"verdict": "wrong", "note": trade["note"], "changed": False}

    # A new rule gives another result: it has to be looked at again, and the note is still there.
    await database.pool.execute("UPDATE signals SET r = r - 1, doubts = '{}'")
    (trade,) = (await ask(state="open"))["rows"]
    assert (trade["changed"], trade["verdict"], trade["note"]) == (
        True,
        None,
        judged["note"].strip(),
    )
    assert not trade["reopened"]

    # A new rule keeps it open: it is not to be checked now, but the review is not lost.
    await database.pool.execute(
        "UPDATE signals SET closed_at = NULL, exit = NULL, result = NULL, r = NULL,"
        " ended_by = NULL, doubts = NULL"
    )
    for state in ("open", "right", "wrong"):
        assert (await ask(state=state))["rows"] == []
    for state in ("", "reopened"):
        page = await ask(state=state)
        assert (page["count"], page["doubted"], page["reopened"], page["wrong"]) == (1, 0, 1, 0)
        (trade,) = page["rows"]
        assert (trade["reopened"], trade["judged"], trade["verdict"]) == (True, "wrong", None)
        assert (trade["note"], trade["r"]) == (judged["note"].strip(), None)
    assert (await client.put(put, json=judged)).status_code == 404  # only when it ended
    await database.pool.execute(
        "UPDATE signals SET closed_at = at, exit = entry, result = 'half', r = 0.5,"
        " ended_by = 'session', doubts = '{}'"
    )
    (trade,) = (await ask(state="open"))["rows"]
    assert (trade["changed"], trade["reopened"]) == (True, False)

    assert (await client.put(put, json=wanted | {"verdict": None})).status_code == 204
    assert (await ask())["rows"] == []
    for bad, status in (({"symbol": "NONE"}, 404), ({"verdict": "maybe"}, 422), ({"at": "x"}, 422)):
        assert (await client.put(put, json=judged | bad)).status_code == status


async def test_nothing_is_done_twice(trading, database, monkeypatch):
    trading._link.give(NVDA, *BOX, UP)
    for _ in range(3):
        await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    assert len(await rows(database, "signals")) == len(await rows(database, "paper_trades")) == 1
    assert trading.version == 1


async def test_after_a_break_signals_are_missed_and_open_trades_go_on(
    trading, database, monkeypatch
):
    trading._link.give(NVDA, *BOX, UP)
    await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    # The laptop sleeps. Meanwhile Nvidia is stopped, and gold gives a signal and wins.
    trading._link.give(NVDA, FLAT, LOST, start=OPENS + 7 * STEP)
    trading._link.give("XAUUSD", *BOX, UP, WON, BACK)
    await go_to(trading, OPENS + 20 * STEP, monkeypatch)
    nvidia, gold = await rows(database, "paper_trades")
    assert (nvidia["state"], nvidia["closed_at"]) == ("closed", OPENS + 9 * STEP)
    assert nvidia["profit"] == pytest.approx(-83 * 3 - 2)
    assert (gold["state"], gold["profit"]) == ("missed", None)
    assert [s["result"] for s in await rows(database, "signals")] == ["loss", "win"]


async def test_a_candle_that_comes_later_is_still_read(trading, database, monkeypatch):
    trading._link.give(NVDA, *BOX)
    await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    trading._link.give(NVDA, UP, start=OPENS + 6 * STEP)
    await go_to(trading, OPENS + 7 * STEP, monkeypatch, late=timedelta(seconds=40))
    (signal,) = await rows(database, "signals")
    assert not signal["late"]


async def test_a_candle_is_only_stored_when_the_broker_is_past_its_end(
    trading, database, monkeypatch
):
    trading._link.give(NVDA, *BOX, UP)
    # The clock of this computer is ahead: for the broker, the candle is not finished.
    end = OPENS + 7 * STEP
    await go_to(trading, end, monkeypatch, broker=end - timedelta(seconds=20))
    assert await rows(database, "signals") == []
    trading._link.give(NVDA, FLAT, start=OPENS + 6 * STEP)  # it ends inside the box after all
    await go_to(trading, end, monkeypatch)
    assert await rows(database, "signals") == []
    trading._link.online = False
    with pytest.raises(Mt5Unavailable):
        await go_to(trading, end + STEP, monkeypatch)


async def test_one_broken_symbol_does_not_stop_the_others(trading, database, monkeypatch):
    trading._link.give(NVDA, *BOX, UP)
    trading._link.broken = {"XAUUSD"}
    await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    assert len(await rows(database, "signals")) == 1
    assert (trading.ok, trading.message) == (True, "IC Markets gives no prices for GOLD.")


async def test_a_hole_that_is_filled_later_can_still_stop_a_trade(trading, database, monkeypatch):
    trading._link.give(NVDA, *BOX, UP)
    await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    trading._link.give(NVDA, UP, start=OPENS + 9 * STEP)  # the one before it is missing
    await go_to(trading, OPENS + 10 * STEP, monkeypatch)
    assert (await rows(database, "paper_trades"))[0]["state"] == "open"
    trading._link.give(NVDA, (103, 103, 99, 100), start=OPENS + 8 * STEP)
    await go_to(trading, OPENS + 11 * STEP, monkeypatch)
    trade, _ = await rows(database, "paper_trades")  # it also closed inside the box: a new entry
    assert (trade["state"], trade["closed_at"]) == ("closed", OPENS + 9 * STEP)


async def test_the_limit_for_all_open_trades(trading, database, monkeypatch):
    await database.pool.execute("UPDATE paper_accounts SET most_risk = 0.004")
    trading._link.give(NVDA, *BOX, UP)
    trading._link.give("AAPL.NAS-24", *BOX, UP)
    await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    trades = await rows(database, "paper_trades")
    assert [t["state"] for t in trades] == ["open", "skipped"]
    assert "0.4%" in trades[1]["reason"]
    # The stop of the one that is open goes to its entry, so there is room again.
    more = [(103, 106, 103, 105)]
    trading._link.give("AAPL.NAS-24", *more, start=OPENS + 7 * STEP)
    trading._link.give(NVDA, FLAT, UP, start=OPENS + 7 * STEP)
    await go_to(trading, OPENS + 9 * STEP, monkeypatch)
    assert [t["state"] for t in await rows(database, "paper_trades")] == ["open", "skipped", "open"]


async def test_a_skipped_signal_is_marked_and_counted(client, trading, monkeypatch):
    await trading._database.pool.execute("UPDATE paper_accounts SET most_risk = 0.004")
    trading._link.give(NVDA, *BOX, UP, LOST)
    trading._link.give("AAPL.NAS-24", *BOX, UP, WON, BACK)
    for n in range(7, 10):
        await go_to(trading, OPENS + n * STEP, monkeypatch)
    page = (await client.get("/signals")).json()
    skipped = {r["symbol"]: r["skipped"] for r in page["rows"]}
    (left,) = (await client.get("/paper/1/trades?state=left")).json()["rows"]
    traded = ({"NVDA", "AAPL"} - {left["symbol"]}).pop()
    assert skipped == {
        left["symbol"]: "playground: All open trades may risk 0.4% together.",
        traded: None,
    }
    # Both count, although only one was traded.
    assert (page["total"]["buys_won"], page["total"]["buys_lost"]) == (1, 1)
    (row,) = (await client.get("/signals?result=skipped")).json()["rows"]
    assert row["symbol"] == left["symbol"]
    won = row["result"] == "win"
    assert page["skipped"] == {"signals": 1, "won": won, "lost": not won, "r": row["r"]}
    opened = (await client.get(f"/signals/{row['id']}")).json()
    assert opened["row"]["skipped"] == row["skipped"]


async def test_the_dashboard_counts_what_the_list_counts(client, trading, monkeypatch):
    trading._link.give(NVDA, *BOX, UP, FLAT, DOWN, WON, LOST)
    trading._link.give("XAUUSD", *BOX, UP, LOST)
    for n in range(7, 12):
        await go_to(trading, OPENS + n * STEP, monkeypatch)
    page = (await client.get("/signals")).json()
    found = (await client.get("/strategies/orb/results")).json()
    assert found["total"]["signals"] == page["count"] > 1
    assert found["total"]["r"] == pytest.approx(page["total"]["r"])
    for asked, count in (
        ("side=sell", 1),
        ("kind=other", 1),
        ("kind=fx", 0),
        ("session=asia", 0),
        ("days=3650", 3),
    ):
        got = (await client.get(f"/strategies/orb/results?{asked}")).json()
        assert got["total"]["signals"] == count, asked
    assert (await client.get("/strategies/orb/results?side=x")).status_code == 422


async def test_the_dashboard_of_older_prices(client):
    whole = (await client.get("/strategies/orb/backtest")).json()
    parts = [
        (await client.get(f"/strategies/orb/backtest?kind={kind}")).json()
        for kind in ("share", "fx", "other")
    ]
    assert whole["total"]["signals"] == sum(p["total"]["signals"] for p in parts) > 100_000
    assert {i["name"] for i in parts[1]["instruments"]} == set(CURRENCIES)
    old, new = [
        (await client.get(f"/strategies/orb/backtest?kind=fx&period={period}")).json()
        for period in ("old", "new")
    ]
    assert old["since"] < "2013" and new["since"] >= "2025-09-01"
    assert old["total"]["signals"] + new["total"]["signals"] == parts[1]["total"]["signals"]
    # The same trades as in the table of instruments.
    tested = (await client.get("/strategies/orb")).json()["sessions"]["london"]["backtest"]
    found = (await client.get("/strategies/orb/backtest?kind=fx&session=london&side=buy")).json()
    assert found["total"]["wins"] + found["total"]["halves"] == sum(
        tested[symbol]["buy"]["wins"] for symbol in CURRENCIES
    )
    assert (await client.get("/strategies/orb/backtest?kind=x")).status_code == 422


async def test_results_of_older_rules_are_replaced(client, database):
    first = (await client.get("/strategies/orb/backtest")).json()
    pool = database.pool
    await pool.execute("UPDATE backtests SET rules = 'older'")
    await pool.execute("UPDATE backtest_results SET results = '{}'")
    await pool.execute(
        "INSERT INTO backtest_trades SELECT 'orb', id, 'asia', '2026-01-05', 1, 1, now(), 1, 1,"
        " now(), 1, NULL, NULL, NULL, 'loss', -1, 0.1, 'icmarkets' FROM trade_markets LIMIT 1"
    )
    assert (await client.get("/strategies/orb/backtest")).json() == first
    assert await pool.fetchval("SELECT count(*) FROM backtest_trades") == 0
    assert await pool.fetchval("SELECT count(*) FROM backtests") == 1


async def test_the_text_of_the_strategy_shows_its_last_change(client, database):
    found = (await client.get("/strategies/orb")).json()
    assert datetime.fromisoformat(found["changed_at"]).utcoffset() == timedelta(0)
    # A new rule needs a version of its own, or its results would replace those of the last one.
    assert found["versions"][0]["decided_at"] == found["changed_at"]
    sections = list(dict.fromkeys(line["section"] for line in found["lines"]))
    assert sections[:3] == ["The idea", "Not proven", "The box"]
    fresh = [line["text"] for line in found["lines"] if line["fresh"] and not line["removed"]]
    gone = [line["text"] for line in found["lines"] if line["removed"]]
    assert (len(fresh), len(gone)) == (4, 4)
    assert any(text.startswith("The end of a session is no exit by itself") for text in fresh)
    assert any("never kept" in text for text in gone)

    # The next change marks only its own lines, and those of the last one are like all others.
    await database.pool.execute("UPDATE strategies SET changed_at = '2027-02-01Z'")
    await database.pool.execute(
        "INSERT INTO strategy_lines (strategy, section, position, text, added_at)"
        " VALUES ('orb', 'Exit', 999, 'Something new.', '2027-02-01Z')"
    )
    lines = (await client.get("/strategies/orb")).json()["lines"]
    assert [line["text"] for line in lines if line["fresh"]] == ["Something new."]
    assert not any(line["removed"] for line in lines)


async def test_a_new_instrument_begins_with_the_first_signal(trading, database, monkeypatch):
    apple = trading._markets.pop(
        next(n for n, m in enumerate(trading._markets) if m.symbol == "AAPL")
    )
    trading._link.give(NVDA, *BOX, UP)
    await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    # Two days later Apple is added, which had a signal on the first day too.
    trading._link.give(apple.broker_symbol, *BOX, UP, WON, BACK)
    trading._markets.append(apple)
    await go_to(trading, OPENS + timedelta(days=2), monkeypatch)
    _, late = await rows(database, "signals")
    assert (late["market_id"], late["day"], late["late"]) == (apple.id, DAY, True)
    assert late["result"] == "win"
    assert (await rows(database, "paper_trades"))[1]["state"] == "missed"


async def test_a_symbol_that_the_broker_dropped_does_not_load_everything_again(
    trading, monkeypatch
):
    loads = []

    async def load(*_):
        loads.append(1)

    monkeypatch.setattr(trading, "_load", load)
    trading._missing = {"AAPL.NAS-24"}
    for m in trading._markets:
        if m.symbol != "AAPL":
            trading._link.give(m.broker_symbol, *[FLAT] * 9)
    for n in (7, 8, 9):
        await go_to(trading, OPENS + n * STEP, monkeypatch)
    assert len(loads) == 1  # only at the start


async def test_the_shares_of_the_nasdaq_100(client, database):
    fresh = await database.pool.fetch("SELECT symbol FROM trade_markets WHERE kind = 'share'")
    assert len(fresh) == 2  # the fixture keeps only a few
    text = (files("macro_terminal") / "migrations/0043_nasdaq_100_shares.sql").read_text("utf-8")
    await database.pool.execute(text[: text.index("CREATE INDEX")])
    markets = (await client.get("/strategies/orb")).json()["markets"]
    shares = [m["symbol"] for m in markets if m["kind"] == "share"]
    assert len(shares) == 88
    assert shares == sorted(shares)  # the new ones are not at the end


async def test_an_account_in_euro(trading, database, monkeypatch):
    await database.pool.execute("UPDATE paper_accounts SET currency = 'EUR', nights = false")
    trading._link.give("EURUSD", *[(1.25, 1.25, 1.25, 1.25)] * 7)
    trading._link.give("EURUSD", (1.6, 1.6, 1.6, 1.6), start=OPENS + 7 * STEP)
    trading._link.give(NVDA, *BOX, UP, LOST)
    await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    (trade,) = await rows(database, "paper_trades")
    assert (trade["rate"], trade["units"]) == (0.8, 104)  # 250 / (3 * 0.8)
    await go_to(trading, OPENS + 8 * STEP, monkeypatch)
    (trade,) = await rows(database, "paper_trades")
    assert trade["profit"] == pytest.approx(-104 * 3 / 1.6 - 2)


async def _only_yen(trading, database):
    """EURUSD as if it was priced in yen, and the pair that says what a yen is worth."""
    await database.pool.execute(
        "UPDATE trade_markets SET quote = 'JPY' WHERE symbol = 'EURUSD';"
        " UPDATE trade_markets SET symbol = 'USDJPY', broker_symbol = 'USDJPY', quote = 'JPY'"
        " WHERE symbol = 'GBPUSD'; UPDATE paper_accounts SET nights = false"
    )
    rows = await database.pool.fetch(
        "SELECT id, symbol, broker_symbol, name, kind, decimals FROM trade_markets ORDER BY id"
    )
    trading._markets = [Market(**r) for r in rows]


async def test_a_pair_in_yen_is_counted_in_dollars(trading, database, monkeypatch):
    await _only_yen(trading, database)
    trading._link.give("USDJPY", *[(0.01, 0.01, 0.01, 0.01)] * 7)  # a yen is 100 dollars
    trading._link.give("USDJPY", (0.02, 0.02, 0.02, 0.02), start=OPENS + 7 * STEP)
    await database.pool.execute("UPDATE trade_markets SET unit_step = 0.01")
    trading._link.give("EURUSD", *BOX, UP, LOST, spread=0.5)
    await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    trade = next(t for t in await rows(database, "paper_trades") if t["rate"] == 100)
    # 250 dollars, and each unit risks 3.5 yen.
    assert (trade["units"], trade["risked"]) == (0.71, pytest.approx(248.5))
    await go_to(trading, OPENS + 8 * STEP, monkeypatch)
    trade = next(t for t in await rows(database, "paper_trades") if t["id"] == trade["id"])
    assert trade["profit"] == pytest.approx(-0.71 * 3.5 * 50 - 2)  # a yen is 50 dollars now


async def test_a_yen_pair_without_a_rate_is_skipped(trading, database, monkeypatch):
    await _only_yen(trading, database)
    trading._link.give("EURUSD", *BOX, UP, spread=0.5)
    await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    (trade,) = await rows(database, "paper_trades")
    assert (trade["state"], trade["reason"]) == (
        "skipped",
        "There was no exchange rate from JPY to USD.",
    )


async def test_a_missing_spread_of_a_currency_is_the_usual_one(trading, database, monkeypatch):
    await database.pool.execute("UPDATE trade_markets SET usual_spread = 0.25 WHERE kind = 'fx'")
    trading._link.give("EURUSD", *BOX[:5], spread=2.0)  # as wide as at night
    trading._link.give("EURUSD", BOX[5], UP, start=OPENS + 5 * STEP, spread=None)
    await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    (signal,) = await rows(database, "signals")
    assert (signal["entry"], signal["spread"]) == (103.25, 0.25)


async def test_a_share_without_an_exit_is_kept_over_the_night(trading, database, monkeypatch):
    """The end of the day is no exit. As FANG on 30 December, it can open beyond every stop."""
    trading._link.give(NVDA, *BOX, DOWN, *[(97, 97.5, 96.5, 97)] * 71)
    for n in (7, 78):
        await go_to(trading, OPENS + n * STEP, monkeypatch)
    (signal,) = await rows(database, "signals")
    assert (signal["result"], signal["moved_at"]) == (None, None)
    morning = OPENS + timedelta(days=1)
    quiet = [(110, 111, 109, 110)] * 6
    trading._link.give(NVDA, *quiet, start=morning)
    await go_to(trading, morning + 7 * STEP, monkeypatch)
    signal = (await rows(database, "signals"))[0]
    assert (signal["ended_by"], signal["result"]) == ("emergency", "loss")
    assert (signal["exit"], signal["closed_at"]) == (110, morning + STEP)
    assert signal["r"] == pytest.approx(-13 / 3)
    (trade,) = await rows(database, "paper_trades")
    assert trade["state"] == "closed"
    assert trade["nights"] < 0  # the cost of that night


async def test_a_share_that_opens_in_profit_is_followed_and_closed_that_day(
    trading, database, monkeypatch
):
    trading._link.give(NVDA, *BOX, DOWN, *[(97, 97.5, 96.5, 97)] * 71)
    await go_to(trading, OPENS + 78 * STEP, monkeypatch)
    morning = OPENS + timedelta(days=1)
    trading._link.give(NVDA, *[(90, 90.5, 89.5, 90)] * 77, start=morning)
    await go_to(trading, morning + 40 * STEP, monkeypatch)
    signal = (await rows(database, "signals"))[0]
    # A half is sold at the opening, which is better than 1R, and the stop follows the rest.
    assert (signal["half"], signal["moved_at"], signal["ran_at"]) == (
        90,
        morning + STEP,
        morning + STEP,
    )
    assert signal["result"] is None
    trading._link.give(NVDA, (90, 90.5, 88.9, 89), start=morning + 77 * STEP)
    await go_to(trading, morning + 78 * STEP, monkeypatch)
    signal = (await rows(database, "signals"))[0]
    assert (signal["ended_by"], signal["result"], signal["exit"]) == ("session", "win", 89)
    assert signal["closed_at"] == morning + 78 * STEP


async def test_a_share_with_a_half_closed_ends_with_its_day(client, trading, database, monkeypatch):
    """Also when the app looks again only after the candle that closed the half."""
    trading._link.give(NVDA, *BOX, UP, (103, 106.5, 103, 106), *[(106, 106.4, 105.8, 106)] * 70)
    for n in (7, 8, 30, 78):
        await go_to(trading, OPENS + n * STEP, monkeypatch)
    (signal,) = await rows(database, "signals")
    assert (signal["ended_by"], signal["closed_at"]) == ("session", OPENS + 78 * STEP)
    assert (signal["result"], signal["exit"], signal["half"]) == ("half", 106, 106)
    (trade,) = await rows(database, "paper_trades")
    assert (trade["state"], trade["nights"]) == ("closed", 0)
    assert (await client.get(f"/signals/{signal['id']}")).json()["row"]["ended_by"] == "session"


async def test_a_half_closed_share_without_its_last_candles(trading, database, monkeypatch):
    """Its last known price of the day counts, and never one of the next day."""
    trading._link.give(NVDA, *BOX, UP, (103, 106.5, 102.9, 106.2))
    await go_to(trading, OPENS + 8 * STEP, monkeypatch)
    morning = OPENS + timedelta(days=1)
    trading._link.give(NVDA, (80, 120, 80, 120), start=morning)
    await go_to(trading, morning + 7 * STEP, monkeypatch)
    signal = (await rows(database, "signals"))[0]
    assert (signal["result"], signal["exit"], signal["ended_by"]) == ("half", 106.2, "session")
    assert signal["closed_at"] == OPENS + 78 * STEP


async def test_no_share_is_bought_when_a_short_day_ends(trading, database, monkeypatch):
    opens, closes = share_hours(date(2026, 12, 24))
    trading._link.give(NVDA, *BOX, *[FLAT] * 35, UP, start=opens)
    await go_to(trading, closes, monkeypatch)
    assert await rows(database, "signals") == []


async def test_a_quote_of_the_night_does_not_count_for_a_share(trading, database, monkeypatch):
    trading._link.give(NVDA, *BOX, UP)
    await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    night = OPENS + timedelta(hours=7)
    trading._link.give(NVDA, (90, 90, 90, 90), start=night, spread=20)
    await go_to(trading, night + STEP, monkeypatch)
    (trade,) = await rows(database, "paper_trades")
    assert trade["state"] == "open"  # its last candle is not there yet
    assert trading.prices == {}  # nor does it change what the account is worth
    assert await database.pool.fetchval("SELECT max(ts) FROM trade_candles") == OPENS + 6 * STEP


async def test_a_trade_goes_on_the_next_day_and_the_nights_cost(trading, database, monkeypatch):
    trading._link.give("XAUUSD", *BOX, UP)
    await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    morning = OPENS + timedelta(days=1)
    trading._link.give("XAUUSD", LOST, start=morning)
    await go_to(trading, morning + 7 * STEP, monkeypatch)
    (trade,) = await rows(database, "paper_trades")
    assert trade["closed_at"] == morning + STEP
    assert trade["nights"] == pytest.approx(83 * 103 * 0.00014719)
    assert trade["profit"] == pytest.approx(-83 * 3 - 2 - trade["nights"])


async def test_a_target_on_the_next_day_is_followed_until_its_end(trading, database, monkeypatch):
    trading._link.give("XAUUSD", *BOX, UP, *[(103, 103.5, 102.5, 103)] * 71)
    await go_to(trading, OPENS + 78 * STEP, monkeypatch)
    morning = OPENS + timedelta(days=1)
    trading._link.give(
        "XAUUSD", *[(103, 103.5, 102.5, 103)] * 7, (103, 108, 103, 107.9), start=morning
    )
    await go_to(trading, morning + 8 * STEP, monkeypatch)
    signal = (await rows(database, "signals"))[0]
    assert (signal["ran_at"], signal["result"]) == (morning + 8 * STEP, None)
    trading._link.give("XAUUSD", *[(108, 112, 107.9, 112)] * 70, start=morning + 8 * STEP)
    await go_to(trading, morning + 78 * STEP, monkeypatch)
    signal = (await rows(database, "signals"))[0]
    assert (signal["closed_at"], signal["exit"]) == (morning + 78 * STEP, 112)
    assert (signal["result"], signal["r"]) == ("win", 2)


async def test_the_split_of_a_share_is_no_loss(trading, database, monkeypatch):
    trading._link.give(NVDA, *BOX, UP)
    await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    morning = OPENS + timedelta(days=1)
    trading._link.give(NVDA, (10.3, 10.4, 10.2, 10.3), start=morning)
    await go_to(trading, morning + 7 * STEP, monkeypatch)  # its opening is final then
    (trade,) = await rows(database, "paper_trades")
    assert (trade["state"], trade["profit"]) == ("closed", 0)
    assert is_split(100, 25.2)
    assert is_split(10, 100)
    assert not is_split(100, 60)


async def test_shares_rest_at_night_and_are_read_again_in_the_morning(trading, monkeypatch):
    trading._link.give(NVDA, *BOX, UP)
    trading._link.give("AAPL.NAS-24", *BOX)
    closes = OPENS + timedelta(hours=6.5)
    for symbol in ("XAUUSD", "EURUSD", "GBPUSD"):
        trading._link.give(symbol, *[(1, 1, 1, 1)] * 100)
    await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    await go_to(trading, closes, monkeypatch)
    await go_to(trading, closes + timedelta(minutes=35), monkeypatch)
    trading._link.asked.clear()
    await go_to(trading, closes + timedelta(minutes=40), monkeypatch)
    assert trading._link.asked.count("candles_between") == 3  # gold and the currencies
    trading._link.asked.clear()
    await go_to(trading, OPENS + timedelta(days=1) + STEP, monkeypatch)
    assert trading._link.asked.count("candles_between") >= 5


async def test_a_short_day_ends_at_one(trading, database, monkeypatch):
    day = date(2026, 12, 24)
    opens, closes = share_hours(day)
    assert closes - opens == timedelta(hours=3.5)
    run = (103, 109, 103, 109)
    trading._link.give(NVDA, *BOX, UP, run, start=opens)
    trading._link.give(NVDA, (109, 110, 109, 110), (80, 80, 80, 80), start=closes - STEP)
    await go_to(trading, closes + STEP, monkeypatch)
    (signal,) = await rows(database, "signals")
    assert (signal["result"], signal["closed_at"], signal["exit"]) == ("win", closes, 110)


def test_the_hours_of_shares():
    assert share_hours(date(2026, 12, 25)) is None
    assert not in_hours(OPENS - STEP)
    assert in_hours(OPENS)
    assert not in_hours(OPENS + timedelta(hours=6.5))
    assert last_close(OPENS + STEP) == OPENS + STEP
    # Before the opening on Monday, it is the close of Friday.
    monday = share_hours(date(2026, 12, 21))[0]
    assert last_close(monday) == share_hours(date(2026, 12, 18))[1]
    assert share_hours(date(2026, 11, 27))[1].hour == 18
    assert share_hours(date(2026, 7, 2))[1].hour == 20  # the 3rd is the holiday itself


def test_days_without_trading():
    assert trades_on(DAY)
    assert not trades_on(date(2026, 12, 25))
    assert not trades_on(date(2026, 12, 19))


@pytest.mark.parametrize(
    ("kind", "buy", "expected"), [("order", 1, 1), ("unit", 0.02, 1), ("percent", 0.1, 4)]
)
def test_commissions(kind, buy, expected):
    costs = paper.Costs(kind, buy, 9, 0, False)
    assert paper.order_cost(costs, 1, 50, 100, 0.8) == pytest.approx(expected)


def test_nights_and_sizes():
    late = datetime(2026, 12, 16, 21, 55, tzinfo=UTC)  # 16:55 in New York
    assert paper.nights_between(late, late + timedelta(minutes=10)) == 1
    assert paper.nights_between(late - timedelta(hours=5), late) == 0
    assert paper.size(250, 3, 1) == 83
    assert paper.size(250, 0.5, 100) == 500  # not 400, by a rounding error
    assert paper.size(1, 3, 1) == 0


def test_slippage_is_always_worse():
    costs = paper.Costs("order", 0, 0, 0.5, False)
    assert (paper.filled(10, 1, 0.2, costs), paper.filled(10, -1, 0.2, costs)) == (10.1, 9.9)


def test_the_deepest_fall():
    at = OPENS
    points = [(at, 0, e) for e in (100, 120, 90, 130, 104)]
    assert paper.drawdown(points) == (30, 0.25)


# ------------------------------------------------------------------ what the screens ask for
@pytest.fixture
async def client(db_config, trading):
    app = create_app(db_config)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://api", headers={"X-MT-Token": TOKEN}
        ) as c:
            for _ in range(200):
                if (await c.get("/health")).json()["state"] == "connected":
                    break
            yield c


NEW = {
    "name": "Second",
    "currency": "GBP",
    "start_balance": 5000,
    "sessions": ["new-york"],
    "risk": 0.01,
    "most_risk": 0.1,
    "commission": "percent",
    "commission_buy": 0.1,
    "commission_sell": 0.2,
    "slippage": 0.5,
    "nights": True,
}

DOLLARS = {"currency": "USD", "start_balance": 100_000}


async def test_accounts_are_made_changed_and_deleted(client):
    (first,) = (await client.get("/paper")).json()
    assert (first["name"], first["balance"], first["risk"]) == ("playground", 100_000, 0.0025)
    id = (await client.post("/paper", json=NEW)).json()["id"]
    assert (await client.post("/paper", json=NEW)).status_code == 409
    assert (await client.put(f"/paper/{id}", json=NEW | {"risk": 0.02})).status_code == 200
    assert (await client.get(f"/paper/{id}")).json()["account"]["risk"] == 0.02
    for wrong in (
        {"currency": "XXX"},
        {"risk": 0.5},
        {"sessions": []},
        {"sessions": ["sydney"]},
        {"start_balance": -1},
        {"name": "  "},
        {"commission_buy": -1},
    ):
        assert (await client.post("/paper", json=NEW | {"name": "x"} | wrong)).status_code == 422
    assert (await client.delete(f"/paper/{id}")).status_code == 200
    assert (await client.get(f"/paper/{id}")).status_code == 404
    assert (await client.delete(f"/paper/{id}")).status_code == 404


async def test_only_the_name_of_an_account_that_traded_can_be_changed(client, trading, monkeypatch):
    trading._link.give(NVDA, *BOX, UP)
    await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    old = (await client.get("/paper")).json()[0]
    wanted = {k: old[k] for k in NEW}
    assert old["fixed"]
    assert (await client.put("/paper/1", json=wanted | {"name": "Mine"})).status_code == 200
    assert (await client.put("/paper/1", json=wanted | {"risk": 0.01})).status_code == 409
    assert (await client.get("/paper")).json()[0]["name"] == "Mine"


async def test_the_pages_agree_with_each_other(client, trading, monkeypatch):
    trading._link.give(NVDA, *BOX, UP, FLAT, UP, WON, BACK, spread=0.1)
    trading._link.give("AAPL.NAS-24", *BOX, DOWN, LOST)
    trading._link.give("XAUUSD", *BOX, UP, FLAT)
    for n in range(7, 12):
        await go_to(trading, OPENS + n * STEP, monkeypatch)
    page = (await client.get("/signals")).json()
    assert page["count"] == len(page["rows"]) == 4
    assert [r["at"] for r in page["rows"]] == sorted((r["at"] for r in page["rows"]), reverse=True)
    total = page["total"]
    assert (total["buys"], total["buys_won"], total["sells"], total["sells_lost"]) == (3, 2, 1, 1)
    assert (await client.get("/signals?result=open")).json()["count"] == 1
    assert (await client.get("/signals?symbol=NVDA&side=buy")).json()["count"] == 2

    opened = (await client.get(f"/signals/{page['rows'][0]['id']}")).json()
    assert opened["taken"][0]["name"] == "playground"
    assert len(opened["candles"]) >= 8
    assert (await client.get("/signals/999")).status_code == 404

    found = (await client.get("/paper/1")).json()
    account, score = found["account"], found["score"]
    assert (score["trades"], score["wins"], score["losses"]) == (3, 2, 1)
    assert score["win_rate"] == pytest.approx(2 / 3)
    assert account["balance"] == pytest.approx(100_000 + score["profit"])
    assert sum(g["profit"] for g in found["markets"]) == pytest.approx(score["profit"])
    assert sum(g["trades"] for g in found["hours"]) == 3
    assert sum(m["profit"] for m in found["months"]) == pytest.approx(score["profit"])
    assert found["curve"][-1][1] == pytest.approx(account["balance"])
    closed = (await client.get("/paper/1/trades")).json()
    assert closed["count"] == 3
    (open_trade,) = (await client.get("/paper/1/trades?state=open")).json()["rows"]
    assert account["equity"] == pytest.approx(account["balance"] + open_trade["profit"])

    strategy = (await client.get("/strategies/orb")).json()
    america = strategy["sessions"]["new-york"]
    assert {m["symbol"] for m in strategy["markets"]} <= america["backtest"].keys()
    assert america["total"] == page["total"] | {"session": ""}


async def test_an_account_trades_only_the_chosen_instruments(client, trading, monkeypatch):
    gold = NEW | {"name": "Gold", "markets": ["GOLD", "GOLD"]}
    id = (await client.post("/paper", json=gold)).json()["id"]
    await trading._database.pool.execute("UPDATE paper_accounts SET created_at = $1", OPENS)
    for symbol in (NVDA, "XAUUSD", "AAPL.NAS-24"):
        trading._link.give(symbol, *BOX, UP)
    trading._link.give("GBPUSD", *[(1.25, 1.25, 1.25, 1.25)] * 7)
    await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    accounts = (await client.get("/paper")).json()
    found = {a["name"]: (a["markets"], a["open_trades"]) for a in accounts}
    assert found == {"playground": ([], 3), "Gold": (["GOLD"], 1)}
    (trade,) = (await client.get(f"/paper/{id}/trades?state=open")).json()["rows"]
    assert trade["symbol"] == "GOLD"
    assert (await client.put(f"/paper/{id}", json=gold | {"markets": []})).status_code == 409
    # A pair that is only there as an exchange rate.
    await trading._database.pool.execute(
        "UPDATE trade_markets SET kind = 'rate' WHERE symbol = 'EURUSD'"
    )
    wrong = NEW | {"name": "x", "markets": ["EURUSD"]}
    assert (await client.post("/paper", json=wrong)).status_code == 422


async def test_other_instruments_are_not_traded_afterwards(client, trading, monkeypatch):
    id = (await client.post("/paper", json=NEW | {"markets": ["GOLD"]})).json()["id"]
    await trading._database.pool.execute("UPDATE paper_accounts SET created_at = $1", OPENS)
    trading._link.give(NVDA, *BOX, UP)
    await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    # Now it wants Nvidia too, but that signal is known already.
    assert (await client.put(f"/paper/{id}", json=NEW | {"markets": ["NVDA"]})).status_code == 200
    await go_to(trading, OPENS + 8 * STEP, monkeypatch)
    assert not (await client.get(f"/paper/{id}")).json()["account"]["fixed"]


async def test_an_account_does_not_trade_signals_from_before_it(client, trading, monkeypatch):
    trading._link.give(NVDA, *BOX, UP, FLAT)
    await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    id = (await client.post("/paper", json=NEW)).json()["id"]
    await go_to(trading, OPENS + 8 * STEP, monkeypatch)
    assert (await client.get(f"/paper/{id}/trades?state=open")).json()["count"] == 0


# ------------------------------------------------------------------ gold in the Asian session
async def test_gold_in_asia_is_traded_by_accounts_with_that_session(
    client, trading, database, monkeypatch
):
    monday = date(2026, 12, 14)  # in New York it is still Sunday
    opens = session(monday, ORB_ASIA)[0]
    wanted = NEW | DOLLARS | {"name": "Asia", "sessions": ["asia"]}
    assert (await client.post("/paper", json=wanted)).status_code == 200
    await database.pool.execute("UPDATE paper_accounts SET created_at = $1", opens)
    trading._link.give("XAUUSD", *BOX, UP, FLAT, UP, WON, FLAT, DOWN, LOST, start=opens)
    for n in range(7, 14):
        await go_to(trading, opens + n * STEP, monkeypatch)
    found = [
        (s["session"], str(s["day"]), s["number"], s["result"])
        for s in await rows(database, "signals")
    ]
    assert found == [
        ("asia", "2026-12-14", 1, "win"),
        ("asia", "2026-12-14", 2, "win"),
        ("asia", "2026-12-14", 3, "loss"),
    ]
    notes = await trading.notes()
    assert [n.title for n in notes] == ["ORB Asia: GOLD buy"] * 2 + ["ORB Asia: GOLD sell"]

    accounts = {a["name"]: a for a in (await client.get("/paper")).json()}
    assert accounts["playground"]["closed_trades"] == 0
    asia = accounts["Asia"]
    assert (asia["closed_trades"], asia["markets"]) == (3, ["GOLD", "EURUSD", "GBPUSD"])
    analysis = (await client.get(f"/paper/{asia['id']}")).json()
    assert [g["name"] for g in analysis["weekdays"]] == ["Monday"]
    assert [g["name"] for g in analysis["hours"]] == ["09:00"]
    assert [g["name"] for g in analysis["entries"]] == ["Entry 1", "Entry 2", "Entry 3"]

    page = (await client.get("/signals")).json()
    counts = {(m["session"], m["symbol"]): m["buys"] + m["sells"] for m in page["markets"]}
    assert (counts["new-york", "GOLD"], counts["asia", "GOLD"]) == (0, 3)
    assert ("asia", "NVDA") not in counts
    opened = (await client.get(f"/signals/{page['rows'][0]['id']}")).json()
    assert {k: datetime.fromisoformat(v) for k, v in opened["opens"].items()} == {"asia": opens}
    assert (await client.get("/strategies/orb")).json()["sessions"]["asia"]["total"]["buys"] == 2


async def test_london_follows_the_price_until_it_closes(client, trading, database, monkeypatch):
    opens, ends = session(DAY, ORB_LONDON)
    wanted = NEW | DOLLARS | {"name": "London", "sessions": ["london"]}
    assert (await client.post("/paper", json=wanted)).status_code == 200
    await database.pool.execute("UPDATE paper_accounts SET created_at = $1", opens)
    trading._link.give("XAUUSD", *BOX, UP, WON, start=opens)
    for n in (7, 8):
        await go_to(trading, opens + n * STEP, monkeypatch)
    trading._link.give("XAUUSD", (107, 112, 107, 112), start=ends - STEP)
    await go_to(trading, ends, monkeypatch)
    (signal,) = await rows(database, "signals")
    assert (signal["session"], signal["result"], signal["exit"]) == ("london", "win", 112)
    assert (signal["closed_at"], signal["r"]) == (ends, 2)  # 1R, and 3R at the end of the session
    accounts = {a["name"]: a["closed_trades"] for a in (await client.get("/paper")).json()}
    assert accounts == {"playground": 0, "London": 1}


async def test_one_account_takes_the_same_trade_in_two_sessions(client, trading, monkeypatch):
    london, america = session(DAY, ORB_LONDON)[0], OPENS
    wanted = NEW | {"name": "All", "sessions": ["new-york", "london", "asia"], "markets": ["GOLD"]}
    id = (await client.post("/paper", json=wanted)).json()["id"]
    await trading._database.pool.execute("UPDATE paper_accounts SET created_at = $1", london)
    trading._link.give("GBPUSD", *[(1.25, 1.25, 1.25, 1.25)] * 85, start=london)
    trading._link.give("XAUUSD", *BOX, start=london)
    trading._link.give("XAUUSD", *BOX, UP, FLAT, start=america)
    await go_to(trading, america + 7 * STEP, monkeypatch)

    page = (await client.get("/signals")).json()
    assert {(r["session"], r["at"]) for r in page["rows"]} == {
        (key, page["rows"][0]["at"]) for key in ("london", "new-york")
    }
    (one,) = (await client.get("/signals?session=london")).json()["rows"]
    assert one["session"] == "london"
    assert (await client.get("/signals?session=x")).status_code == 422
    opened = (await client.get(f"/signals/{one['id']}")).json()
    assert [r["session"] for r in opened["day"]] == ["london", "new-york"]
    assert opened["opens"].keys() == {"london", "new-york"}
    assert opened["candles"][0][0] == london.timestamp()

    account = (await client.get(f"/paper/{id}")).json()["account"]
    assert account["sessions"] == ["asia", "london", "new-york"]
    assert account["open_trades"] == 2


async def test_the_app_begins_with_three_accounts(database):
    markets, shares, forex = await rows(database, "paper_accounts")
    assert (markets["name"], markets["sessions"]) == (
        "Six markets",
        ["asia", "london", "new-york"],
    )
    assert markets["markets"] == ["US100", "US500", "GOLD", "SILVER", "WTI", "BRENT"]
    assert (shares["name"], shares["sessions"]) == ("Shares", ["new-york"])
    assert len(shares["markets"]) == 35
    assert markets["start_balance"] == shares["start_balance"] == 100_000
    assert (forex["name"], forex["sessions"]) == ("Forex", ["asia", "london", "new-york"])
    assert tuple(forex["markets"]) == CURRENCIES
    assert (forex["risk"], forex["most_risk"], forex["commission_buy"]) == (0.0025, 1, 0)
    pairs = await database.pool.fetch("SELECT * FROM trade_markets WHERE kind = 'fx'")
    assert {p["symbol"] for p in pairs} == set(CURRENCIES)
    assert all(p["quote"] == p["symbol"][3:] and p["usual_spread"] > 0 for p in pairs)


async def test_a_followed_stop_is_the_same_after_a_break(trading, database, monkeypatch):
    path = [WON, (107, 120, 107, 120), (120, 160, 119, 158), (158, 159, 156, 157)]
    trading._link.give(NVDA, *BOX, UP, *path)
    for n in range(7, 12):
        await go_to(trading, OPENS + n * STEP, monkeypatch)
    (step_by_step,) = await rows(database, "signals")
    assert step_by_step["trail"] > 106
    await database.pool.execute(
        "UPDATE signals SET checked = at, moved_at = NULL, half = NULL, ran_at = NULL, trail = NULL"
    )
    await trading.evaluate(OPENS + 11 * STEP)
    assert await rows(database, "signals") == [step_by_step]


async def test_the_asian_account_trades_only_gold_and_currencies(client):
    wanted = NEW | {"sessions": ["asia"]}
    assert (await client.post("/paper", json=wanted | {"markets": ["NVDA"]})).status_code == 422
    id = (await client.post("/paper", json=wanted)).json()["id"]
    assert (await client.get(f"/paper/{id}")).json()["account"]["markets"] == [
        "GOLD",
        "EURUSD",
        "GBPUSD",
    ]


def test_which_sessions_are_open():
    asia, america = session(DAY, ORB_ASIA)[0], OPENS
    assert in_session(asia + STEP) == [ORB_ASIA]
    assert in_session(america + STEP) == [ORB_LONDON, ORB_NEW_YORK]  # 14:35 in London
    assert in_session(session(DAY, ORB_LONDON)[0] + STEP) == [ORB_LONDON]
    assert in_session(asia) == []
    christmas = date(2026, 12, 25)
    assert trades_on(christmas, ORB_ASIA)  # gold has no candles then, so there is no box
    assert not trades_on(christmas)


async def test_the_box_of_a_share_is_that_of_the_exchange(trading, database, monkeypatch):
    # An old quote of 90 begins the candle of the broker, as for CCEP on 31 December 2026.
    trading._link.give(NVDA, (90, 102, 90, 100), *BOX[1:], (99, 99, 96, 96.5))
    exchange = {OPENS + n * STEP: (*p, 1, None) for n, p in enumerate(BOX)}
    exchange[OPENS] = (100, 101.9999990, 98.0000009, 100, 1, None)  # as Yahoo sends them
    trading._openings._yahoo.candles_of["NVDA"] = exchange
    await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    (signal,) = await rows(database, "signals")
    assert (signal["box_high"], signal["box_low"], signal["side"]) == (102, 98, -1)
    assert (signal["stop"], signal["late"]) == (100, False)


async def test_an_old_quote_at_the_opening_does_not_end_a_trade(trading, database, monkeypatch):
    trading._link.give(NVDA, *BOX, DOWN)
    await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    morning = OPENS + timedelta(days=1)
    trading._link.give(NVDA, (80, 97, 80, 97), start=morning)
    quiet = {morning + n * STEP: (97, 97.5, 96, 97, 1, None) for n in range(6)}
    trading._openings._yahoo.candles_of["NVDA"] = quiet
    # The opening of the exchange is not final yet, so the trade waits.
    await go_to(trading, morning + STEP, monkeypatch)
    (signal,) = await rows(database, "signals")
    assert signal["checked"] == OPENS + 7 * STEP
    trading._link.give(NVDA, *[(97, 97.5, 96, 97)] * 6, start=morning + STEP)
    await go_to(trading, morning + 7 * STEP, monkeypatch)
    signal = (await rows(database, "signals"))[0]
    assert (signal["closed_at"], signal["moved_at"]) == (None, None)
    assert signal["checked"] == morning + 7 * STEP


async def test_shares_wait_for_an_exchange_that_does_not_answer(trading, database, monkeypatch):
    yahoo = trading._openings._yahoo
    trading._link.give(NVDA, *BOX, UP)
    trading._link.give("XAUUSD", *BOX, UP)
    yahoo.error = YahooUnavailable("away")
    await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    names = "SELECT m.symbol, s.late FROM signals s JOIN trade_markets m ON m.id = s.market_id"
    assert [tuple(r) for r in await database.pool.fetch(names)] == [("GOLD", False)]
    assert "Yahoo" in trading.message
    asked, yahoo.error = yahoo.asked, None
    await go_to(trading, OPENS + 8 * STEP, monkeypatch)
    assert yahoo.asked == asked  # not again at once
    trading._openings._asked_at -= 60
    await go_to(trading, OPENS + 9 * STEP, monkeypatch)
    found = {tuple(r) for r in await database.pool.fetch(names)}
    assert found == {("GOLD", False), ("NVDA", True)}  # found, but too late to trade
    assert trading.message == ""


async def test_a_share_that_yahoo_does_not_have_uses_its_own_box(trading, database, monkeypatch):
    trading._link.give(NVDA, *BOX, UP)
    trading._openings._yahoo.error = YahooRefused("NVDA")
    await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    # For ten minutes it is asked again, and then the prices of the broker count.
    assert await rows(database, "signals") == []
    trading._openings._asked_at -= 60
    await go_to(trading, OPENS + 8 * STEP, monkeypatch)
    (signal,) = await rows(database, "signals")
    assert (signal["box_high"], signal["box_low"]) == (102, 98)


async def test_prices_from_before_a_split_are_not_used(trading, database, monkeypatch):
    trading._link.give(NVDA, *BOX, UP)
    trading._openings._yahoo.candles_of["NVDA"] = {
        OPENS + n * STEP: (10, 10.2, 9.8, 10, 1, None) for n in range(6)
    }
    await go_to(trading, OPENS + 7 * STEP, monkeypatch)
    (signal,) = await rows(database, "signals")
    assert signal["box_high"] == 102
