"""The engine in Rust as a whole: random markets, its two ways in, and trades to check."""

import random
from datetime import date, timedelta

import numpy as np
import pytest

from macro_terminal import orb, orb_engine
from macro_terminal.orb import SESSIONS, STEP, Bar, State
from macro_terminal.trading import ends_of, trades_on


def market(seed: int, days: int = 6) -> tuple[list[Bar], list[date]]:
    """A random walk with jumps, missing candles and prices that are often exactly at a level."""
    luck = random.Random(seed)  # noqa: S311
    first = date(2026, 10, 19) + timedelta(days=luck.randrange(60))  # also when the clocks change
    ts = orb.session(first, orb.ORB_ASIA)[0] - timedelta(hours=2)
    digits = luck.choice((0, 1, 5))
    price, step = luck.choice(((100.0, 1.0), (1.07, 0.0004), (4200.0, 3.0)))
    spread = luck.choice((0.0, step / 4))
    found = []
    for _ in range(days * 288):
        opened = price + (luck.gauss(0, 6 * step) if luck.random() < 0.01 else 0)
        moves = [opened + luck.gauss(0, step) for _ in range(3)]
        prices = opened, max(opened, *moves), min(opened, *moves), moves[-1]
        if luck.random() > 0.02:
            found.append(Bar(ts, *(round(p, max(digits, 0)) for p in prices), spread))
        price = moves[-1]
        ts += STEP
    return found, [first + timedelta(days=n) for n in range(days)]


@pytest.mark.parametrize("rules", SESSIONS.values(), ids=SESSIONS)
def test_the_backtest_and_the_live_calls_give_the_same_trades(rules):
    """The backtest asks for everything at once, and the app for a day, then by candle."""
    trades = 0
    endings = set()
    for seed in range(40):
        share = seed % 2 == 0
        bars, days = market(seed)
        days = [d for d in days if trades_on(d, rules)]
        ends = ends_of(rules, share=share)
        rows = orb_engine.trades(
            orb_engine.bars_of(bars), days, rules, ends, day_ends=share
        ).tolist()
        found = [(n, orb_engine._signal(s), orb_engine.state_of(e)) for n, s, e, _ in rows]
        live = []
        for n, day in enumerate(days):
            opens, closes = orb.session(day, rules)
            part = [b for b in bars if opens <= b.ts < closes]
            live += [(n, s) for s in orb_engine.signals_of(day, part, rules)]
        assert [(n, s) for n, s, _ in found] == live
        for _, signal, expected in found:
            at = next((i for i, b in enumerate(bars) if b.ts >= signal.at), len(bars))
            state, first = State(), at
            for i in range(at, len(bars)):
                if state.ran_at:  # from here on it needs all candles since the signal
                    state = State()
                else:
                    first = i
                before = bars[max(0, first - 15) : first]
                state = orb_engine.follow(
                    signal, bars[first : i + 1], state, ends, before, day_ends=share
                )
                if state.ran_at:
                    first = at
                if state.result:
                    break
            assert state == expected
            endings.add(state.ended_by)
        trades += len(found)
    assert trades > 200
    assert endings >= {"stop", "emergency", "breakeven", "trail", "session"}


def test_a_trade_is_not_followed_beyond_a_split():
    bars, days = market(3)
    rules = orb.ORB_NEW_YORK
    days = [d for d in days if trades_on(d, rules)]
    half = len(bars) // 2
    ends = ends_of(rules, share=True)
    found = orb_engine.trades(orb_engine.bars_of(bars), days, rules, ends, [half])
    for _, signal, state, _ in found.tolist():
        if orb_engine.moment(signal[2]) <= bars[half - 1].ts:
            closed = orb_engine.state_of(state).closed_at
            assert closed is None or closed <= bars[half - 1].ts + STEP


def test_nothing_to_do():
    rules = orb.ORB_LONDON
    assert orb_engine.signals_of(date(2026, 12, 16), [], rules) == []
    assert not len(
        orb_engine.trades(np.empty(0, orb_engine.BAR), [], rules, ends_of(rules, share=False))
    )


def test_candles_in_a_wrong_order_are_refused():
    bars, days = market(1)
    rules = orb.ORB_LONDON
    with pytest.raises(orb_engine.EngineFailed):
        orb_engine.trades(orb_engine.bars_of(bars[::-1]), days, rules, ends_of(rules, share=False))


def test_without_the_library_it_says_what_to_do(monkeypatch):
    monkeypatch.setattr(orb_engine, "PLACES", ())
    orb_engine.library.cache_clear()
    with pytest.raises(orb_engine.EngineFailed, match="cargo build"):
        orb_engine.signals_of(date(2026, 12, 16), [], orb.ORB_LONDON)


# ------------------------------------------------------------------ trades to check

OPENS = orb.session(date(2026, 12, 16), orb.ORB_NEW_YORK)[0]
BUY = orb.Signal(1, 1, OPENS, 103, 100, 107.5, 102, 98, 0)  # a hair is 0.06 here


@pytest.mark.parametrize(
    ("signal", "prices", "expected"),
    [
        (BUY, [(103, 103, 99.4, 99.5)], []),
        (BUY, [(103, 107, 103, 105), (105, 105, 102, 102.5)], []),
        # It closed just above the stop, and then it won.
        (BUY, [(103, 103, 99.9, 100.05), (100, 108, 100, 107), (107, 107, 103, 103)], ["hair"]),
        # It missed 1R by a hair, and then it lost.
        (BUY, [(103, 105.95, 103, 104), (104, 104, 99.4, 99.5)], ["hair"]),
        (BUY, [(103, 106.5, 98, 104)], ["order"]),
        (BUY, [(103, 103, 102, 103), None, None, (103, 103, 99.4, 99.5)], ["hole"]),
        (BUY, [(90, 90, 89, 89.5)], ["size"]),
        (BUY._replace(spread=1, box_high=101), [(103, 103, 99.4, 99.5)], ["spread"]),
        (BUY._replace(box_high=102.95), [(103, 103, 99.4, 99.5)], ["entry"]),
        (BUY, [(103, 104, 102, 103)], None),  # still open
    ],
)
def test_why_a_trade_is_doubted(signal, prices, expected):
    bars = [Bar(OPENS + n * STEP, *p, signal.spread) for n, p in enumerate(prices) if p]
    ends = ends_of(orb.ORB_NEW_YORK, share=False)
    state = orb_engine.follow(signal, bars, State(), ends)
    if expected is None:
        assert state.result is None
    else:
        assert orb_engine.doubts(signal, state, bars, ends) == expected
