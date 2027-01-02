"""The engine in Rust has to do exactly what orb.py does, to the last digit."""

import random
import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest

from macro_terminal import orb, orb_engine
from macro_terminal.orb import SESSIONS, STEP, Bar, State
from macro_terminal.trading import ends_of, trades_on

FOLDER = Path(__file__).parents[2] / "engine"
CARGO = shutil.which("cargo")


@pytest.fixture(scope="module", autouse=True)
def built():
    if CARGO:  # so that an older library is never compared. It takes no time when nothing changed.
        subprocess.run([CARGO, "build", "--release", "--quiet"], cwd=FOLDER, check=True)  # noqa: S603
    orb_engine.library.cache_clear()
    if orb_engine.library() is None:
        pytest.skip("The engine is not built: cargo build --release, in engine/")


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


def reference(bars, days, rules, ends, splits=(), *, day_ends=False):
    """What orb.py makes of them."""
    found = []
    for n, day in enumerate(days):
        opens, closes = orb.session(day, rules)
        for s in orb.signals_of(day, [b for b in bars if opens <= b.ts < closes], rules):
            at = next((i for i, b in enumerate(bars) if b.ts >= s.at), len(bars))
            stop = next((i for i in splits if i >= at), len(bars))
            before = bars[max(0, at - 15) : at]
            state = orb.follow(s, bars[at:stop], State(), ends, before, day_ends=day_ends)
            found.append((n, s, state))
    return found


@pytest.mark.parametrize("rules", SESSIONS.values(), ids=SESSIONS)
def test_whole_markets_are_the_same(rules):
    trades = 0
    endings = set()
    for seed in range(60):
        share = seed % 2 == 0
        bars, days = market(seed)
        days = [d for d in days if trades_on(d, rules)]
        splits = [len(bars) // 2] if seed % 5 == 0 else []
        ends = ends_of(rules, share=share)
        rows = orb_engine.trades(
            orb_engine.bars_of(bars), days, rules, ends, splits, day_ends=share
        ).tolist()
        found = [(n, orb_engine._signal(s), orb_engine.state_of(e)) for n, s, e, _ in rows]
        assert found == reference(bars, days, rules, ends, splits, day_ends=share)
        trades += len(found)
        endings |= {state.ended_by for _, _, state in found}
    assert trades > 300
    assert endings >= {"stop", "emergency", "breakeven", "trail", "session"}


@pytest.mark.parametrize("seed", range(12))
def test_live_calls_are_the_same(seed):
    """As the app asks: with a known box, and candle by candle, going on where it stopped."""
    bars, days = market(seed)
    share = seed % 2 == 0
    for rules in SESSIONS.values():
        ends = ends_of(rules, share=share)
        for day in (d for d in days if trades_on(d, rules)):
            opens, closes = orb.session(day, rules)
            part = [b for b in bars if opens <= b.ts < closes]
            for edges in (None, (max(b.high for b in part[:3]), min(b.low for b in part[:3]))):
                signals = orb.signals_of(day, part, rules, edges)
                assert orb_engine.signals_of(day, part, rules, edges) == signals
            for s in signals[:3]:
                at = next(i for i, b in enumerate(bars) if b.ts >= s.at)
                one = two = State()
                for i in range(at, min(at + 90, len(bars))):
                    before = bars[max(0, i - 15) : i]
                    one = orb.follow(s, [bars[i]], one, ends, before, day_ends=share)
                    two = orb_engine.follow(s, [bars[i]], two, ends, before, day_ends=share)
                    assert one == two
                    if one.result or one.ran_at:
                        break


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


def test_without_the_library_the_python_rules_are_used(monkeypatch):
    bars, days = market(2)
    rules = orb.ORB_LONDON
    day = next(d for d in days if trades_on(d, rules))
    opens, closes = orb.session(day, rules)
    part = [b for b in bars if opens <= b.ts < closes]
    expected = orb_engine.signals_of(day, part, rules)
    monkeypatch.setattr(orb_engine, "library", lambda: None)
    assert orb_engine.signals_of(day, part, rules) == expected
    with pytest.raises(orb_engine.EngineFailed):
        orb_engine.trades(orb_engine.bars_of(bars), days, rules, ends_of(rules, share=False))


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
