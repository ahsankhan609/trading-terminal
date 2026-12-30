from datetime import UTC, date, datetime, timedelta

import pytest

from macro_terminal.orb import ORB_ASIA, STEP, Bar, Signal, State, follow, session, signals_of

DAY = date(2026, 12, 16)
OPENS = session(DAY)[0]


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
    assert follow(first, bars(FLAT, UP, start=first.at), State()).result is None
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
        (BUY, [(103, 107.5, 102, 107)], "win", 107.5, 1.5),
        (BUY, [(109, 110, 108, 109)], "win", 109, 2),  # and above the target
        (BUY, [(103, 108, 99, 104)], "loss", 100, -1),  # both in one candle: the stop counts
        (BUY, [(103, 106, 103, 105), (105, 105, 102, 104)], "even", 103, 0),
        (BUY, [(103, 106, 102, 102.5)], "even", 103, 0),
        (BUY, [(103, 106, 103, 105), (101, 101, 101, 101)], "loss", 101, -2 / 3),  # a gap
        (BUY, [(103, 105.9, 102, 103)], None, None, None),
        (SELL, [(97, 99.4, 96, 97)], None, None, None),
        (SELL, [(97, 99.5, 96, 97)], "loss", 100, -1),  # with the spread it is at the stop
        (SELL, [(97, 97, 92.1, 93)], None, None, None),
        (SELL, [(97, 97, 92, 93)], "win", 92.5, 1.5),
    ],
)
def test_how_a_trade_ends(signal, prices, result, price, r):
    state = follow(signal, bars(*prices, spread=signal.spread), State())
    assert (state.result, state.exit) == (result, price)
    assert state.r == (None if r is None else pytest.approx(r))


def test_it_goes_on_where_it_stopped():
    path = bars((103, 106, 103, 105), (105, 106, 104, 105), (105, 105, 102, 104))
    state = State()
    for bar in path:
        state = follow(BUY, [bar], state)
        if state.result:
            break
    assert state == follow(BUY, path, State())
    assert state.moved_at == OPENS + STEP
    assert state.closed_at == OPENS + timedelta(minutes=15)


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
