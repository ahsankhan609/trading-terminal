"""Which events of the calendar matter to which instrument."""

import re
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta, tzinfo
from itertools import groupby
from zoneinfo import ZoneInfo

import asyncpg
from pydantic import BaseModel

from .events import Event, between

CURRENCIES = {"USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD", "CNY"}
# Indices of other countries, by the start of the names that brokers use. EU is the whole euro area.
INDICES = {
    "DE": ("DE", "GER", "MidDE", "TecDE"),
    "EU": ("EU", "STOXX"),
    "FR": ("F40", "FR"),
    "ES": ("ES",),
    "IT": ("IT",),
    "NL": ("NETH",),
    "GB": ("UK",),
    "JP": ("JP",),
    "CH": ("SWI", "CH2"),
    "CA": ("CA6",),
    "AU": ("AU",),
    "CN": ("CHINA", "CN"),
    "HK": ("HK",),
    "SE": ("SE",),
    "NO": ("NOR",),
    "ZA": ("SA",),
}
# Shares of other countries, by the end of their name at IC Markets.
SHARES = {
    "MAD": "ES",
    "ETR": "DE",
    "PAR": "FR",
    "AMS": "NL",
    "IT": "IT",
    "BR": "BE",
    "HE": "FI",
    "VI": "AT",
    "LSE": "GB",
    "SWX": "CH",
    "TO": "CA",
    "V": "CA",
    "TSE": "JP",
    "HK": "HK",
    "DK": "DK",
    "OL": "NO",
    "PL": "PL",
    "AD": "AE",
    "DU": "AE",
}
EURO = {"DE", "FR", "ES", "IT", "NL", "BE", "FI", "AT"}
# The currency of a country, where the calendar has it. Hong Kong moves with China.
MONEY = dict.fromkeys(EURO | {"EU"}, "EUR") | {
    "GB": "GBP",
    "JP": "JPY",
    "CH": "CHF",
    "CA": "CAD",
    "AU": "AUD",
    "CN": "CNY",
    "HK": "CNY",
}
# Forex Factory names no country, only its titles do.
ADJECTIVES = {
    "German": "DE",
    "French": "FR",
    "Italian": "IT",
    "Spanish": "ES",
    "Dutch": "NL",
    "Belgian": "BE",
    "Finnish": "FI",
    "Austrian": "AT",
    "Greek": "GR",
    "Irish": "IE",
    "Portuguese": "PT",
}
ENERGY = re.compile(r"\b(EIA|OPEC|Baker Hughes|Crude Oil|Natural Gas)\b")
# Bets of large traders on one market. They say little about any other.
POSITIONS = re.compile(r"CFTC (.+) Non-Commercial Net Positions")
MARKETS = {
    "Gold": ("GOLD", "XAUUSD"),
    "Silver": ("SILVER", "XAGUSD"),
    "Crude Oil": ("BRENT", "XBRUSD", "WTI", "XTIUSD"),
    "Natural Gas": ("XNGUSD",),
    "S&P 500": ("US500",),
    "Nasdaq 100": ("US100", "USTEC"),
}

BEFORE = timedelta(days=2)  # today began less than this ago, in every time zone
AHEAD = timedelta(days=15)
CLOSED_AHEAD = timedelta(days=3)  # on a Friday, the holiday of the Monday after it is known
DAY = timedelta(days=1)
AFTER_CLOSE = timedelta(hours=6)  # so long an early close explains why nothing moves
MOST_MARKS = 2000

# The first of these stands for all events of the same minute.
MAIN = [
    re.compile(pattern)
    for pattern in (
        r".*Interest Rate Decision",
        r"Nonfarm Payrolls",
        r"(Tokyo )?CPI.* y/y",
        r"Core CPI m/m",
        r"Core PCE .*y/y",
        r"GDP [qm]/[qm]",
        r"Retail Sales m/m",
        r"PPI m/m",
        r"ISM .*PMI",
        r".* m/m",
    )
]


class Instrument(BaseModel):
    symbol: str
    asset_class: str
    is_reference: bool = False

    @property
    def country(self) -> str | None:
        """Where an index or a share is at home, when that is not the United States."""
        if self.asset_class == "index":
            return next((c for c, s in INDICES.items() if self.symbol.startswith(s)), None)
        if self.asset_class in ("stock", "fund"):
            _, dot, exchange = self.symbol.rpartition(".")
            return SHARES.get(exchange) if dot else None
        return None

    @property
    def currencies(self) -> set[str]:
        if self.asset_class == "fx":
            return {self.symbol[:3], self.symbol[3:6]} & CURRENCIES
        own = {MONEY[self.country]} if self.country in MONEY else set()
        return {"USD"} | own  # American figures move everything


class Agenda(BaseModel):
    """What stands in the header of an instrument."""

    today: list[Event] = []  # all of today by time, what is over too
    next: list[list[Event]] = []  # one moment for each currency that is done for today
    closed: list[Event] = []  # one moment, its main event first


