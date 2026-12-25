"""How markets move together, how they react to American figures, and what each month usually did.

All of it is measured from the prices in the database. Nothing here is a forecast.
"""

from bisect import bisect_right
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from math import sqrt
from statistics import median

import asyncpg
from pydantic import BaseModel

from .calendar_alerts import by_luck
from .events import CANDLE, REACTION, start_of_candle
from .figures_list import BY_ID
from .macro import Points, points_of

WINDOWS = (20, 60, 250)  # trading days: a month, a quarter, a year
ROLLING = 60
LONGEST_GAP = 5  # days between two closes, over a holiday
FEWEST = 10  # releases, or years, or an average says nothing
CHANGED = 0.45  # so far a month from the year before is worth a mark
LUCK = 0.05
AROUND = (-2, -1, 1, 2)  # days beside a release, to know what is usual

# With the instruments of the watchlist. Yields are compared by their change, prices in percent.
OTHERS = ["DFII10", "DGS2", "^VIX", "BAMLH0A0HYM2"]
SHORT = {
    "DFII10": "Real yield",
    "DGS2": "US 2-year",
    "^VIX": "VIX",
    "BAMLH0A0HYM2": "Credit spread",
}
SINCE = datetime(2023, 3, 20, tzinfo=UTC)  # the first 15-minute candle of IC Markets
RELEASES = [
    "Nonfarm Payrolls",
    "Unemployment Rate",
    "Average Hourly Earnings m/m",
    "CPI m/m",
    "Core CPI m/m",
    "PPI m/m",
    "Core PCE Price Index m/m",
    "Retail Sales m/m",
    "GDP q/q",
    "ISM Manufacturing PMI",
    "ISM Non-Manufacturing PMI",
    "ADP Nonfarm Employment Change",
    "JOLTS Job Openings",
    "Initial Jobless Claims",
    "EIA Crude Oil Stocks Change",
]
# Daily candles start at midnight of the broker, which is up to three hours before midnight UTC.
DAY = "(c.ts + interval '3 hours')::date"


class Name(BaseModel):
    id: str
    name: str


class Pair(BaseModel):
    a: str
    b: str
    values: list[float | None]  # one for each window
    changed: bool  # the last month is very different from the last year


class Relations(BaseModel):
    windows: list[int]
    names: list[Name]
    pairs: list[Pair]
    day: date | None


class Impact(BaseModel):
    """The hour after a release whose result was not the forecast."""

    symbol: str
    release: str
    count: int
    average: float  # percent, as if each result had been above the forecast
    up: int  # how many times the price went that way
    usual: float | None  # the size of the move in the same hour of other days
    typical: float  # and in the hour after these releases
    chance: bool  # luck alone explains it


class Impacts(BaseModel):
    symbols: list[str]
    releases: list[str]
    found: list[Impact]


class Month(BaseModel):
    month: int
    count: int  # years
    average: float
    middle: float
    up: int
    chance: bool


class Season(BaseModel):
    symbol: str
    source: str
    first: int  # year
    months: list[Month]
    now: float | None  # the change of this month until now


class Part(BaseModel):
    source: str
    points: Points


def is_luck(hits: int, count: int) -> bool:
    return by_luck(max(hits, count - hits), count) > LUCK


# --------------------------------------------------------------------------- together
async def closes(
    db: asyncpg.Pool, symbols: list[str] | None, since: date | None = None
) -> dict[str, Points]:
    """The closes of the days of some instruments, or of the watchlist, without weekends."""
    rows = await db.fetch(
        f"SELECT i.symbol, {DAY}, c.bid_close FROM instruments i JOIN candles c"  # noqa: S608
        " ON c.instrument_id = i.id AND c.timeframe = '1d'"
        " WHERE CASE WHEN $1::text[] IS NULL THEN i.in_watchlist ELSE i.symbol = ANY($1) END"
        " AND c.ts > coalesce($2::date, '1900-01-01') ORDER BY i.sort_order, c.ts",
        symbols,
        since,
    )
    found: dict[str, Points] = defaultdict(list)
    for symbol, day, close in rows:
        if day.weekday() < 5:
            found[symbol].append((day, float(close)))
    return found


def changes(points: Points, in_percent: bool) -> dict[date, float]:
    found = {}
    for (last, before), (day, value) in zip(points, points[1:], strict=False):
        if (day - last).days <= LONGEST_GAP and (before > 0 or not in_percent):
            found[day] = (value / before - 1) * 100 if in_percent else value - before
    return found


