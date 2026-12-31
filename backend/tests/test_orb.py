import hashlib
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from macro_terminal import orb
from macro_terminal.orb import (
    ORB_ASIA,
    ORB_LONDON,
    STEP,
    Bar,
    Signal,
    State,
    follow,
    session,
    signals_of,
    usual_range,
)
from macro_terminal.trading_page import backtest

DAY = date(2026, 12, 16)
OPENS, CLOSES = session(DAY)


def ENDS(ts):  # noqa: N802
    return CLOSES if ts < CLOSES else CLOSES + timedelta(days=1)


def bars(*prices, start=OPENS, spread=0.0):
    """Each is open, high, low, close."""
    return [Bar(start + n * STEP, *p, spread) for n, p in enumerate(prices)]


BOX = [(100, 102, 98, 100)] * 6  # its middle is 100
FLAT = (101, 101.5, 100.5, 101)
UP, DOWN = (101, 103.2, 101, 103), (99, 99, 96.8, 97)


def test_the_session_follows_the_american_clock():
    assert session(date(2026, 7, 1))[0] == datetime(2026, 7, 1, 13, 30, tzinfo=UTC)
    assert OPENS == datetime(2026, 12, 16, 14, 30, tzinfo=UTC)


def test_a_close_above_the_box_is_a_buy():
    (s,) = signals_of(DAY, bars(*BOX, FLAT, UP, spread=0.5))
    assert (s.number, s.side, s.entry, s.stop) == (1, 1, 103.5, 100)
    assert s.target == pytest.approx(103.5 + 1.5 * 3.5)
    assert s.at == OPENS + 8 * STEP


def test_a_close_below_the_box_is_a_sell():
    (s,) = signals_of(DAY, bars(*BOX, DOWN, spread=0.5))
    assert (s.side, s.entry, s.stop, s.target) == (-1, 97, 100, 92.5)


def test_a_wick_or_a_close_at_the_edge_is_no_signal():
    assert signals_of(DAY, bars(*BOX, (101, 110, 90, 101), (101, 102, 101, 102))) == []


def test_the_second_entry_needs_a_close_inside_and_there_is_no_third():
    above = (103, 103.3, 102.5, 103)
    assert len(signals_of(DAY, bars(*BOX, UP, above, above))) == 1
    many = signals_of(DAY, bars(*BOX, UP, FLAT, UP, FLAT, UP, FLAT, DOWN))
    assert [(s.number, s.side) for s in many] == [(1, 1), (2, 1)]


def test_the_second_entry_does_not_wait_for_the_first_to_be_closed():
    first, second = signals_of(DAY, bars(*BOX, UP, FLAT, UP))
    assert follow(first, bars(FLAT, UP, start=first.at), State(), ENDS).result is None
    assert second.side == 1


def test_the_other_side_of_the_box_is_a_second_entry_too():
    assert [s.side for s in signals_of(DAY, bars(*BOX, UP, DOWN))] == [1, -1]


def test_no_second_entry_after_the_first_reached_its_target():
    won = (103, 108, 102.9, 107)  # the target is 107.5
    assert len(signals_of(DAY, bars(*BOX, UP, won, FLAT, UP))) == 1


def test_no_entry_after_the_session_and_none_without_a_whole_box():
    quiet = [FLAT] * 71  # until 15:55
    assert signals_of(DAY, bars(*BOX, *quiet, UP)) == []
    assert len(signals_of(DAY, bars(*BOX, *quiet[:-1], UP))) == 1
    assert signals_of(DAY, bars(*BOX, UP)[1:]) == []
    assert signals_of(DAY, bars(*BOX[:4])) == []


BUY = Signal(1, 1, OPENS, 103, 100, 107.5, 102, 98, 0)
SELL = Signal(1, -1, OPENS, 97, 100, 92.5, 102, 98, 0.5)


