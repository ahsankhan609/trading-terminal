import hashlib
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from macro_terminal import orb
from macro_terminal.backtests import by_market, drawn
from macro_terminal.orb import (
    ORB_ASIA,
    ORB_LONDON,
    STEP,
    Bar,
    Signal,
    State,
    session,
)
from macro_terminal.orb_engine import follow, signals_of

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
        (BUY, [(103, 104, 99, 101)], None, None, None),  # only a touch of the stop
        (BUY, [(99, 104, 98.6, 101)], None, None, None),  # nor does an opening below it count
        (BUY, [(103, 104, 98.6, 98.8)], "loss", 98.8, -1.4),  # the close, and not the stop
        # The emergency stop, at 1.5 times the risk, needs only a touch.
        (BUY, [(103, 104, 98.5, 103)], "loss", 98.5, -1.5),
        (BUY, [(97, 104, 96, 103)], "loss", 97, -2),  # it opened beyond it
        (BUY, [(103, 108, 98.5, 107)], "loss", 98.5, -1.5),  # before 1R in the same candle
        (BUY, [(103, 106, 103, 105), (105, 105, 98, 104)], "loss", 98.5, -0.25),  # the rest
        (SELL, [(97, 101.4, 96, 97)], None, None, None),  # the chart counts, without the spread
        (SELL, [(97, 101.5, 96, 97)], "loss", 102, -5 / 3),  # bought back with the spread
        (BUY, [(103, 106, 99, 104)], None, None, None),  # 1R, and a touch of the stop
        (BUY, [(103, 106, 99, 100)], "loss", 100, 0),  # 1R, and then a close at the stop
        (BUY, [(103, 106, 103, 105), (105, 105, 102, 104)], None, None, None),  # only a touch
        (BUY, [(103, 106, 103, 105), (102, 104, 101, 104)], None, None, None),  # nor a gap
        (BUY, [(103, 106, 103, 105), (105, 105, 103, 103)], "half", 103, 0.5),
        (BUY, [(103, 106, 103, 105), (105, 105, 102, 102.4)], "half", 102.4, 0.4),  # the close
        (BUY, [(103, 106, 102, 102.4)], "half", 102.4, 0.4),  # in the candle that reached 1R
        (BUY, [(103, 106, 103, 105), (101, 101, 101, 101)], "half", 101, 1 / 6),
        # Nor does a touch of the middle of the box end the rest. A close there takes all of 1R.
        (BUY, [(103, 106, 103, 105), (105, 105, 99, 104)], None, None, None),
        (BUY, [(103, 106, 103, 105), (105, 105, 99, 99.4)], "loss", 99.4, -0.1),
        (BUY, [(103, 106, 103, 105), (99, 99, 99, 99)], "loss", 99, -1 / 6),  # a larger one
        (BUY, [(103, 105.9, 102, 103)], None, None, None),
        (SELL, [(97, 99.4, 96, 97)], None, None, None),
        (SELL, [(97, 101, 96, 99.9)], None, None, None),  # on the chart it closed below the stop
        (SELL, [(97, 101, 96, 100)], "loss", 100.5, -3.5 / 3),  # bought back with the spread
        (SELL, [(97, 97, 92.1, 93)], None, None, None),
        (SELL, [(97, 97, 93.6, 95)], None, None, None),  # the spread is missing to 1R
        (SELL, [(97, 97, 93.5, 95), (95, 97.5, 95, 96.9)], None, None, None),
        (SELL, [(97, 97, 93.5, 95), (95, 97.2, 95, 97.1)], "half", 97.6, 0.4),  # with the spread
    ],
)
def test_how_a_trade_ends_before_1_5r(signal, prices, result, price, r):
    state = follow(signal, bars(*prices, spread=signal.spread), State(), ENDS)
    assert (state.result, state.exit) == (result, price)
    assert state.r == (None if r is None else pytest.approx(r))


@pytest.mark.parametrize(
    ("prices", "why"),
    [
        ([(103, 104, 99, 99.5)], "stop"),
        ([(103, 104, 98, 103)], "emergency"),
        ([(103, 106, 103, 105), (105, 105, 98, 104)], "emergency"),  # the rest, after 1R
        ([(103, 106, 102, 102.4)], "breakeven"),
        ([(103, 106, 103, 105), (105, 105, 99, 99.4)], "breakeven"),  # far beyond the entry
        ([(103, 108, 103, 107), (107, 107, 103.5, 103.6)], "trail"),
        ([(103, 104, 102, 103)], None),
    ],
)
def test_it_says_why_a_trade_ended(prices, why):
    assert follow(BUY, bars(*prices), State(), ENDS, QUIET).ended_by == why


