from types import SimpleNamespace as NS

import pytest

from macro_terminal import mt5_worker as worker
from macro_terminal.mt5 import Mt5Status


class FakeMt5:
    RES_S_OK = 1

    def __init__(self, times=(), error=1):
        self.rates = [
            dict(time=t, open=1, high=2, low=0.5, close=1.5, tick_volume=9, spread=s)
            for t, s in times
        ]
        self.error = error
        self.asked = None

    def symbol_info(self, _):
        return NS(point=0.01, digits=2)

    def last_error(self):
        return self.error, "text"

    def copy_rates_from(self, *arguments):
        self.asked = arguments
        return self.rates or None

    def copy_rates_range(self, *arguments):
        self.asked = arguments
        return self.rates or None


def test_only_candles_inside_the_range_are_returned(monkeypatch):
    # For an empty range MT5 really answers with the nearest older candle.
    monkeypatch.setattr(worker, "mt5", FakeMt5([(500, 3), (1000, 15), (1060, 0)]))
    rows = worker.candles_between("X", "1m", 1000, 2000)
    assert [r[0] for r in rows] == [1000, 1060]
    assert [r[-1] for r in rows] == [0.15, None], "in price units, and 0 means not recorded"


def test_the_candle_at_the_end_is_not_asked_for_again(monkeypatch):
    fake = FakeMt5([(940, 1), (1000, 1)])
    monkeypatch.setattr(worker, "mt5", fake)
    assert [r[0] for r in worker.candles_before("X", "1m", 1000, 50)] == [940]
    assert fake.asked[2:] == (999, 50)


def test_nothing_and_failure_are_different(monkeypatch):
    monkeypatch.setattr(worker, "mt5", FakeMt5(error=1))
    assert worker.candles_before("X", "1m", 1000, 50) == []
    monkeypatch.setattr(worker, "mt5", FakeMt5(error=-4))
    with pytest.raises(worker.RequestFailed):
        worker.candles_before("X", "1m", 1000, 50)


@pytest.mark.parametrize(("error", "message"), [(-10001, "disconnected"), (-10005, "error -10005")])
def test_an_mt5_that_was_closed_is_told_from_a_busy_one(monkeypatch, error, message):
    """Only "disconnected" makes the app connect again. A new MT5 has the same name."""
    monkeypatch.setattr(worker, "mt5", FakeMt5(error=error))
    with pytest.raises(worker.RequestFailed, match=f"^{message}$"):
        worker.candles_before("X", "1m", 1000, 50)


@pytest.mark.parametrize("running", [True, False])
def test_connecting_never_opens_a_closed_mt5(monkeypatch, running):
    """mt5.initialize starts the program, so it may only be called while MT5 is open."""
    opened = []
    monkeypatch.setattr(worker, "is_running", lambda _: running)
    monkeypatch.setattr(
        worker,
        "probe_connection",
        lambda path, _: opened.append(path) or Mt5Status(ok=True, message=""),
    )
    assert worker.connect("terminal64.exe", "")["ok"] is running
    assert opened == (["terminal64.exe"] if running else [])


def test_a_look_puts_a_symbol_in_market_watch_only_when_it_is_not_there(monkeypatch):
    fake = FakeMt5()
    shown, asked = {"SEEN"}, []

    def info(symbol):
        if symbol == "NOPE":
            return None
        price = 5.0 if symbol in shown else 0.0
        return NS(visible=symbol in shown, time=int(price), bid=price, ask=price, price_change=1.0)

    def select(symbol, on):
        asked.append((symbol, on))
        (shown.add if on else shown.discard)(symbol)
        return True

    fake.symbol_info, fake.symbol_select, fake.terminal_info = info, select, lambda: NS()
    monkeypatch.setattr(worker, "mt5", fake)
    assert worker.look("SEEN") == [5, 5.0, 5.0, 1.0, False]
    assert worker.look("NEW") == [5, 5.0, 5.0, 1.0, True]
    assert worker.forget(["NEW"]) == ["NEW"]
    assert asked == [("NEW", True), ("NEW", False)]
    with pytest.raises(worker.RequestFailed):
        worker.look("NOPE")
