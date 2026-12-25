"""Which events of the calendar matter to which instrument."""

import re
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from itertools import groupby

import asyncpg
from pydantic import BaseModel

from .events import Event, between

CURRENCIES = {"USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD", "CNY"}
# Indices of other countries, by the start of the names that brokers use.
INDICES = {
    "EUR": ("DE", "GER", "EU", "STOXX", "F40", "FR", "ES", "IT", "NETH"),
    "GBP": ("UK",),
    "JPY": ("JP",),
    "CHF": ("SWI", "CH2"),
    "CAD": ("CA6",),
    "AUD": ("AU",),
    "CNY": ("CHINA", "CN", "HK"),
}
ENERGY = re.compile(r"\b(EIA|OPEC|Baker Hughes|Crude Oil|Natural Gas)\b")

BEFORE = timedelta(days=8)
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
    def currencies(self) -> set[str]:
        if self.asset_class == "fx":
            return {self.symbol[:3], self.symbol[3:6]} & CURRENCIES
        own = set()
        if self.asset_class == "index":
            own = {c for c, starts in INDICES.items() if self.symbol.startswith(starts)}
        return {"USD"} | own  # American figures move everything


class Agenda(BaseModel):
    """What stands in the header of an instrument. Each is one moment, its main event first."""

    last: list[Event] = []
    next: list[Event] = []
    closed: list[Event] = []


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


def closes(instrument: Instrument, event: Event) -> bool:
    """Whether the event is a reason that the instrument trades less, or not at all."""
    kind, foreign = instrument.asset_class, len(instrument.currencies) > 1
    american = kind in ("stock", "fund") or (
        kind == "index" and not instrument.is_reference and not foreign
    )
    if event.kind == "market":
        return american
    if event.kind != "holiday" or american or kind == "crypto":
        return False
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


def choose(instrument: Instrument, events: list[Event], now: datetime) -> Agenda:
    moving = [e for e in events if moves(instrument, e)]
    over = moments(e for e in moving if e.at <= now and e.actual)
    coming = moments(e for e in moving if ends(e) > now and not e.actual)
    closed = moments(
        e for e in events if closes(instrument, e) and e.at - CLOSED_AHEAD <= now < ends(e)
    )
    return Agenda(
        last=over[-1] if over else [],
        next=coming[0] if coming else [],
        closed=closed[0] if closed else [],
    )


async def agenda(db: asyncpg.Pool, instrument: Instrument) -> Agenda:
    now = datetime.now(UTC)
    events = await between(db, now - BEFORE, now + AHEAD, sorted(instrument.currencies))
    return choose(instrument, events, now)


async def marks(db: asyncpg.Pool, instrument: Instrument, start: datetime) -> list[Event]:
    """The important events for a chart that begins at `start`, with the coming ones.

    The oldest first, and the main one first of those at the same time.
    """
    end = datetime.now(UTC) + 2 * AHEAD
    events = await between(db, start, end, sorted(instrument.currencies))
    found = moments(e for e in events if moves(instrument, e))
    return [e for moment in found for e in moment][-MOST_MARKS:]
