from datetime import date, timedelta

import pytest
from test_trading import BOX, DOWN, FLAT, LOST, NVDA, OPENS, UP, WON, client, go_to, trading

from macro_terminal.orb import STEP
from macro_terminal.session_grid import Day, grid

__all__ = ["client", "trading"]  # the fixtures

START = date(2026, 1, 5)  # a Monday


def day(n, earned=0.0, lost=0.0, *, symbol="GOLD", session="asia", still_open=0, buys=0):
    wins, losses = int(earned > 0), int(lost < 0)
    return Day(
        symbol, symbol, session, START + timedelta(days=n), wins + losses + still_open,
        wins, 0, losses, earned, lost, buys, min(buys, wins), earned if buys else 0.0,
    )  # fmt: skip


def test_nothing_gives_an_empty_grid():
    found = grid([])
    assert (found.since, found.starts, found.cells) == (None, [], [])


def test_the_parts_of_a_box_add_up():
    (cell,) = grid([day(0, 2, -1, buys=1), day(1, 0, -1.5, still_open=1), day(3, 1)]).cells
    assert (cell.signals, cell.wins, cell.losses, cell.open) == (5, 2, 2, 1)
    assert (cell.earned, cell.lost, cell.r) == (3, -2.5, 0.5)
    assert (cell.buys.closed, cell.buys.won, cell.buys.r) == (1, 1, 2)
    assert (cell.sells.closed, cell.sells.won, cell.sells.r) == (3, 1, -1.5)
    # Four days: the first two are the earlier half.
    assert (cell.early.closed, cell.early.r, cell.late.closed, cell.late.r) == (3, -0.5, 1, 1)
    assert cell.days == 3
    assert sum(cell.series) == cell.r


def test_all_sessions_of_an_instrument_have_the_same_middle():
    rows = [day(n, 1) for n in range(10)] + [day(n, 1, session="london") for n in (8, 9)]
    asia, london = grid(rows).cells
    assert (asia.early.closed, asia.late.closed) == (5, 5)
    assert (london.early.closed, london.late.closed) == (0, 2)


def test_long_times_are_added_up_by_week():
    found = grid([day(0, 1), day(4, 1), day(7, 0, -1), day(200, 2, symbol="US100")])
    assert (found.step, len(found.starts)) == ("week", 3)
    assert all(d.weekday() == 0 for d in found.starts)
    gold, us100 = found.cells
    assert (gold.series, us100.series) == ([2, -1, 0], [0, 0, 2])


def test_how_sure_counts_days_and_needs_two_that_differ():
    assert grid([day(0, 1)]).cells[0].sure is None
    assert grid([day(0, 1), day(1, 1)]).cells[0].sure is None
    assert grid([day(0, 3), day(1, 1)]).cells[0].sure == pytest.approx(2)
    # A day without a closed trade says nothing.
    assert grid([day(0, 3), day(1, 1), day(2, still_open=1)]).cells[0].sure == pytest.approx(2)


async def test_the_grid_counts_what_the_dashboard_counts(client, trading, monkeypatch):  # noqa: F811
    trading._link.give(NVDA, *BOX, UP, FLAT, DOWN, WON, LOST)
    trading._link.give("XAUUSD", *BOX, UP, LOST)
    for n in range(7, 12):
        await go_to(trading, OPENS + n * STEP, monkeypatch)
    for asked in ("", "side=sell", "kind=share", "kind=fx", "session=asia", "days=3650"):
        total = (await client.get(f"/strategies/orb/results?{asked}")).json()["total"]
        cells = (await client.get(f"/strategies/orb/grid?{asked}")).json()["cells"]
        assert sum(c["signals"] for c in cells) == total["signals"], asked
        assert sum(c["r"] for c in cells) == pytest.approx(total["r"]), asked
    cells = (await client.get("/strategies/orb/grid")).json()["cells"]
    assert {c["symbol"] for c in cells} == {"Shares", "GOLD"}
    cells = (await client.get("/strategies/orb/grid?kind=share")).json()["cells"]
    assert {c["symbol"] for c in cells} == {"NVDA"}
    for wrong in ("source=x", "side=x", "kind=x", "period=x", "session=x", "days=-1"):
        assert (await client.get(f"/strategies/orb/grid?{wrong}")).status_code == 422, wrong


async def test_the_grid_of_older_prices_reads_the_stored_trades(client, database):
    await client.get("/strategies/orb/backtest")  # this stores which backtest it is
    assert (await client.get("/strategies/orb/grid?source=backtest")).json()["cells"] == []
    for n, (when, r) in enumerate((("2025-08-29", 2.0), ("2025-09-01", -1.0))):
        await database.pool.execute(
            "INSERT INTO backtest_trades SELECT 'orb', id, 'asia', $1, $2, 1, now(), 1, 1, now(),"
            " 1, NULL, NULL, NULL, $3, $4, 0.1, 'icmarkets' FROM trade_markets"
            " WHERE symbol = 'EURUSD'",
            date.fromisoformat(when),
            n + 1,
            "win" if r > 0 else "loss",
            r,
        )
    for period, r in (("", 1), ("old", 2), ("new", -1)):
        url = f"/strategies/orb/grid?source=backtest&period={period}&days=1"
        (cell,) = (await client.get(url)).json()["cells"]
        assert cell["r"] == r, period  # and the days are only for live signals
    # It is kept until there is a new backtest.
    await database.pool.execute("DELETE FROM backtest_trades")
    url = "/strategies/orb/grid?source=backtest"
    assert (await client.get(url)).json()["cells"]
    await database.pool.execute("UPDATE backtests SET tested_at = now()")
    assert (await client.get(url)).json()["cells"] == []
