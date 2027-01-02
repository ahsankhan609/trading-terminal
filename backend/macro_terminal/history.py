"""Candle history: what is stored, how far each series is loaded, and which candles are missing.

Every write is one transaction with the progress it makes, so loading can stop at any moment
and continue from the same place.
"""

from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Any, NamedTuple, Protocol

import asyncpg

from .candles import STEPS, Candle
from .gaps import QUIET, Gap, without_closures

MAX_ATTEMPTS = 3


class Series(NamedTuple):
    instrument_id: int
    symbol: str  # the source's name for it
    name: str  # ours
    timeframe: str
    source: str
    banks: bool  # follows bond-market holidays


class Progress(NamedTuple):
    next_before: datetime | None
    complete: bool
    last_candle: datetime | None
    checked_at: datetime | None


class Older(NamedTuple):
    candles: list[Candle]
    next_before: datetime
    complete: bool


class Source(Protocol):
    async def older(self, series: Series, before: datetime) -> Older:
        """One step back in time."""

    async def between(self, series: Series, start: datetime, end: datetime) -> list[Candle]: ...


async def progress(db: asyncpg.Pool, series: Series) -> Progress:
    row = await db.fetchrow(
        "SELECT next_before, complete, last_candle, checked_at FROM history"
        " WHERE instrument_id = $1 AND timeframe = $2",
        series.instrument_id,
        series.timeframe,
    )
    return Progress(**row) if row else Progress(None, False, None, None)


async def save(
    db: asyncpg.Pool,
    series: Series,
    candles: list[Candle],
    *,
    next_before: datetime | None = None,
    complete: bool = False,
) -> None:
    columns = list(zip(*candles, strict=True)) if candles else [()] * len(Candle._fields)
    async with db.acquire() as conn, conn.transaction():
        new = await conn.fetchval(
            "WITH stored AS ("
            "INSERT INTO candles (instrument_id, timeframe, source, ts, bid_open, bid_high,"
            " bid_low, bid_close, volume, spread)"
            " SELECT $1, $2, $3, * FROM unnest($4::timestamptz[], $5::float8[], $6::float8[],"
            " $7::float8[], $8::float8[], $9::float8[], $10::float8[])"
            " ON CONFLICT (instrument_id, timeframe, ts) DO UPDATE SET"
            " bid_open = excluded.bid_open, bid_high = excluded.bid_high,"
            " bid_low = excluded.bid_low, bid_close = excluded.bid_close,"
            " volume = excluded.volume, spread = excluded.spread"
            " WHERE (candles.bid_open, candles.bid_high, candles.bid_low, candles.bid_close,"
            " candles.volume, candles.spread) IS DISTINCT FROM (excluded.bid_open,"
            " excluded.bid_high, excluded.bid_low, excluded.bid_close, excluded.volume,"
            " excluded.spread) RETURNING ts)"
            " SELECT count(*) FROM stored WHERE ts > coalesce((SELECT last_candle FROM history"
            "   WHERE instrument_id = $1 AND timeframe = $2), '-infinity')"
            " OR ts < (SELECT first_candle FROM history"
            "   WHERE instrument_id = $1 AND timeframe = $2)",
            series.instrument_id,
            series.timeframe,
            series.source,
            *columns,
        )
        await conn.execute(
            "INSERT INTO history AS h (instrument_id, timeframe, first_candle, last_candle,"
            " next_before, complete) VALUES ($1, $2, $3, $4, $5, $6)"
            " ON CONFLICT (instrument_id, timeframe) DO UPDATE SET"
            " first_candle = least(h.first_candle, excluded.first_candle),"
            " last_candle = greatest(h.last_candle, excluded.last_candle),"
            " next_before = coalesce(excluded.next_before, h.next_before),"
            " complete = h.complete OR excluded.complete",
            series.instrument_id,
            series.timeframe,
            min(columns[0], default=None),
            max(columns[0], default=None),
            next_before,
            complete,
        )
        if new:
            await conn.execute(
                "INSERT INTO task_counts AS t (task, hour, done)"
                " VALUES ('history', date_trunc('hour', now()), $1)"
                " ON CONFLICT (task, hour) DO UPDATE SET done = t.done + excluded.done",
                new,
            )


async def load_older(db: asyncpg.Pool, series: Series, source: Source) -> bool:
    """Load one step further back. Returns False when the source has nothing older."""
    done = await progress(db, series)
    if done.complete:
        return False
    step = await source.older(series, done.next_before or datetime.now(UTC))
    await save(db, series, step.candles, next_before=step.next_before, complete=step.complete)
    return not step.complete


async def load_newer(
    db: asyncpg.Pool, series: Series, source: Source, *, overlap: timedelta, span: timedelta
) -> None:
    """Continue from the newest stored candle, which was still changing when it was stored."""
    newest = (await progress(db, series)).last_candle
    if newest is None:
        return
    now = datetime.now(UTC)
    start = newest - overlap
    while start < now:  # oldest first, so that an interruption leaves no hole
        end = min(start + span, now)
        await save(db, series, await source.between(series, start, end))
        start = end
    await db.execute(
        "UPDATE history SET asked_at = $3 WHERE instrument_id = $1 AND timeframe = $2",
        *(series.instrument_id, series.timeframe, now),
    )


