"""The first half hour of shares from the exchange, by way of Yahoo, for the boxes of ORB.

At IC Markets the first candle of a share can begin with an old quote from before the opening. On
about 1 of 6 days the box was then wrong by more than a fifth of its height. Measured on 31 December
2026: a minute after the half hour the prices of all 121 shares were final, and took 8 seconds.
"""

import asyncio
import logging
import time
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta

from .candles import NEW_YORK, Candle
from .database import Database
from .hours import share_hours
from .orb import BOX_CANDLES, STEP
from .yahoo import Yahoo, YahooRefused, YahooUnavailable, oldest

log = logging.getLogger(__name__)

BOX = BOX_CANDLES * STEP
SETTLES = timedelta(minutes=1)  # after the box, until its prices are final
GIVES_UP = timedelta(minutes=10)  # a share without any trade on the exchange until then
AGAIN = 60.0  # seconds until Yahoo is asked again
AT_ONCE = 6
Opening = tuple[date, float | None, float | None, float | None, float | None, float, float]


def newest_day(now: datetime) -> date:
    """The last day whose first half hour is over."""
    day = now.astimezone(NEW_YORK).date()
    while not (hours := share_hours(day)) or now < hours[0] + BOX + SETTLES:
        day -= timedelta(days=1)
    return day


def opening(day: date, candles: Sequence[Candle]) -> Opening | None:
    """The first candle and the box of a day. None: nothing was traded."""
    hours = share_hours(day)
    box = [c for c in candles if hours and hours[0] <= c.ts < hours[0] + BOX]
    if not hours or not box:
        return None
    # Yahoo sends 114.790001 for 114.79, and a close at the edge of the box would be outside of it.
    prices = [tuple(round(p, 4) for p in c[1:5]) for c in box]
    first = prices[0] if box[0].ts == hours[0] else (None,) * 4
    return day, *first, max(p[1] for p in prices), min(p[2] for p in prices)


class Openings:
    def __init__(self, database: Database, yahoo: Yahoo) -> None:
        self._database = database
        self._yahoo = yahoo
        self._done: date | None = None  # all shares have their openings until this day
        self._asked_at: float | None = None
        self.failed = False

    def due(self, now: datetime) -> bool:
        waits = self._asked_at is not None and time.monotonic() - self._asked_at < AGAIN
        return self._done != newest_day(now) and not (self.failed and waits)

    async def read(self, now: datetime) -> bool:
        """Store the openings that are missing. True when there are new ones."""
        until = newest_day(now)
        self._asked_at = time.monotonic()
        rows = await self._database.pool.fetch(
            "SELECT m.id, m.symbol, coalesce("
            "  (SELECT max(day) + 1 FROM trade_openings WHERE market_id = m.id),"
            "  (SELECT (min(ts) AT TIME ZONE 'America/New_York')::date FROM trade_candles"
            "   WHERE market_id = m.id)) AS since"
            " FROM trade_markets m WHERE m.kind = 'share' ORDER BY m.id"
        )
        wanted = [(r["id"], r["symbol"], r["since"]) for r in rows if r["since"]]
        gate, self.failed = asyncio.Semaphore(AT_ONCE), False

        async def one(market: int, symbol: str, since: date) -> bool:
            days = [since + timedelta(days=n) for n in range((until - since).days + 1)]
            days = [d for d in days if share_hours(d)]
            if not days:
                return False
            async with gate:
                if self.failed:  # the others would only wait for the same answer
                    return False
                try:
                    return await self._read(market, symbol, days, now)
                except YahooUnavailable as exc:
                    log.warning("trading: no openings of shares (%s)", exc)
                    self.failed = True
                    return False

        changed = any(await asyncio.gather(*(one(*w) for w in wanted)))
        if not self.failed:
            self._done = until
        return changed

    async def _read(self, market: int, symbol: str, days: list[date], now: datetime) -> bool:
        starts = [hours[0] for d in days if (hours := share_hours(d))]
        start = max(starts[0], oldest("5m", datetime.now(UTC)))
        try:
            candles = await self._yahoo.candles(symbol, "5m", start, starts[-1] + BOX)
        except YahooRefused:
            candles = []
        found: list[Opening] = []
        for day, opens in zip(days, starts, strict=True):
            new = opening(day, candles)
            if new is None and now < opens + BOX + GIVES_UP:
                self.failed = True  # ask again
                break
            if new is None or not await self._agrees(market, opens, *new[5:]):
                log.warning("trading: %s has no opening of the exchange on %s", symbol, day)
                await self._keep_own(market, day)
                continue
            found.append(new)
        await self._database.pool.executemany(
            "INSERT INTO trade_openings VALUES ($1, $2, $3, $4, $5, $6, $7, $8)"
            " ON CONFLICT DO NOTHING",
            [(market, *f) for f in found],
        )
        return True

    async def _keep_own(self, market: int, day: date) -> None:
        await self._database.pool.execute(
            "INSERT INTO trade_openings (market_id, day) VALUES ($1, $2) ON CONFLICT DO NOTHING",
            market,
            day,
        )

    async def _agrees(self, market: int, opens: datetime, high: float, low: float) -> bool:
        """Yahoo changes older prices after a split, and then they are of another scale."""
        own = await self._database.pool.fetchrow(
            "SELECT max(high) AS high, min(low) AS low FROM trade_candles"
            " WHERE market_id = $1 AND ts >= $2 AND ts < $3",
            market,
            opens,
            opens + BOX,
        )
        return own["high"] is None or (own["low"] <= high and low <= own["high"])