def test_it_goes_on_where_it_stopped():
    path = bars((103, 106, 103, 105), (105, 106, 102, 105), (105, 105, 102, 102.5))
    state = State()
    for bar in path:
        state = follow(BUY, [bar], state, ENDS)
        if state.result:
            break
    assert state == follow(BUY, path, State(), ENDS)
    assert (state.moved_at, state.half) == (OPENS + STEP, 106)
    assert state.closed_at == OPENS + timedelta(minutes=15)


def test_oil_on_30_december():
    """It went to 1R and came back beyond the entry: still won, because a half was closed at 1R."""
    oil = Signal(1, -1, OPENS, 76.869, 77.214, 76.3515, 77.549, 76.879, 0.025)
    path = [
        (76.879, 76.899, 76.799, 76.799),
        (76.804, 76.839, 76.589, 76.609),
        (76.619, 76.629, 76.499, 76.574),
        (76.569, 76.599, 76.419, 76.559),
        (76.644, 76.939, 76.644, 76.939),
    ]
    state = follow(oil, bars(*path, spread=0.025), State(), ENDS)
    assert (state.result, state.exit, state.moved_at) == ("half", 76.964, OPENS + 3 * STEP)
    assert state.half == pytest.approx(76.524)
    assert state.r == pytest.approx((1 - 0.095 / 0.345) / 2)


def test_broadcom_on_31_december():
    """After 1R its last candle only touched the entry, and closed on the good side: still open."""
    share = Signal(2, -1, OPENS, 387.94, 389.88765, 385.018525, 391.45, 388.3253, 0.01)
    path = [
        (387.91, 388.135, 387.525, 388.05),  # beyond the entry, but 1R was not reached yet
        (388.01, 388.3, 387.4, 387.57),
        (387.56, 387.72, 386.855, 386.905),
        (386.94, 386.94, 385.265, 386.115),
        (386.255, 388.085, 386.13, 386.76),
    ]
    state = follow(share, bars(*path, spread=0.01), State(), ENDS)
    assert (state.result, state.moved_at) == (None, OPENS + 4 * STEP)
    state = follow(share, bars(*path, (387, 388.5, 387, 388), spread=0.01), State(), ENDS)
    assert (state.result, state.exit) == ("half", pytest.approx(388.01))


def test_the_euro_on_29_december():
    """A candle went above the middle of the box but closed below it: the sell went on and won."""
    euro = Signal(1, -1, OPENS, 1.06687, 1.067675, 1.0656625, 1.06842, 1.06693, 0.000006)
    path = [
        (1.06687, 1.06705, 1.06673, 1.06699),
        (1.06721, 1.06764, 1.06714, 1.06762),
        (1.06762, 1.06784, 1.06753, 1.06754),
        (1.06754, 1.06754, 1.06715, 1.06716),
        (1.06683, 1.06685, 1.06588, 1.06590),
    ]
    state = follow(euro, bars(*path[:3], spread=0.000006), State(), ENDS)
    assert state == State()
    state = follow(euro, bars(*path, spread=0.000006), State(), ENDS)
    assert (state.result, state.moved_at) == (None, OPENS + 5 * STEP)


# ------------------------------------------------------------------ after 1.5R
QUIET = bars(*[(103, 103.5, 102.5, 103)] * 15, start=OPENS - 15 * STEP)  # a usual range of 1


def test_the_usual_range_counts_jumps_between_candles():
    ran = (103, 108, 108, 108)
    alone = follow(BUY, bars(ran), State(), ENDS)
    assert alone.trail == 108  # nothing is known before it
    jump = follow(BUY, bars(ran), State(), ENDS, bars((103, 103, 103, 103), start=OPENS - STEP))
    assert jump.trail == 103  # 3 times 5 below the high is beyond the entry
    quiet = follow(BUY, bars(ran), State(), ENDS, QUIET)
    assert quiet.trail == pytest.approx(108 - 3 * (13 + 5) / 14)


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


def test_after_the_target_only_a_close_at_the_entry_ends_the_trade():
    path = [(103, 108, 103, 107.8), (108, 109, 105.9, 108.9)]
    assert follow(BUY, bars(*path), State(), ENDS, QUIET).result is None
    assert follow(BUY, bars(*path, (108, 109, 102, 108.9)), State(), ENDS, QUIET).result is None
    state = follow(BUY, bars(*path, (108, 109, 102, 102.4)), State(), ENDS, QUIET)
    assert (state.result, state.exit, state.r) == ("win", 102.4, pytest.approx(0.4))
    assert follow(BUY, bars(*path, (108, 109, 99, 108.9)), State(), ENDS, QUIET).result is None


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