async def _all_gaps(db: asyncpg.Pool, series: Series) -> list[Gap]:
    step = STEPS[series.timeframe]
    # A day or week is an hour longer or shorter when the clocks change.
    tolerance = timedelta(hours=1) if step >= timedelta(days=1) else timedelta()
    rows = await db.fetch(
        "SELECT previous, ts FROM (SELECT ts, lag(ts) OVER (ORDER BY ts) AS previous"
        " FROM candles WHERE instrument_id = $1 AND timeframe = $2) AS c"
        " WHERE ts - previous > $3 ORDER BY ts",
        series.instrument_id,
        series.timeframe,
        step + tolerance,
    )
    return [Gap(r["previous"] + step, r["ts"]) for r in rows]


async def find_gaps(db: asyncpg.Pool, series: Series) -> None:
    """Update the gaps table. Gaps that were filled disappear; known ones keep their attempts."""
    key = series.instrument_id, series.timeframe
    first, last, count = await db.fetchrow(
        "SELECT min(ts), max(ts), count(*) FROM candles"
        " WHERE instrument_id = $1 AND timeframe = $2",
        *key,
    )
    gaps = await _all_gaps(db, series)
    if series.timeframe != "1w":  # a week always contains its own closures
        gaps = without_closures(gaps, STEPS[series.timeframe], first, last, banks=series.banks)
    starts, ends = [g.start for g in gaps], [g.end for g in gaps]
    async with db.acquire() as conn, conn.transaction():
        await conn.execute(
            "DELETE FROM gaps WHERE instrument_id = $1 AND timeframe = $2 AND"
            " (starts_at, ends_at) NOT IN"
            " (SELECT * FROM unnest($3::timestamptz[], $4::timestamptz[]))",
            *key,
            starts,
            ends,
        )
        await conn.execute(
            "INSERT INTO gaps (instrument_id, timeframe, starts_at, ends_at)"
            " SELECT $1, $2, * FROM unnest($3::timestamptz[], $4::timestamptz[])"
            " ON CONFLICT DO NOTHING",
            *key,
            starts,
            ends,
        )
        await conn.execute(
            "UPDATE history SET checked_at = now(), candles = $3"
            " WHERE instrument_id = $1 AND timeframe = $2",
            *key,
            count,
        )


async def ask_again(db: asyncpg.Pool, series: Series, source: Source, *, span: timedelta) -> bool:
    """Request one window with open gaps once more. Returns False when none were open.

    What is still missing afterwards is missing at the source, not lost by us.
    """
    key = series.instrument_id, series.timeframe
    rows = await db.fetch(
        "SELECT starts_at, ends_at FROM gaps WHERE instrument_id = $1 AND timeframe = $2"
        " AND status = 'open' AND starts_at < $3 + (SELECT min(starts_at) FROM gaps"
        " WHERE instrument_id = $1 AND timeframe = $2 AND status = 'open') ORDER BY starts_at",
        *key,
        span,
    )
    if not rows:
        return False
    step = STEPS[series.timeframe]
    start, end = rows[0]["starts_at"] - step, max(r["ends_at"] for r in rows) + step
    await save(db, series, await source.between(series, start, end))
    await db.execute(
        "UPDATE gaps SET attempts = attempts + 1,"
        " status = CASE WHEN ends_at - starts_at <= $3 THEN 'quiet' ELSE 'missing' END"
        " WHERE instrument_id = $1 AND timeframe = $2 AND status = 'open'"
        " AND starts_at = ANY($4::timestamptz[])",
        *key,
        QUIET,
        [r["starts_at"] for r in rows],
    )
    return True


async def reopen_missing(db: asyncpg.Pool, series: Series) -> None:
    """Sources sometimes repair their history, so ask for long gaps a few more times."""
    await db.execute(
        "UPDATE gaps SET status = 'open' WHERE instrument_id = $1 AND timeframe = $2"
        " AND status = 'missing' AND attempts < $3",
        series.instrument_id,
        series.timeframe,
        MAX_ATTEMPTS,
    )


async def overview(db: asyncpg.Pool, symbols: Iterable[str]) -> list[dict[str, Any]]:
    rows = await db.fetch(
        "SELECT i.symbol, h.timeframe, h.first_candle, h.last_candle, h.candles, h.complete,"
        " h.checked_at, coalesce(g.open, 0) AS open, coalesce(g.quiet, 0) AS quiet,"
        " coalesce(g.missing, 0) AS missing, g.longest_start, g.longest_end"
        " FROM history h JOIN instruments i ON i.id = h.instrument_id"
        " LEFT JOIN (SELECT instrument_id, timeframe,"
        "   count(*) FILTER (WHERE status = 'open') AS open,"
        "   count(*) FILTER (WHERE status = 'quiet') AS quiet,"
        "   count(*) FILTER (WHERE status = 'missing') AS missing,"
        "   (array_agg(starts_at ORDER BY ends_at - starts_at DESC))[1] AS longest_start,"
        "   (array_agg(ends_at ORDER BY ends_at - starts_at DESC))[1] AS longest_end"
        "   FROM gaps GROUP BY 1, 2) AS g USING (instrument_id, timeframe)"
        " WHERE i.symbol = ANY($1) ORDER BY i.sort_order",
        list(symbols),
    )
    order = list(STEPS)
    return sorted(map(dict, rows), key=lambda r: order.index(r["timeframe"]))
