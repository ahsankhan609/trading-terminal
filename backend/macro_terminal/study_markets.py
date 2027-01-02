"""When each market of the predictions trades: when its day is over, and when the next one begins.

A prediction from the close of a day may be made until the next session begins, and not later. The
hours are those of the usual days. Holidays are found by looking: a day without prices was one.
Only those of gold, silver, oil and gas are known before, because they are the same few each year.
"""

from datetime import UTC, date, datetime, time, timedelta
from typing import NamedTuple, override
from zoneinfo import ZoneInfo

from .hours import holiday

UNTIL = time(8)  # UTC
SETTLED = timedelta(minutes=90)  # after the close, until Yahoo has the final prices everywhere


class Market(NamedTuple):
    zone: ZoneInfo
    opens: time
    closes: time

    def opening(self, day: date) -> datetime:
        return datetime.combine(day, self.opens, self.zone).astimezone(UTC)

    def closing(self, day: date) -> datetime:
        return datetime.combine(day, self.closes, self.zone).astimezone(UTC)

    def trades(self, day: date) -> bool:
        """False when it is known before that this day has no session."""
        return day.weekday() < 5

    def ready(self, day: date) -> datetime:
        return self.closing(day) + SETTLED

    def last_ready(self, now: datetime) -> datetime:
        """When the prices of the last trading day were ready."""
        day = now.astimezone(self.zone).date() + timedelta(days=1)
        while self.ready(day) > now or not self.trades(day):
            day -= timedelta(days=1)
        return self.ready(day)

    def next_ready(self, now: datetime) -> datetime:
        day = now.astimezone(self.zone).date() - timedelta(days=1)
        while self.ready(day) <= now or not self.trades(day):
            day += timedelta(days=1)
        return self.ready(day)

    def next_opening(self, day: date, read_at: datetime) -> datetime:
        """When the session after `day` begins, the last day that Yahoo had at `read_at`."""
        following = self._after(day)
        while self.ready(following) <= read_at:  # it is over, and had no prices: a holiday
            following = self._after(following)
        return self.opening(following)

    def _after(self, day: date) -> date:
        day += timedelta(days=1)
        while not self.trades(day):
            day += timedelta(days=1)
        return day


class AllDay(Market):
    """It trades day and night, but for a break after its close. The computer may be off in the
    night, so a prediction may still be made in the first hours of the next day. The models see
    only the prices until the close, and the page tells how late it was."""

    __slots__ = ()

    @override
    def opening(self, day: date) -> datetime:
        return datetime.combine(day, UNTIL, UTC)

    @override
    def trades(self, day: date) -> bool:
        return day.weekday() < 5 and holiday(day, "metal") is None  # oil and gas have the same


def _market(zone: str, opens: str, closes: str) -> Market:
    return Market(ZoneInfo(zone), time.fromisoformat(opens), time.fromisoformat(closes))


AMERICA = _market("America/New_York", "09:30", "16:00")
FRANKFURT = _market("Europe/Berlin", "09:00", "17:30")
GOODS = AllDay(ZoneInfo("America/New_York"), time(18), time(17))
HONG_KONG = _market("Asia/Hong_Kong", "09:30", "16:00")
MARKETS = {  # all others are American
    "DE40": FRANKFURT,
    "MidDE50": FRANKFURT,
    "TecDE30": FRANKFURT,
    "UK100": _market("Europe/London", "08:00", "16:30"),
    "F40": _market("Europe/Paris", "09:00", "17:30"),
    "ES35": _market("Europe/Madrid", "09:00", "17:30"),
    "IT40": _market("Europe/Rome", "09:00", "17:30"),
    "NETH25": _market("Europe/Amsterdam", "09:00", "17:30"),
    "SWI20": _market("Europe/Zurich", "09:00", "17:30"),
    "SE30": _market("Europe/Stockholm", "09:00", "17:30"),
    "NOR25": _market("Europe/Oslo", "09:00", "16:20"),
    "SA40": _market("Africa/Johannesburg", "09:00", "17:00"),
    "JP225": _market("Asia/Tokyo", "09:00", "15:30"),
    "HK50": HONG_KONG,
    "CHINAH": HONG_KONG,
    "AUS200": _market("Australia/Sydney", "10:00", "16:00"),
}


def market_of(kind: str, symbol: str) -> Market:
    if kind in ("metals", "energy"):
        return GOODS
    return MARKETS.get(symbol, AMERICA) if kind == "index" else AMERICA


def next_ready(now: datetime) -> datetime:
    """When the next of all these markets has final prices."""
    return min(m.next_ready(now) for m in {AMERICA, GOODS, *MARKETS.values()})