def test_the_end_of_the_day_only_closes_a_share_that_reached_1r():
    quiet, one = (103, 103.5, 102.5, 103), (103, 106.2, 103, 105.5)

    def ends(ts):  # a day is two candles long here
        return OPENS + 2 * STEP * ((ts - OPENS) // (2 * STEP) + 1)

    def go(*path):
        return follow(BUY, bars(*path), State(), ends, QUIET, day_ends=True)

    assert go(*[quiet] * 6).result is None
    state = go(quiet, one)
    assert (state.result, state.ended_by, state.exit) == ("half", "session", 105.5)
    later = go(quiet, quiet, one, one)  # its second day is the last one
    assert (later.ended_by, later.closed_at) == ("session", OPENS + 4 * STEP)
    # The same when it is asked candle by candle.
    state = State()
    for n, bar in enumerate(bars(quiet, quiet, one, one)):
        state = follow(BUY, [bar], state, ends, bars(*[quiet] * n) or QUIET, day_ends=True)
    assert state == later


def test_the_emergency_stop_also_holds_after_1_5r():
    """The box is wide here, so that the stop at 3 ATR is not far from it."""
    path = bars((103, 108, 103, 107), (107, 107, 98.4, 107))
    state = follow(BUY, path, State(), ENDS, QUIET)
    assert (state.result, state.exit, state.r) == ("loss", 98.5, pytest.approx(-0.25))


def test_a_candle_is_not_closed_by_a_stop_that_it_moved_itself():
    # It closes further than 3 ATR below its own high, but the stop was still at the entry.
    path = [(103, 108, 103, 104), (104, 104.5, 103.8, 104)]
    state = follow(BUY, bars(path[0]), State(), ENDS, QUIET)
    assert (state.result, state.trail) == (None, pytest.approx(108 - 3 * (13 + 5) / 14))
    assert state.trail > 104
    # The next one closes beyond it too, and now it was there before.
    state = follow(BUY, bars(*path), State(), ENDS, QUIET)
    assert (state.result, state.exit, state.r) == ("win", 104, pytest.approx(2 / 3))


def test_a_jump_to_the_target_and_back_to_the_entry():
    state = follow(BUY, bars((103, 108, 102, 102)), State(), ENDS, QUIET)
    assert (state.result, state.exit, state.r) == ("win", 102, pytest.approx(1 / 3))


def test_a_sell_is_followed_on_the_prices_of_the_chart():
    path = [(97, 97, 91, 91.5), (91.5, 91.5, 80, 80.2)]
    state = follow(SELL, bars(*path, spread=0.5), State(), ENDS, QUIET)
    usual = (12 + 11.5 + 12 * 1) / 14  # the first one with its jump from 103
    stop = state.trail
    assert stop == pytest.approx(80 + 3 * usual)
    # Only the price to buy is above the stop here, which the chart does not show.
    below = (stop - 0.2, stop - 0.1, stop - 1, stop - 0.1)
    assert follow(SELL, bars(*path, below, spread=0.5), State(), ENDS, QUIET).result is None
    # A touch is not enough either.
    touch = (stop - 0.2, stop + 1, stop - 1, stop - 0.1)
    assert follow(SELL, bars(*path, touch, spread=0.5), State(), ENDS, QUIET).result is None
    beyond = (stop - 0.2, stop + 1, stop - 1, stop + 0.1)
    state = follow(SELL, bars(*path, beyond, spread=0.5), State(), ENDS, QUIET)
    assert (state.result, state.trail) == ("win", stop)
    assert state.exit == pytest.approx(stop + 0.6)  # it is bought back with the spread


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
    engine = Path(__file__).parents[2] / "engine/src/lib.rs"
    source = "".join(f.read_text(encoding="utf-8") for f in (Path(orb.__file__), engine))
    rules = hashlib.sha256(source.encode()).hexdigest()
    assert by_market()["rules"] == drawn()["rules"] == rules


def test_the_backtest_has_the_instruments_of_each_session():
    for key, rules in orb.SESSIONS.items():
        tested = by_market()[key]
        assert set(rules.symbols) <= tested.keys()
        for found in tested.values():
            for side in (found["buy"], found["sell"]):
                assert 0 <= side["halves"] <= side["wins"]
