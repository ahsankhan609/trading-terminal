"""Closed markets must not be reported as gaps, and real holes must be."""

from datetime import UTC, date, datetime, timedelta

import pytest

from macro_terminal.candles import NEW_YORK, STEPS
from macro_terminal.gaps import Gap, holidays, without_closures

HOUR = timedelta(hours=1)


def ny(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=NEW_YORK).astimezone(UTC)


def is_open(ts: datetime) -> bool:
    """Gold: Sunday 18:00 to Friday 17:00 in New York, closed for an hour every day at 17:00."""
    t = ts.astimezone(NEW_YORK)
    if t.weekday() == 5 or t.hour == 17:
        return False
    return t.hour >= 18 if t.weekday() == 6 else not (t.weekday() == 4 and t.hour >= 17)


def candles(start: str, end: str, step: timedelta, opened=is_open) -> list[datetime]:
    ts, stop, found = ny(start), ny(end), []
    while ts < stop:
        if opened(ts):
            found.append(ts)
        ts += step
    return found


def gaps_in(times: list[datetime], step: timedelta, **options) -> list[Gap]:
    found = [Gap(a + step, b) for a, b in zip(times, times[1:], strict=False) if b - a > step]
    return without_closures(found, step, times[0], times[-1], **options)


def without(times: list[datetime], start: str, end: str) -> list[datetime]:
    return [t for t in times if not ny(start) <= t < ny(end)]


@pytest.mark.parametrize("timeframe", ["5m", "30m", "1h"])
def test_weekends_and_daily_breaks_are_closures_in_every_season(timeframe):
    step = STEPS[timeframe]
    # Covers the March and November clock changes, and Labor Day.
    assert gaps_in(candles("2026-02-01", "2026-04-15", step), step) == []
    assert gaps_in(candles("2026-10-12", "2026-11-20", step), step) == []


@pytest.mark.parametrize("timeframe", ["5m", "30m", "1h"])
def test_the_longer_break_between_the_two_clock_changes(timeframe):
    step = STEPS[timeframe]
    times = candles("2018-02-20", "2018-04-10", step)
    for day in (12, 13, 14, 15, 19, 20, 21, 22):  # America changed on 11 March, Europe on the 25th
        times = without(times, f"2018-03-{day} 18:00", f"2018-03-{day} 19:00")
    assert gaps_in(times, step) == []
    longer = without(times, "2018-03-14 19:00", "2018-03-14 21:00")
    assert len(gaps_in(longer, step)) == 1


def test_a_real_hole_is_found_exactly():
    times = candles("2026-06-01", "2026-06-13", HOUR)
    holed = without(times, "2026-06-09 09:00", "2026-06-09 12:00")
    assert gaps_in(holed, HOUR) == [Gap(ny("2026-06-09 09:00"), ny("2026-06-09 12:00"))]


@pytest.mark.parametrize(
    ("start", "end"),
    [
        ("2026-06-09 13:00", "2026-06-09 22:00"),  # around the daily break
        ("2026-06-12 10:00", "2026-06-12 17:00"),  # up to the weekend
        ("2026-06-14 18:00", "2026-06-15 09:00"),  # after the weekend
        ("2026-06-04 00:00", "2026-06-24 00:00"),  # weeks, with weekends inside
    ],
)
def test_a_hole_that_touches_a_closure_is_not_hidden_by_it(start, end):
    times = candles("2026-05-04", "2026-07-02", HOUR)
    assert len(gaps_in(without(times, start, end), HOUR)) == 1


def test_a_single_missing_minute_is_found():
    minute = STEPS["1m"]
    times = candles("2026-06-08", "2026-06-11", minute)
    times.remove(ny("2026-06-09 03:07"))
    assert gaps_in(times, minute) == [Gap(ny("2026-06-09 03:07"), ny("2026-06-09 03:08"))]


def test_holidays_are_closures_but_a_hole_next_to_one_is_not():
    times = candles("2026-11-02", "2026-12-23", HOUR)
    thanksgiving = without(times, "2026-11-26 13:00", "2026-11-26 18:00")
    early_friday = without(thanksgiving, "2026-11-27 13:00", "2026-11-27 17:00")
    assert gaps_in(early_friday, HOUR) == []
    too_long = without(early_friday, "2026-11-24 09:00", "2026-11-27 02:00")
    assert len(gaps_in(too_long, HOUR)) == 1


def test_a_holiday_in_the_middle_of_the_week_with_one_candle_a_day():
    """Currencies before the 1990s: the 4-hour series has only the candle at 17:00."""
    step = STEPS["4h"]

    def opened(ts):
        t = ts.astimezone(NEW_YORK)
        return t.hour == 17 and t.weekday() not in (4, 5)

    times = candles("1977-10-10 17:00", "1977-12-20", timedelta(hours=1), opened)
    # A candle carries the next day's date: these are election day, Veterans Day and Thanksgiving.
    for day in ("1977-11-07", "1977-11-10", "1977-11-23"):
        times.remove(ny(f"{day} 17:00"))
    assert gaps_in(times, step, banks=True) == []
    times.remove(ny("1977-11-29 17:00"))
    assert len(gaps_in(times, step, banks=True)) == 1


def test_daily_candles():
    day = STEPS["1d"]
    times = candles("2026-01-05", "2026-04-01", day, lambda t: t.astimezone(NEW_YORK).weekday() < 5)
    good_friday_week = without(times, "2026-02-16", "2026-02-17")  # Presidents' Day
    assert gaps_in(good_friday_week, day) == []
    assert len(gaps_in(without(times, "2026-03-10", "2026-03-11"), day)) == 1


def test_a_market_that_is_open_seven_hours_a_day():
    def yields(ts: datetime) -> bool:
        t = ts.astimezone(NEW_YORK)
        return t.weekday() < 5 and 9 <= t.hour < 16

    times = candles("2026-05-04", "2026-06-13", HOUR, yields)
    assert gaps_in(times, HOUR) == []
    assert len(gaps_in(without(times, "2026-05-20", "2026-05-21"), HOUR)) == 1


def test_calculated_holidays():
    days = holidays(2026, banks=False)
    for day in ("04-03", "05-25", "07-03", "09-07", "11-26", "12-25"):
        assert date.fromisoformat(f"2026-{day}") in days
    assert date(2027, 7, 5) in holidays(2027, banks=False)  # the 4th is a Sunday
    assert date(2026, 11, 11) not in days
    assert date(2026, 11, 11) in holidays(2026, banks=True)


def test_closures_of_the_past():
    for day in ("1977-11-08", "1984-11-06", "1980-02-12", "1979-05-30", "1977-07-14"):
        assert date.fromisoformat(day) in holidays(int(day[:4]), banks=True)
    assert date(2001, 9, 13) in holidays(2001, banks=False)
    assert date(2026, 11, 3) not in holidays(2026, banks=True), "markets now open on election day"