async def instruments(db: asyncpg.Pool, symbol: str | None = None) -> list[Instrument]:
    """One instrument, or the watchlist."""
    rows = await db.fetch(
        "SELECT symbol, asset_class, is_reference FROM instruments"
        " WHERE CASE WHEN $1::text IS NULL THEN in_watchlist ELSE symbol = $1 END"
        " ORDER BY sort_order",
        symbol,
    )
    return [Instrument(**r) for r in rows]


def moves(instrument: Instrument, event: Event) -> bool:
    """Whether the price of the instrument usually reacts to this event."""
    if event.kind == "earnings":
        return instrument.symbol in event.symbols
    if event.kind in ("holiday", "market") or event.importance != "high":
        return False
    if ENERGY.search(event.title) and instrument.asset_class != "energy":
        return False
    return event.currency in instrument.currencies


def lists(instrument: Instrument, event: Event) -> bool:
    """Whether the header of the instrument shows this event. It shows more than what `moves`."""
    if event.kind == "earnings":
        return instrument.symbol in event.symbols
    if event.kind in ("holiday", "market") or event.importance not in ("high", "medium"):
        return False
    if ENERGY.search(event.title) and instrument.asset_class != "energy":
        return False
    if found := POSITIONS.fullmatch(event.title):
        return _bets_on(instrument, found[1])
    if event.currency not in instrument.currencies:
        return False
    if instrument.country and event.currency == "USD":
        return event.importance == "high"  # abroad, only the big American figures count
    if instrument.country in EURO and event.currency == "EUR":
        return _of_home(instrument.country, event)
    return True


def _bets_on(instrument: Instrument, market: str) -> bool:
    if market in CURRENCIES:
        return instrument.asset_class == "fx" and market in instrument.currencies
    return instrument.symbol in MARKETS.get(market, ())


def _of_home(country: str, event: Event) -> bool:
    """Whether a euro event is of this country or of the whole area, not of a neighbour."""
    if event.countries:
        return bool({country, "EU"} & set(event.countries))
    return ADJECTIVES.get(event.title.partition(" ")[0], country) == country


def closes(instrument: Instrument, event: Event) -> bool:
    """Whether the event is a reason that the instrument trades less, or not at all."""
    kind, country = instrument.asset_class, instrument.country
    american = not country and (
        kind in ("stock", "fund") or (kind == "index" and not instrument.is_reference)
    )
    if event.kind == "market":
        return american
    if event.kind != "holiday" or american or kind == "crypto":
        return False
    if country and country != "EU":  # the exchange rests only on the holidays of its country
        return country in event.countries
    if country:
        return event.currency == "EUR"
    return event.currency in instrument.currencies


def ends(event: Event) -> datetime:
    """Until when it is still worth showing as something of now."""
    if event.whole_day:
        return event.at + DAY
    return event.at + AFTER_CLOSE if event.kind == "market" else event.at


def _rank(event: Event) -> int:
    return next((n for n, p in enumerate(MAIN) if p.fullmatch(event.title)), len(MAIN))


def moments(events: Iterable[Event]) -> list[list[Event]]:
    """The events that happen at the same time together, the main one first."""
    ordered = sorted(events, key=lambda e: e.at)
    return [sorted(group, key=_rank) for _, group in groupby(ordered, key=lambda e: e.at)]


def _day(event: Event, zone: tzinfo) -> date:
    """The day on which the reader sees it. A whole day is the same date everywhere."""
    return (event.at if event.whole_day else event.at.astimezone(zone)).date()


def choose(instrument: Instrument, events: list[Event], now: datetime, zone: tzinfo) -> Agenda:
    def order(e: Event) -> tuple[datetime, bool, bool, int]:
        return e.at, instrument.country not in e.countries, e.currency == "USD", _rank(e)

    today = now.astimezone(zone).date()
    listed = sorted((e for e in events if lists(instrument, e)), key=order)
    now_on = [e for e in listed if _day(e, zone) == today]
    busy = {e.currency for e in now_on if ends(e) > now and not e.actual}
    later = [e for e in listed if _day(e, zone) > today and ends(e) > now and not e.actual]
    coming = [
        moments(own)[0]
        for currency in instrument.currencies - busy
        if (own := [e for e in later if e.currency == currency])
    ]
    closed = moments(
        e for e in events if closes(instrument, e) and e.at - CLOSED_AHEAD <= now < ends(e)
    )
    return Agenda(
        today=now_on,
        next=sorted(coming, key=lambda moment: order(moment[0])),
        closed=closed[0] if closed else [],
    )


async def agenda(db: asyncpg.Pool, instrument: Instrument, timezone: str) -> Agenda:
    now = datetime.now(UTC)
    currencies = sorted(instrument.currencies)
    events = await between(db, now - BEFORE, now + AHEAD, currencies, medium=True)
    return choose(instrument, events, now, ZoneInfo(timezone))


async def marks(db: asyncpg.Pool, instrument: Instrument, start: datetime) -> list[Event]:
    """The important events for a chart that begins at `start`, with the coming ones.

    The oldest first, and the main one first of those at the same time.
    """
    end = datetime.now(UTC) + 2 * AHEAD
    events = await between(db, start, end, sorted(instrument.currencies))
    found = moments(e for e in events if moves(instrument, e))
    return [e for moment in found for e in moment][-MOST_MARKS:]
