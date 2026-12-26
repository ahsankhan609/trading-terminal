"""Candles for the charts, one page at a time."""

import calendar
from datetime import UTC, datetime, time, timedelta
from typing import Literal, NamedTuple

import asyncpg
from pydantic import BaseModel

from .candles import ICMARKETS_CLOCK, NEW_YORK, STEPS, server_to_utc, utc_to_server

Timeframe = Literal[
    "1m", "2m", "3m", "5m", "10m", "15m", "30m", "1h", "2h", "4h", "6h", "12h", "1d", "1w", "1mo"
]
# Timeframes that no source supplies. The database builds these from the 1m and daily candles.
VIEWS = {"2m": "candles_2m", "3m": "candles_3m", "1mo": "candles_1mo"}
# These are put together here, from longer candles, because those reach back many more years.
BUILT = {"10m": ("5m", 2), "2h": ("1h", 2), "6h": ("1h", 6), "12h": ("1h", 12)}
LOADED_AS = {tf: base for tf, (base, _) in BUILT.items()} | {"2m": "1m", "3m": "1m", "1mo": "1d"}

# Trading days end at 17:00 in New York. The index with the 10-year yield stops earlier.
DAY_ENDS = {"rate": time(15)}

# Rows with candles from other sources for the years before, such as GOLD.MQ. The first one that
# has candles goes first, and the next one continues where that ends.
OLDER_SOURCES = {".MQ": "MetaQuotes", ".YAHOO": "Yahoo Finance"}

# How much longer candles take than their number says: markets close at night and at weekends.
CLOSED = 1.6
LONG_WEEKEND = timedelta(days=10)


class Bar(NamedTuple):
    time: int  # seconds since 1970
    open: float
    high: float
    low: float
    close: float
    volume: float | None


class Older(BaseModel):
    """The candles before `until` come from another source. Sources are never mixed."""

    source: str
    until: int


class Page(BaseModel):
    bars: list[Bar]  # oldest first
    older: list[Older] = []  # where the source changes, newest first
    closes_at: int | None = None  # when the newest candle is finished


async def page(
    db: asyncpg.Pool,
    instrument: asyncpg.Record,
    timeframe: Timeframe,
    before: datetime | None,
    limit: int,
) -> Page:
    """The newest candles that start before `before`."""
    id = instrument["id"]
    rows = await _fetch(db, id, timeframe, before, limit + 1)
    if len(rows) > limit:
        found, older = rows[-limit:], []
    else:  # this is the start of what the source has
        found, older = await _with_older(db, instrument, timeframe, before, limit, rows)
    closes_at = None
    if rows and before is None:
        # A candle of the older source is never the newest one.
        found[-1] = await _brought_up_to_date(db, id, timeframe, found[-1])
        end = closes(rows[-1].time, timeframe, instrument["asset_class"])
        closes_at = int(end.timestamp())
    return Page(bars=found, older=older, closes_at=closes_at)


async def _fetch(
    db: asyncpg.Pool, id: int, timeframe: Timeframe, before: datetime | None, limit: int
) -> list[Bar]:
    """The newest candles of one source, oldest first. There can be a few more than `limit`."""
    if timeframe in BUILT:
        base, size = BUILT[timeframe]
        asked = (limit + 1) * size
        parts = await _fetch(db, id, base, before, asked)
        if parts and before is None:
            parts[-1] = await _brought_up_to_date(db, id, base, parts[-1])
        built = _put_together(parts, int(step(timeframe).total_seconds()))
        return built[1:] if len(parts) >= asked else built  # the first one may miss a part
    if timeframe not in STEPS:
        return await _read(db, id, timeframe, None, before, limit)
    # The table has a part for every quarter since 1970, and the database takes long to plan a
    # question about all of them. So it is asked about the time that should be enough first.
    since = (before or datetime.now(UTC)) - STEPS[timeframe] * limit * CLOSED - LONG_WEEKEND
    first = await db.fetchval(
        "SELECT first_candle FROM history WHERE instrument_id = $1 AND timeframe = $2 AND complete",
        id,
        timeframe,
    )
    if first and first >= since:
        return await _read(db, id, timeframe, first, before, limit)
    rows = await _read(db, id, timeframe, since, before, limit)
    if len(rows) >= limit:
        return rows
    return await _read(db, id, timeframe, first, since, limit - len(rows)) + rows


async def _read(
    db: asyncpg.Pool,
    id: int,
    timeframe: Timeframe,
    since: datetime | None,
    before: datetime | None,
    limit: int,
) -> list[Bar]:
    table = VIEWS.get(timeframe, "candles")
    only = f"AND timeframe = '{timeframe}'" if timeframe in STEPS else ""
    rows = await db.fetch(
        "SELECT ts, bid_open, bid_high, bid_low, bid_close, volume"  # noqa: S608
        f" FROM {table} WHERE instrument_id = $1 {only}"
        " AND ts >= coalesce($2, '-infinity'::timestamptz)"
        " AND ts < coalesce($3, 'infinity'::timestamptz) ORDER BY ts DESC LIMIT $4",
        id,
        since,
        before,
        limit,
    )
    return [Bar(int(ts.timestamp()), *prices) for ts, *prices in reversed(rows)]


