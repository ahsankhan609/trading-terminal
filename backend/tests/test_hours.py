from datetime import UTC, datetime, timedelta

import pytest

from macro_terminal.candles import NEW_YORK
from macro_terminal.hours import SLOT, holiday, usual, why_closed


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


def week(opens: int, closes: int, days: range) -> dict[int, int]:
    """Minutes of the day in New York. A market that opens in the evening trades into the next."""
    return {
        (day * 1440 + minute) % (7 * 1440): 5
        for day in days
        for minute in range(opens, closes, SLOT)
    }


# As the candles of IC Markets show them.
FX = usual(week(17 * 60, 41 * 60, range(-1, 4)))  # from Sunday 17:00, without a break
GOLD = usual(week(18 * 60, 41 * 60, range(-1, 4)))
BRENT = usual(week(20 * 60, 41 * 60, range(4)) | week(18 * 60, 41 * 60, range(-1, 0)))
SHARE = usual(week(9 * 60 + 35, 16 * 60, range(5)))
CRYPTO = usual(week(0, 1440, range(7)))


@pytest.mark.parametrize(
    ("hours", "kind", "now", "reason", "opens"),
    [
        # Christmas 2025 was a Thursday, and these are the first candles after it.
        (GOLD, "metal", "2025-12-25 10:00", "Closed for Christmas", "2025-12-25 23:00"),
        (FX, "fx", "2025-12-25 10:00", "Closed for Christmas", "2025-12-25 22:00"),
        (BRENT, "energy", "2025-12-25 10:00", "Closed for Christmas", "2025-12-26 01:00"),
        (SHARE, "stock", "2025-12-25 16:00", "Closed for Christmas", "2025-12-26 14:35"),
        (GOLD, "metal", "2026-01-01 10:00", "Closed for New Year", "2026-01-01 23:00"),
        (GOLD, "metal", "2025-12-24 20:00", "Closed early before Christmas", "2025-12-25 23:00"),
        # In 2026 it is a Friday, so the weekend follows.
        (GOLD, "metal", "2026-12-25 09:00", "Closed for Christmas", "2026-12-27 23:00"),
        (FX, "fx", "2026-12-25 09:00", "Closed for Christmas", "2026-12-27 22:00"),
        (SHARE, "stock", "2026-12-25 09:00", "Closed for Christmas", "2026-12-28 14:35"),
        (GOLD, "metal", "2026-12-12 12:00", "Closed for the weekend", "2026-12-13 23:00"),
        (SHARE, "stock", "2026-12-11 22:00", "Closed for the weekend", "2026-12-14 14:35"),
        (GOLD, "metal", "2026-12-15 22:20", "Closed for the daily break", "2026-12-15 23:00"),
        (SHARE, "stock", "2026-12-15 22:00", "Closed until the next session", "2026-12-16 14:35"),
        # In summer New York is an hour closer to UTC.
        (GOLD, "metal", "2026-07-11 12:00", "Closed for the weekend", "2026-07-12 22:00"),
    ],
)
def test_reason_and_opening(hours, kind, now, reason, opens):
    found = why_closed(at(now), at(now) - timedelta(hours=3), hours, kind)
    assert found == (reason, at(opens))


def test_no_reason_while_it_should_trade():
    now = at("2026-12-15 12:00")
    assert why_closed(now, now - timedelta(minutes=5), GOLD, "metal") is None
    assert why_closed(at("2026-12-25 12:00"), now, CRYPTO, "crypto") is None


def test_a_new_instrument_has_no_hours_yet():
    assert usual({600: 1}) == frozenset()
    assert why_closed(at("2026-12-12 12:00"), at("2026-12-11 12:00"), frozenset(), "fx") is None


def test_a_holiday_week_does_not_change_the_usual_hours():
    slots = week(18 * 60, 41 * 60, range(-1, 4))
    thursday = {s for s in slots if s // 1440 == 3}
    assert usual({s: 4 if s in thursday else 5 for s in slots}) == GOLD


def test_currencies_trade_on_good_friday():
    day = datetime(2026, 4, 3, 12, tzinfo=NEW_YORK).date()
    assert holiday(day, "fx") is None
    assert holiday(day, "metal") == "Good Friday"