def correlation(pairs: list[tuple[float, float]]) -> float | None:
    n = len(pairs)
    if n < 2:
        return None
    a, b = sum(x for x, _ in pairs) / n, sum(y for _, y in pairs) / n
    together = sum((x - a) * (y - b) for x, y in pairs)
    size = sqrt(sum((x - a) ** 2 for x, _ in pairs) * sum((y - b) ** 2 for _, y in pairs))
    return together / size if size else None


async def daily_moves(
    db: asyncpg.Pool, ids: list[str] | None, since: date
) -> dict[str, dict[date, float]]:
    """The daily changes of instruments and figures, by the day."""
    symbols = None if ids is None else [i for i in ids if i not in OTHERS]
    rates = {r["symbol"] for r in await db.fetch("SELECT symbol FROM instruments"
        " WHERE asset_class = 'rate'")}  # fmt: skip
    found = {
        symbol: changes(points, symbol not in rates)
        for symbol, points in (await closes(db, symbols, since)).items()
    }
    for id in OTHERS if ids is None else [i for i in ids if i in OTHERS]:
        points, _ = await points_of(db, BY_ID[id])
        found[id] = changes([p for p in points if p[0] >= since], id == "^VIX")
    return found


async def relations(db: asyncpg.Pool) -> Relations:
    moves = await daily_moves(db, None, date.today() - timedelta(days=WINDOWS[-1] * 2))
    names = [Name(id=id, name=SHORT.get(id, id.split(".")[0])) for id in moves]
    pairs = []
    ids = list(moves)
    for n, a in enumerate(ids):
        for b in ids[n + 1 :]:
            days = sorted(moves[a].keys() & moves[b].keys())
            both = [(moves[a][d], moves[b][d]) for d in days]
            values = [correlation(both[-w:]) if len(both) >= w else None for w in WINDOWS]
            month, _, year = values
            pairs.append(
                Pair(
                    a=a,
                    b=b,
                    values=values,
                    changed=month is not None and year is not None and abs(month - year) > CHANGED,
                )
            )
    newest = max((max(m) for m in moves.values() if m), default=None)
    return Relations(windows=list(WINDOWS), names=names, pairs=pairs, day=newest)


async def relation(db: asyncpg.Pool, a: str, b: str) -> Points:
    """The correlation of the 60 days before each day."""
    moves = await daily_moves(db, [a, b], date(2000, 1, 1))
    if a not in moves or b not in moves:
        return []
    days = sorted(moves[a].keys() & moves[b].keys())
    both = [(moves[a][d], moves[b][d]) for d in days]
    found = []
    for n in range(ROLLING, len(days) + 1):
        value = correlation(both[n - ROLLING : n])
        if value is not None:
            found.append((days[n - 1], value))
    return found