def step(timeframe: Timeframe) -> timedelta:
    """How long a candle is, for every timeframe but 1mo."""
    if timeframe in BUILT:
        base, size = BUILT[timeframe]
        return STEPS[base] * size
    return STEPS.get(timeframe) or STEPS["1m"] * int(timeframe.removesuffix("m"))


def _put_together(parts: list[Bar], seconds: int) -> list[Bar]:
    """Longer candles, which start at midnight on the broker's clock like the ones it sends."""
    built: list[Bar] = []
    current = None
    for part in parts:
        wall = utc_to_server(datetime.fromtimestamp(part.time, UTC), ICMARKETS_CLOCK)
        if wall // seconds != current:
            current = wall // seconds
            start = server_to_utc(current * seconds, ICMARKETS_CLOCK)
            built.append(part._replace(time=int(start.timestamp())))
            continue
        last = built[-1]
        volumes = [v for v in (last.volume, part.volume) if v is not None]
        built[-1] = last._replace(
            high=max(last.high, part.high),
            low=min(last.low, part.low),
            close=part.close,
            volume=sum(volumes) if volumes else None,
        )
    return built


async def _with_older(
    db: asyncpg.Pool,
    instrument: asyncpg.Record,
    timeframe: Timeframe,
    before: datetime | None,
    limit: int,
    rows: list[Bar],
) -> tuple[list[Bar], list[Older]]:
    """Continue with the sources that have the years before, if the main one is fully loaded."""
    if not rows and before is None:
        return rows, []
    others = await db.fetch(
        "SELECT o.id, o.symbol, o.yfinance_symbol FROM instruments o"
        " JOIN history h ON h.instrument_id = $1 AND h.timeframe = $2 AND h.complete"
        " WHERE o.symbol = ANY($3) AND NOT o.in_watchlist ORDER BY array_position($3, o.symbol)",
        instrument["id"],
        LOADED_AS.get(timeframe, timeframe),
        [instrument["symbol"] + end for end in OLDER_SOURCES],
    )
    changes: list[Older] = []
    for other in others:
        if len(rows) >= limit:
            break
        # The first calculated candle can miss a part, such as the days before 20 March 2023.
        partial = timeframe not in STEPS and len(rows) > 1
        start = datetime.fromtimestamp(rows[0].time, UTC) if rows else before
        end = start + timedelta(seconds=partial)
        earlier = await _fetch(db, other["id"], timeframe, end, limit)
        if partial and earlier and earlier[-1].time == rows[0].time:
            rows = rows[1:]
        if not earlier:
            continue
        until = rows[0].time if rows else int(before.timestamp())
        changes.append(Older(source=_source_name(other), until=until))
        rows = earlier + rows
    rows = rows[-limit:]
    # A change is only known here if the candles before it are on this page.
    return rows, [c for c in changes if c.until > rows[0].time] if rows else []


def _source_name(row: asyncpg.Record) -> str:
    name = next(name for end, name in OLDER_SOURCES.items() if row["symbol"].endswith(end))
    futures = name == "Yahoo Finance" and (row["yfinance_symbol"] or "").endswith("=F")
    return f"{name} futures" if futures else name


async def _brought_up_to_date(db: asyncpg.Pool, id: int, timeframe: Timeframe, bar: Bar) -> Bar:
    """The newest candle is only loaded again every hour or so. The 1m ones know what came since."""
    if timeframe in ("1m", "2m", "3m") or timeframe in BUILT:
        return bar
    since, step = datetime.fromtimestamp(bar.time, UTC), STEPS.get(timeframe, STEPS["1d"])
    if timeframe == "1mo":  # it is built from the daily candles, so only the newest day is behind
        since = await db.fetchval(
            "SELECT ts FROM candles WHERE instrument_id = $1 AND timeframe = '1d' AND ts >= $2"
            " ORDER BY ts DESC LIMIT 1",
            id,
            since - timedelta(days=2),  # the month has at least one
        )
    new = await db.fetchrow(
        "SELECT max(bid_high) AS high, min(bid_low) AS low, last(bid_close, ts) AS close,"
        " sum(volume) AS volume FROM candles WHERE instrument_id = $1 AND timeframe = '1m'"
        " AND ts >= $2 AND ts < $3",
        id,
        since,
        since + step,
    )
    if new["close"] is None:
        return bar
    volume = bar.volume
    if timeframe != "1mo" and new["volume"] is not None:
        volume = max(volume or 0, new["volume"])
    return bar._replace(
        high=max(bar.high, new["high"]),
        low=min(bar.low, new["low"]),
        close=new["close"],
        volume=volume,
    )


def closes(start: int, timeframe: Timeframe, asset_class: str) -> datetime:
    """When a candle that starts then is finished."""
    ts = datetime.fromtimestamp(start, UTC)
    if timeframe not in ("1d", "1w", "1mo"):
        return ts + step(timeframe)
    # A day opens on the evening before in UTC, so the middle of it has the right date.
    day = (ts + timedelta(hours=12)).date()
    if timeframe == "1mo":
        day = day.replace(day=calendar.monthrange(day.year, day.month)[1])
    last = 5 if asset_class == "crypto" else 4  # the week of the broker starts on a Sunday
    if timeframe == "1w":
        day += timedelta(days=(last - day.weekday()) % 7)
    elif timeframe == "1mo" and day.weekday() > last:
        day -= timedelta(days=day.weekday() - last)
    return datetime.combine(day, DAY_ENDS.get(asset_class, time(17)), NEW_YORK).astimezone(UTC)