@pytest.mark.parametrize(
    ("signal", "prices", "result", "price", "r"),
    [
        (BUY, [(103, 104, 99, 100)], "loss", 100, -1),
        (BUY, [(97, 98, 96, 97)], "loss", 97, -2),  # it opened below the stop
        (BUY, [(103, 108, 99, 104)], "loss", 100, -1),  # both in one candle: the stop counts
        (BUY, [(103, 106, 103, 105), (105, 105, 102, 104)], "half", 103, 0.5),
        (BUY, [(103, 106, 102, 102.5)], "half", 103, 0.5),
        (BUY, [(103, 106, 103, 105), (101, 101, 101, 101)], "half", 101, 1 / 6),  # a gap
        (BUY, [(103, 106, 103, 105), (99, 99, 99, 99)], "loss", 99, -1 / 6),  # a larger one
        (BUY, [(103, 106, 103, 105), (105, 108, 102, 107)], "half", 103, 0.5),  # the stop counts
        (BUY, [(103, 105.9, 102, 103)], None, None, None),
        (SELL, [(97, 99.4, 96, 97)], None, None, None),
        (SELL, [(97, 99.5, 96, 97)], "loss", 100, -1),  # with the spread it is at the stop
        (SELL, [(97, 97, 92.1, 93)], None, None, None),
        (SELL, [(97, 97, 93.6, 95)], None, None, None),  # the spread is missing to 1R
        (SELL, [(97, 97, 93.5, 95), (95, 97, 95, 96)], "half", 97, 0.5),
    ],
)
def test_how_a_trade_ends_before_1_5r(signal, prices, result, price, r):
    state = follow(signal, bars(*prices, spread=signal.spread), State(), ENDS)
    assert (state.result, state.exit) == (result, price)
    assert state.r == (None if r is None else pytest.approx(r))


def test_it_goes_on_where_it_stopped():
    path = bars((103, 106, 103, 105), (105, 106, 104, 105), (105, 105, 102, 104))
    state = State()
    for bar in path:
        state = follow(BUY, [bar], state, ENDS)
        if state.result:
            break
    assert state == follow(BUY, path, State(), ENDS)
    assert (state.moved_at, state.half) == (OPENS + STEP, 106)
    assert state.closed_at == OPENS + timedelta(minutes=15)


def test_oil_on_30_december():
    """It went to 1R and came back to the entry: a won trade, because a half was closed at 1R."""
    oil = Signal(1, -1, OPENS, 76.869, 77.214, 76.3515, 77.549, 76.879, 0.025)
    path = [
        (76.879, 76.899, 76.799, 76.799),
        (76.804, 76.839, 76.589, 76.609),
        (76.619, 76.629, 76.499, 76.574),
        (76.569, 76.599, 76.419, 76.559),
        (76.644, 76.939, 76.644, 76.939),
    ]
    state = follow(oil, bars(*path, spread=0.025), State(), ENDS)
    assert (state.result, state.exit, state.moved_at) == ("half", 76.869, OPENS + 3 * STEP)
    assert (state.half, state.r) == (pytest.approx(76.524), pytest.approx(0.5))


# ------------------------------------------------------------------ after 1.5R
QUIET = bars(*[(103, 103.5, 102.5, 103)] * 15, start=OPENS - 15 * STEP)  # a usual range of 1


def test_the_usual_range_counts_jumps_between_candles():
    assert usual_range(QUIET) == 1
    assert usual_range(QUIET[:1]) == 0
    jump = bars((103, 103, 103, 103), (110, 111, 110, 111))
    assert usual_range(jump) == 8


def test_after_the_target_the_stop_follows_the_price():
    path = [
        (103, 108, 103, 107.8),
        (108, 112, 108, 112),
        (112, 115, 111, 114),
        (114, 114, 109, 110),
    ]
    first = follow(BUY, bars(*path[:1]), State(), ENDS, QUIET)
    assert (first.result, first.ran_at, first.trail) == (
        None,
        OPENS + STEP,
        pytest.approx(108 - 3 * (13 + 5) / 14),
    )
    third = follow(BUY, bars(*path[:3]), State(), ENDS, QUIET)
    usual = (11 + 5 + 4.2 + 4) / 14
    assert third.trail == pytest.approx(115 - 3 * usual)
    assert path[3][2] < third.trail < path[3][3]
    touched = follow(BUY, bars(*path), State(), ENDS, QUIET)
    assert (touched.result, touched.trail) == (None, third.trail)  # a wick below does not count
    done = follow(BUY, bars(*path, (110, 110.5, 108, 109)), State(), ENDS, QUIET)
    assert (done.result, done.exit) == ("win", 109)  # the close, and not the stop
    assert done.r == pytest.approx((1 + (109 - 103) / 3) / 2)


def test_after_the_target_a_touch_of_1r_does_not_end_the_trade_but_one_of_the_entry_does():
    path = [(103, 108, 103, 107.8), (108, 109, 105.9, 108.9)]
    assert follow(BUY, bars(*path), State(), ENDS, QUIET).result is None
    state = follow(BUY, bars(*path, (108, 109, 102.9, 108.9)), State(), ENDS, QUIET)
    assert (state.result, state.exit, state.r) == ("win", 103, 0.5)


def test_a_target_after_the_session_is_followed_until_the_next_one_ends():
    path = bars((103, 108, 103, 107.8), (108, 112, 108, 112), start=CLOSES + STEP)
    state = follow(BUY, path, State(), ENDS, QUIET)
    assert (state.result, state.ran_at) == (None, CLOSES + 2 * STEP)
    last = bars((112, 113, 112, 113), start=ENDS(CLOSES) - STEP)
    state = follow(BUY, path + last, State(), ENDS, QUIET)
    assert (state.result, state.exit, state.closed_at) == ("win", 113, ENDS(CLOSES))


