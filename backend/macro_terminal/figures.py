"""A daily copy of what is known about the companies in the watchlist: ratios, analysts, estimates.

Finnhub only tells the figures of today. The copies become the history that a model needs later.
"""

import asyncio
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx

from . import credentials
from .credentials import PROVIDERS
from .database import Database
from .jobs import EVERY, Job, JobFailed
from .news import News

URL = "https://finnhub.io/api/v1/"
CLOSED = timedelta(hours=22)  # UTC: the American market is over by then, in summer and winter
PAUSE = 2.0  # seconds between questions. 60 a minute are allowed, and the news needs some too
FULL_MINUTE = 60.0
AHEAD = timedelta(days=100)  # far enough for the next quarterly results


class KeyRefused(Exception):
    pass


def trading_day(now: datetime) -> date:
    """The day whose American session was the last one to end."""
    return (now - CLOSED).date()


class Figures(Job):
    id = "figures"
    name = "Company figures"
    about = "A daily copy for each share in the watchlist, from Finnhub"

    def __init__(self, database: Database, news: News) -> None:
        super().__init__(database)
        self._news = news

    def wanted(self) -> bool:
        return credentials.read(PROVIDERS["finnhub"]) is not None

    def after(self, last: datetime) -> datetime:
        midnight = datetime.combine(trading_day(last), datetime.min.time(), UTC)
        return midnight + EVERY + CLOSED

    async def work(self) -> dict[str, Any]:
        saved = await asyncio.to_thread(credentials.read, PROVIDERS["finnhub"])
        if saved is None:
            raise JobFailed("It needs a Finnhub key. You can add one in Settings.")
        shares = [(i.id, i.symbol, i.us_ticker) for i in await self._news.watched() if i.us_ticker]
        headers = {"X-Finnhub-Token": saved["api_key"]}
        done = without = 0
        left = shares
        async with httpx.AsyncClient(base_url=URL, headers=headers, timeout=20) as client:
            for attempt in range(2):
                failed = []
                for n, share in enumerate(left, start=1):
                    self.doing = f"{share[1]} ({n} of {len(left)})"
                    try:
                        figures = await self._ask(client, share[2])
                    except KeyRefused:
                        raise JobFailed("Finnhub refused the key.") from None
                    except httpx.HTTPError, ValueError:
                        failed.append(share)
                        continue
                    if figures is None:
                        without += 1
                        continue
                    await self._save(share[0], figures)
                    done += 1
                left = failed
                if not left or attempt:
                    break
                self.doing = "Asking again soon"
                await asyncio.sleep(FULL_MINUTE)
        if left and not done:
            raise JobFailed("Finnhub does not answer.")
        message = f"{done} share{'' if done == 1 else 's'} saved"
        if left:
            message += f". No answer for {', '.join(s[1] for s in left)}"
        return {"message": message, "saved": done, "unknown": without, "failed": len(left)}

    async def _ask(self, client: httpx.AsyncClient, ticker: str) -> dict[str, Any] | None:
        """None when Finnhub has no figures for it, as for most funds."""
        today = datetime.now(UTC).date()
        ratios = await self._get(client, "stock/metric", symbol=ticker, metric="all")
        if not (ratios or {}).get("metric"):
            return None
        coming = await self._get(
            client,
            "calendar/earnings",
            symbol=ticker,
            **{"from": str(today), "to": str(today + AHEAD)},
        )
        return {
            "ratios": ratios["metric"],
            "profile": await self._get(client, "stock/profile2", symbol=ticker),
            "analysts": (await self._get(client, "stock/recommendation", symbol=ticker) or [])[:1],
            "earnings": await self._get(client, "stock/earnings", symbol=ticker),
            "next_earnings": (coming or {}).get("earningsCalendar") or [],
        }

    async def _get(self, client: httpx.AsyncClient, path: str, **params: str) -> Any:
        await asyncio.sleep(PAUSE)
        response = await client.get(path, params=params)
        if response.status_code == 429:
            await asyncio.sleep(FULL_MINUTE)
            response = await client.get(path, params=params)
        if response.status_code == 401:
            raise KeyRefused
        response.raise_for_status()
        return response.json()

    async def _save(self, instrument_id: int, figures: dict[str, Any]) -> None:
        now = datetime.now(UTC)
        await self._database.pool.execute(
            "INSERT INTO company_figures (instrument_id, day, taken_at, source, figures)"
            " VALUES ($1, $2, $3, 'finnhub', $4)"
            " ON CONFLICT (instrument_id, day) DO UPDATE SET taken_at = $3, figures = $4",
            instrument_id,
            trading_day(now),
            now,
            figures,
        )
