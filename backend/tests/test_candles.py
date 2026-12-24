from datetime import UTC, datetime, timedelta

import pytest

from macro_terminal.candles import ICMARKETS_CLOCK, NEW_YORK, server_to_utc, utc_to_server


def server(text: str) -> int:
    """What MT5 returns for a time on its own clock."""
    return int(datetime.fromisoformat(text).replace(tzinfo=UTC).timestamp())


@pytest.mark.parametrize(
    ("wall", "utc"),
    [
        ("2026-12-24 13:13", "2026-12-24 11:13"),  # winter: UTC+2
        ("2026-07-01 15:00", "2026-07-01 12:00"),  # summer: UTC+3
        # Between the American and the European change the server already follows America.
        ("2026-03-06 23:59", "2026-03-06 21:59"),
        ("2026-03-09 00:00", "2026-03-08 21:00"),
        ("2026-10-26 00:00", "2026-10-25 21:00"),
        ("2026-11-02 00:00", "2026-11-01 22:00"),
    ],
)
def test_server_time_to_utc_and_back(wall, utc):
    expected = datetime.fromisoformat(utc).replace(tzinfo=UTC)
    assert server_to_utc(server(wall), ICMARKETS_CLOCK) == expected
    assert utc_to_server(expected, ICMARKETS_CLOCK) == server(wall)


def test_icmarkets_changes_its_clock_with_america():
    """Its week opens at 00:00 all year, also between the American and the European change."""
    for wall in (
        "2026-01-12",
        "2026-03-09",
        "2026-03-16",
        "2026-07-06",
        "2026-10-26",
        "2026-11-02",
    ):
        opens = server_to_utc(server(wall), ICMARKETS_CLOCK)
        assert opens.astimezone(NEW_YORK).strftime("%a %H:%M") == "Sun 17:00"


def test_every_weekday_midnight_since_1971_survives_the_round_trip():
    clock = ICMARKETS_CLOCK
    day = datetime(1971, 1, 4, tzinfo=UTC)
    while day.year < 2027:
        assert utc_to_server(server_to_utc(day.timestamp(), clock), clock) == day.timestamp()
        day += timedelta(days=1)