def test_the_stop_that_follows_never_goes_back():
    path = [(103, 108, 103, 107.8), (108, 112, 108, 112), (112, 112, 104, 111.9)]
    before = follow(BUY, bars(*path[:2]), State(), ENDS, QUIET).trail
    wild = follow(BUY, bars(*path[:2], (112, 112, before + 0.1, 111.9)), State(), ENDS, QUIET)
    assert wild.trail == before


def test_the_rest_is_closed_when_the_session_ends():
    path = [(103, 108, 103, 107.8), (108, 109, 107.5, 109)]
    state = follow(BUY, bars(*path), State(), lambda _: OPENS + 2 * STEP, QUIET)
    assert (state.result, state.exit, state.closed_at) == ("win", 109, OPENS + 2 * STEP)
    # The last candles of the session are missing: at the first price after it.
    late = bars(path[0]) + bars((105, 106, 104, 105), start=CLOSES + STEP)
    assert follow(BUY, late, State(), ENDS, QUIET).exit == 105


def test_a_jump_to_the_target_and_back():
    # It closed further than 3 ATR below the best price, or below the entry.
    state = follow(BUY, bars((103, 108, 103, 104)), State(), ENDS, QUIET)
    assert (state.result, state.exit, state.r) == ("win", 104, pytest.approx(2 / 3))
    state = follow(BUY, bars((103, 108, 102, 102)), State(), ENDS, QUIET)
    assert (state.result, state.exit, state.r) == ("win", 103, 0.5)


def test_a_sell_is_followed_at_the_price_to_buy():
    path = [(97, 97, 91, 91.5), (91.5, 91.5, 80, 80.2)]
    state = follow(SELL, bars(*path, spread=0.5), State(), ENDS, QUIET)
    usual = (12 + 11.5 + 12 * 1) / 14  # the first one with its jump from 103
    assert state.trail == pytest.approx(80.5 + 3 * usual)


# ------------------------------------------------------------------ gold in the Asian session
ASIA = session(DAY, ORB_ASIA)[0]


def test_the_asian_session_follows_the_clock_of_tokyo():
    assert session(DAY, ORB_ASIA) == (
        datetime(2026, 12, 16, 0, 0, tzinfo=UTC),
        datetime(2026, 12, 16, 6, 30, tzinfo=UTC),
    )
    assert session(date(2026, 7, 1), ORB_ASIA)[0].hour == 0  # Tokyo has no summer time


def test_asia_has_no_limit_of_entries_and_goes_on_after_a_target():
    won = (103, 108, 102.9, 107)
    prices = bars(*BOX, UP, won, FLAT, UP, FLAT, DOWN, UP, start=ASIA)
    found = signals_of(DAY, prices, ORB_ASIA)
    assert [(s.number, s.side) for s in found] == [(1, 1), (2, 1), (3, -1), (4, 1)]
    assert found[0].target == pytest.approx(103 + 1.5 * 3)


def test_the_last_asian_signal_closes_at_half_past_three():
    quiet = [FLAT] * 72  # until 15:30
    assert signals_of(DAY, bars(*BOX, *quiet, UP, start=ASIA), ORB_ASIA) == []
    (last,) = signals_of(DAY, bars(*BOX, *quiet[:-1], UP, start=ASIA), ORB_ASIA)
    assert last.at == session(DAY, ORB_ASIA)[1]


def test_london_opens_at_eight_and_has_no_limit():
    assert [t.hour for t in session(DAY, ORB_LONDON)] == [8, 16]
    assert session(date(2026, 7, 1), ORB_LONDON)[0].hour == 7
    prices = bars(*BOX, DOWN, FLAT, UP, FLAT, UP, DOWN, start=session(DAY, ORB_LONDON)[0])
    assert [s.side for s in signals_of(DAY, prices, ORB_LONDON)] == [-1, 1, 1, -1]


def test_the_backtest_that_the_app_shows_was_made_with_these_rules():
    """When this fails, run research/orb/backtest.py again: its figures are those of older rules."""
    source = Path(orb.__file__).read_text(encoding="utf-8")
    assert backtest()["rules"] == hashlib.sha256(source.encode()).hexdigest()


def test_the_backtest_has_the_instruments_of_each_session():
    for key, rules in orb.SESSIONS.items():
        tested = backtest()[key]
        assert set(rules.symbols) <= tested.keys()
        for found in tested.values():
            for side in (found["buy"], found["sell"]):
                assert 0 <= side["halves"] <= side["wins"]