# --------------------------------------------------------------------------- reactions
async def impacts(db: asyncpg.Pool) -> Impacts:
    rows = await db.fetch(
        "SELECT e.name, v.event_time, coalesce(v.actual, f.actual)"
        " - coalesce(v.forecast, g.forecast) AS surprise"
        " FROM calendar_events e JOIN calendar_values v ON v.event_id = e.id"
        " LEFT JOIN calendar_fills f ON f.value_id = v.id"
        " LEFT JOIN calendar_forecasts g ON g.value_id = v.id"
        " WHERE e.currency = 'USD' AND e.name = ANY($1) AND v.gone_at IS NULL"
        " AND v.event_time >= $2 AND v.event_time < now() - interval '1 hour'",
        RELEASES,
        SINCE,
    )
    releases: dict[str, dict[datetime, int]] = defaultdict(dict)
    for name, at, surprise in rows:
        if surprise is not None and round(surprise, 9):
            releases[name][start_of_candle(at)] = 1 if surprise > 0 else -1
    starts = {t for times in releases.values() for t in times}
    around = {t + timedelta(days=d) for t in starts for d in AROUND} - starts
    ends = REACTION - CANDLE
    moves: dict[str, dict[datetime, float]] = defaultdict(dict)
    candles = await db.fetch(
        "SELECT i.symbol, c.ts, c.bid_open, c.bid_close FROM instruments i JOIN candles c"
        " ON c.instrument_id = i.id AND c.timeframe = '15m' AND c.ts = ANY($1)"
        " WHERE i.in_watchlist ORDER BY i.sort_order",
        list({t + e for t in starts | around for e in (timedelta(), ends)}),
    )
    prices = {(symbol, ts): (opened, closed) for symbol, ts, opened, closed in candles}
    for (symbol, ts), (opened, _) in prices.items():
        last = prices.get((symbol, ts + ends))
        if last and opened > 0 and (ts in starts or ts in around):
            moves[symbol][ts] = float(last[1] / opened - 1) * 100
    found = []
    for symbol, by_time in moves.items():
        for name in RELEASES:
            signed = [side * by_time[t] for t, side in releases[name].items() if t in by_time]
            if len(signed) < FEWEST:
                continue
            up = sum(m > 0 for m in signed)
            hours = {(t + timedelta(days=d)) for t in releases[name] for d in AROUND} - starts
            others = [abs(by_time[t]) for t in hours if t in by_time]
            found.append(
                Impact(
                    symbol=symbol,
                    release=name,
                    count=len(signed),
                    average=sum(signed) / len(signed),
                    up=up,
                    usual=median(others) if len(others) >= FEWEST else None,
                    typical=median(abs(m) for m in signed),
                    chance=is_luck(up, len(signed)),
                )
            )
    shown = {i.release for i in found}
    return Impacts(
        symbols=list(dict.fromkeys(i.symbol for i in found)),
        releases=[r for r in RELEASES if r in shown],
        found=found,
    )


# ------------------------------------------------------------------------------ months
SOURCES = {".MQ": "MetaQuotes", ".YAHOO": "Yahoo Finance"}


async def _sources(db: asyncpg.Pool, symbol: str) -> list[tuple[str, str]]:
    """The rows with daily prices of an instrument, its own first, and what to call them."""
    rows = await db.fetch(
        "SELECT symbol, feed, yfinance_symbol FROM instruments WHERE symbol = ANY($1)",
        [symbol, *(symbol + end for end in SOURCES)],
    )
    found = []
    for row in sorted(rows, key=lambda r: len(r["symbol"])):
        end = row["symbol"].removeprefix(symbol)
        yahoo = end == ".YAHOO" or (not end and row["feed"] == "yahoo")
        name = "Yahoo Finance" if yahoo else SOURCES.get(end, "IC Markets")
        if yahoo and (row["yfinance_symbol"] or "").endswith("=F"):
            name += " futures"
        found.append((row["symbol"], name))
    return found


async def season(db: asyncpg.Pool, symbol: str) -> Season | None:
    """What each month did, from the one source that goes back furthest."""
    sources = await _sources(db, symbol)
    prices = await closes(db, [s for s, _ in sources])
    if not prices:
        return None
    longest = min(prices, key=lambda s: prices[s][0][0])
    last: dict[tuple[int, int], float] = {(d.year, d.month): v for d, v in prices[longest]}
    keys = sorted(last)
    this = (date.today().year, date.today().month)
    moves: dict[int, list[float]] = defaultdict(list)
    now = None
    for before, key in zip(keys, keys[1:], strict=False):
        if (key[0] * 12 + key[1]) - (before[0] * 12 + before[1]) != 1 or last[before] <= 0:
            continue
        move = (last[key] / last[before] - 1) * 100
        if key == this:
            now = move
        else:
            moves[key[1]].append(move)
    return Season(
        symbol=symbol,
        source=dict(sources)[longest],
        first=keys[0][0],
        now=now,
        months=[
            Month(
                month=month,
                count=len(values),
                average=sum(values) / len(values),
                middle=median(values),
                up=sum(v > 0 for v in values),
                chance=len(values) < FEWEST or is_luck(sum(v > 0 for v in values), len(values)),
            )
            for month, values in sorted(moves.items())
        ],
    )


async def price(db: asyncpg.Pool, symbol: str, since: date | None) -> list[Part]:
    """Daily closes to draw over a figure. Older sources continue, each as a part of its own."""
    sources = await _sources(db, symbol)
    prices = await closes(db, [s for s, _ in sources], since)
    parts: list[Part] = []
    for own, name in sources:
        points = prices.get(own, [])
        if parts:
            points = points[: bisect_right(points, parts[-1].points[0][0], key=lambda p: p[0]) - 1]
        if points:
            parts.append(Part(source=name, points=points))
    return parts
