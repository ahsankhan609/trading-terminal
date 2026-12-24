"""Prices for the instruments IC Markets does not have: the US 10-year yield and the history of DXY.

Yahoo has no official API for this. These are the limits measured on 2026-12-24:
- 1-minute candles for the last 30 days, 5 to 30 minutes for 60 days, 1 and 4 hours for 730 days.
- Quotes are about 10 minutes late, and there is no bid or ask.
- Outside US trading hours, candles for the current New York day can be hours late.
"""

from datetime import UTC, datetime, timedelta
from typing import NamedTuple
from zoneinfo import ZoneInfo

import httpx

from .candles import STEPS, Candle

URL = "https://query1.finance.yahoo.com/v8/finance/chart/"
INTERVALS = {k: "1wk" if k == "1w" else k for k in STEPS}
MARGIN = timedelta(hours=1)  # stay clear of the edge, which moves while we ask
REACH = {
    "1m": timedelta(days=30) - MARGIN,
    "5m": timedelta(days=60) - MARGIN,
    "15m": timedelta(days=60) - MARGIN,
    "30m": timedelta(days=60) - MARGIN,
    "1h": timedelta(days=730) - MARGIN,
    "4h": timedelta(days=730) - MARGIN,
}
WINDOW = {
    "1m": timedelta(days=7),
    "5m": timedelta(days=20),
    "15m": timedelta(days=60),
    "30m": timedelta(days=60),
    "1h": timedelta(days=365),
    "4h": timedelta(days=730),
    "1d": timedelta(days=3650),
    "1w": timedelta(days=36500),
}
# A Monday, because Yahoo can start its weeks on the weekday a request starts on.
BEGINNING = datetime(1970, 1, 5, tzinfo=UTC)


class YahooUnavailable(Exception):
    """The message is written for the user."""

    def __init__(self, message: str, *, limited: bool = False) -> None:
        super().__init__(message)
        self.limited = limited


class YahooRefused(Exception):
    """Yahoo works, but not for this one request."""


class YahooQuote(NamedTuple):
    price: float
    ts: datetime
    change_pct: float | None


def oldest(timeframe: str, now: datetime) -> datetime:
    """The oldest time Yahoo accepts for this timeframe."""
    return now - REACH[timeframe] if timeframe in REACH else BEGINNING


def parse(result: dict, timeframe: str) -> list[Candle]:
    times = result.get("timestamp") or []
    if not times:
        return []
    meta = result["meta"]
    bars = result["indicators"]["quote"][0]
    # While a market is open, the last row can be the latest trade instead of a full candle.
    if (
        timeframe not in ("1d", "1w")
        and len(times) > 1
        and times[-1] == meta.get("regularMarketTime")
        and (times[-1] - times[-2]) % STEPS[timeframe].total_seconds()
    ):
        times = times[:-1]

    zone = ZoneInfo(meta["exchangeTimezoneName"])
    candles: dict[datetime, Candle] = {}
    for i, seconds in enumerate(times):
        # Nothing was traded where Yahoo has null. A price of exactly 0 also means "none".
        prices = [bars[k][i] for k in ("open", "high", "low", "close") if bars[k][i]]
        volume = bars["volume"][i]
        ts = datetime.fromtimestamp(seconds, UTC)
        if timeframe in ("1d", "1w"):
            # Some markets give the opening time and some give midnight. Use midnight for all.
            day = ts.astimezone(zone).replace(hour=0, minute=0, second=0, microsecond=0)
            if timeframe == "1w":
                day -= timedelta(days=day.weekday())
            ts = day.astimezone(UTC)
        if len(prices) < 4 and (ts not in candles or not bars["close"][i]):
            continue
        if ts in candles:  # the current week comes as one row up to yesterday and one for today
            old = candles[ts]
            prices = [old.open, old.high, old.low, *prices]
            volume = (old.volume or 0) + (volume or 0)
        # Yahoo's close is sometimes the settlement price, just outside the high and low.
        candles[ts] = Candle(ts, prices[0], max(prices), min(prices), prices[-1], volume, None)
    return list(candles.values())


class Yahoo:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._client = httpx.AsyncClient(
            timeout=20, transport=transport, headers={"User-Agent": "Mozilla/5.0"}
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def _chart(self, symbol: str, **params: str | int) -> dict:
        try:
            response = await self._client.get(URL + symbol, params=params)
            if response.status_code == 429:
                raise YahooUnavailable("Yahoo asks us to wait: too many requests.", limited=True)
            chart = response.json()["chart"]
        except httpx.HTTPError:
            raise YahooUnavailable("Yahoo Finance can't be reached. Check your internet.") from None
        except ValueError, KeyError, TypeError:
            raise YahooUnavailable("Yahoo Finance sent an answer we can't read.") from None
        error = chart.get("error") or {}
        if "Data doesn't exist" in (error.get("description") or ""):
            return {}  # a period before the first trade
        if error or not chart.get("result"):
            raise YahooRefused(symbol)
        return chart["result"][0]

    async def candles(
        self, symbol: str, timeframe: str, start: datetime, end: datetime
    ) -> list[Candle]:
        if timeframe == "1w":
            start = max(BEGINNING, start - timedelta(days=start.weekday()))
        result = await self._chart(
            symbol,
            interval=INTERVALS[timeframe],
            period1=int(start.timestamp()),
            period2=int(end.timestamp()),
        )
        return [c for c in parse(result, timeframe) if c.ts < end]

    async def quote(self, symbol: str) -> YahooQuote:
        meta = (await self._chart(symbol, interval="1d", range="1d"))["meta"]
        price, previous = meta["regularMarketPrice"], meta.get("chartPreviousClose")
        return YahooQuote(
            price=price,
            ts=datetime.fromtimestamp(meta["regularMarketTime"], UTC),
            change_pct=(price / previous - 1) * 100 if previous else None,
        )
