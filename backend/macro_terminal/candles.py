"""Candles, their timeframes, and the clocks they come in."""

from datetime import UTC, datetime, timedelta
from typing import NamedTuple
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")


class ServerClock(NamedTuple):
    """The clock of an MT5 server: the time in a zone, plus a fixed number of hours."""

    zone: ZoneInfo
    ahead: timedelta = timedelta()


# UTC+2 in winter and UTC+3 in summer, changing with America: the week opens at 00:00 all year.
# Other brokers change with Europe, on other dates.
ICMARKETS_CLOCK = ServerClock(NEW_YORK, timedelta(hours=7))

STEPS = {
    "1m": timedelta(minutes=1),
    "5m": timedelta(minutes=5),
    "15m": timedelta(minutes=15),
    "30m": timedelta(minutes=30),
    "1h": timedelta(hours=1),
    "4h": timedelta(hours=4),
    "1d": timedelta(days=1),
    "1w": timedelta(weeks=1),
}


class Candle(NamedTuple):
    ts: datetime  # open time, UTC
    open: float
    high: float
    low: float
    close: float
    volume: float | None
    spread: float | None


def server_to_utc(seconds: float, clock: ServerClock) -> datetime:
    """MT5's "timestamp" is the server's wall clock counted as if it were UTC."""
    wall = datetime.fromtimestamp(seconds, UTC) - clock.ahead
    return wall.replace(tzinfo=clock.zone).astimezone(UTC)


def utc_to_server(ts: datetime, clock: ServerClock) -> int:
    wall = ts.astimezone(clock.zone).replace(tzinfo=UTC) + clock.ahead
    return int(wall.timestamp())
