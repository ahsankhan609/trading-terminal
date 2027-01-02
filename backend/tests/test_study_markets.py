from datetime import UTC, date, datetime, timedelta

import pytest

from macro_terminal.study import INDICES
from macro_terminal.study_markets import (
    AMERICA,
    FRANKFURT,
    GOODS,
    MARKETS,
    market_of,
    next_ready,
)


def utc(*parts):
    return datetime(*parts, tzinfo=UTC)


def test_prices_are_final_after_the_close_in_summer_and_winter():
    assert AMERICA.ready(date(2026, 12, 24)) == utc(2026, 12, 24, 22, 30)
    assert AMERICA.ready(date(2026, 7, 6)) == utc(2026, 7, 6, 21, 30)
    friday = utc(2026, 12, 25, 22, 30)
    assert AMERICA.last_ready(utc(2026, 12, 27, 9)) == friday
    assert AMERICA.last_ready(friday) == friday
    assert AMERICA.last_ready(friday - timedelta(minutes=1)) == friday - timedelta(days=1)
    assert AMERICA.next_ready(friday) == friday + timedelta(days=3)


@pytest.mark.parametrize(
    ("day", "read_at", "opens"),
    [
        (date(2026, 12, 22), utc(2026, 12, 22, 19), utc(2026, 12, 23, 8)),
        (date(2026, 12, 18), utc(2026, 12, 18, 19), utc(2026, 12, 21, 8)),
        # Read on the 26th, and there were no prices of the 24th and 25th: these were holidays.
        (date(2026, 12, 23), utc(2026, 12, 26, 14), utc(2026, 12, 28, 8)),
        # Read on the evening before: nobody knows yet that the 24th has no session.
        (date(2026, 12, 23), utc(2026, 12, 23, 19), utc(2026, 12, 24, 8)),
    ],
)
def test_the_next_session_after_weekends_and_holidays(day, read_at, opens):
    assert FRANKFURT.next_opening(day, read_at) == opens


@pytest.mark.parametrize(
    ("day", "opens"),
    [
        (date(2026, 12, 31), utc(2027, 1, 4, 8)),  # New Year on a Friday
        (date(2026, 12, 24), utc(2026, 12, 28, 8)),
        (date(2026, 4, 2), utc(2026, 4, 6, 8)),  # Good Friday
        (date(2026, 11, 25), utc(2026, 11, 26, 8)),  # Thanksgiving is only shorter
    ],
)
def test_gold_and_oil_know_their_holidays_before(day, opens):
    """The newest price is all that is known of IC Markets, and a holiday has none."""
    assert GOODS.next_opening(day, GOODS.closing(day)) == opens


def test_gold_waits_for_no_prices_on_a_holiday():
    assert GOODS.last_ready(utc(2027, 1, 2, 5)) == utc(2026, 12, 31, 23, 30)
    assert GOODS.next_ready(utc(2027, 1, 1, 5)) == utc(2027, 1, 4, 23, 30)


def test_every_index_has_its_own_clock():
    known = {symbol for symbol, *_ in INDICES}
    assert set(MARKETS) <= known
    american = known - set(MARKETS)
    assert american == {"US500", "USTEC", "US30", "US2000", "CA60"}
    assert market_of("share", "HK50") == AMERICA, "a share can have any name"
    for symbol in known:
        market, day = market_of("index", symbol), date(2026, 6, 10)
        assert market.opening(day) < market.ready(day) < market.opening(day) + timedelta(hours=12)


def test_the_next_market_to_close():
    assert next_ready(utc(2026, 12, 26, 12)) < utc(2026, 12, 28, 8), "in Asia"
    assert next_ready(utc(2026, 12, 28, 20)) == utc(2026, 12, 28, 22, 30), "New York"
