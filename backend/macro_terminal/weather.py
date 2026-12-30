"""Keeps the weather of large American cities, because heating and cooling move natural gas.

From Open-Meteo.com (CC BY 4.0), which needs no key for private use: measured temperatures (ERA5),
what GFS forecast on each day since March 2021, and twice a day what GFS and ECMWF forecast now.
Nobody gives away the older forecasts in a small form, so ours are kept for ever.
"""

import asyncio
import math
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, NamedTuple

import httpx

from .jobs import Job, JobFailed
from .news_sources import AGENT

SEEN = "https://archive-api.open-meteo.com/v1/archive"
PAST = "https://previous-runs-api.open-meteo.com/v1/forecast"
NOW = "https://api.open-meteo.com/v1/forecast"
MODELS = {"gfs": "gfs_seamless", "ecmwf": "ecmwf_ifs025"}

BEGINNING = date(2006, 1, 1)
FIRST_FORECAST = date(2021, 3, 24)
OVERLAP = timedelta(days=10)  # the newest measured days are preliminary
CHUNK = timedelta(days=5 * 365)  # asked for at once
AHEAD = 7  # days that the archive of forecasts goes
DAYS = 16  # of the forecast of now
HOURS = 20  # of 24, or a day has no mean
EVERY = timedelta(hours=12)
# A question about two weeks counts as one, and 5,000 are free in an hour and 10,000 in a day.
FORTNIGHT = 14
PAUSE = 0.85  # seconds for each that counts
MOST = 20_000_000  # bytes


class Place(NamedTuple):
    latitude: float
    longitude: float
    people: float  # millions in this part of the country at the census of 2020


# Two cities share the largest parts.
PLACES = {
    "Boston": Place(42.36, -71.06, 15.1),
    "New York": Place(40.71, -74.01, 42.5),
    "Chicago": Place(41.88, -87.63, 23.7),
    "Detroit": Place(42.33, -83.05, 23.7),
    "Minneapolis": Place(44.98, -93.27, 21.6),
    "Washington": Place(38.91, -77.04, 33.1),
    "Atlanta": Place(33.75, -84.39, 33.1),
    "Nashville": Place(36.16, -86.78, 19.4),
    "Dallas": Place(32.78, -96.80, 20.3),
    "Houston": Place(29.76, -95.37, 20.3),
    "Denver": Place(39.74, -104.99, 24.9),
    "Los Angeles": Place(34.05, -118.24, 53.7),
}


def counts(days: int) -> int:
    """How many questions one about so many days is for Open-Meteo."""
    return max(1, math.ceil(days / FORTNIGHT))


def daily(body: dict[str, Any], name: str) -> dict[date, float]:
    found = zip(body["daily"]["time"], body["daily"][name], strict=True)
    return {date.fromisoformat(day): float(v) for day, v in found if v is not None}


def past_forecasts(body: dict[str, Any]) -> list[tuple[datetime, date, float]]:
    """When it was known, for which day, and its mean temperature.

    The hours of a day come from the runs of one day, `ahead` days earlier, so all of them were
    known when that day was over.
    """
    found = []
    for ahead in range(1, AHEAD + 1):
        hours = defaultdict(list)
        values = body["hourly"][f"temperature_2m_previous_day{ahead}"]
        for moment, value in zip(body["hourly"]["time"], values, strict=True):
            if value is not None:
                hours[date.fromisoformat(moment[:10])].append(float(value))
        for day, of_day in hours.items():
            if len(of_day) >= HOURS:
                known = datetime.combine(day - timedelta(days=ahead - 1), time(), UTC)
                found.append((known, day, sum(of_day) / len(of_day)))
    return found


class Weather(Job):
    id = "weather"
    name = "Weather for natural gas"
    about = "Temperatures of 12 large American cities and their forecasts. By Open-Meteo.com"

    def after(self, last: datetime) -> datetime:
        return last + EVERY

    async def work(self) -> dict[str, Any]:
        async with httpx.AsyncClient(headers={"User-Agent": AGENT}, timeout=60) as client:
            # What is forecast now cannot be asked for later, so it comes first.
            for place in PLACES:
                await self._forecast(client, place)
            for place in PLACES:
                await self._measured(client, place)
                await self._forecasts_of_the_past(client, place)
        return {"message": f"The weather of {len(PLACES)} cities is up to date"}

    async def _forecast(self, client: httpx.AsyncClient, place: str) -> None:
        self.doing = f"The forecast for {place}"
        known = datetime.now(UTC)
        body = await self._ask(
            client,
            NOW,
            place,
            2,
            daily="temperature_2m_mean",
            models=",".join(MODELS.values()),
            forecast_days=DAYS,
        )
        rows = [
            (place, model, known, day, mean, False)
            for model, name in MODELS.items()
            for day, mean in _read(daily, body, f"temperature_2m_mean_{name}").items()
        ]
        await self._save_forecasts(rows)

    async def _measured(self, client: httpx.AsyncClient, place: str) -> None:
        last = await self._database.pool.fetchval(
            "SELECT max(day) FROM weather_seen WHERE place = $1", place
        )
        for start, end in self._parts(last, BEGINNING):
            self.doing = f"Measured in {place}, {start:%Y} to {end:%Y}"
            body = await self._ask(
                client,
                SEEN,
                place,
                counts((end - start).days + 1),
                daily="temperature_2m_mean",
                start_date=start,
                end_date=end,
            )
            await self._database.pool.executemany(
                "INSERT INTO weather_seen (place, day, mean) VALUES ($1, $2, $3)"
                " ON CONFLICT (place, day) DO UPDATE SET mean = excluded.mean",
                [(place, *found) for found in _read(daily, body, "temperature_2m_mean").items()],
            )

    async def _forecasts_of_the_past(self, client: httpx.AsyncClient, place: str) -> None:
        last = await self._database.pool.fetchval(
            "SELECT max(day) FROM weather_forecasts WHERE place = $1 AND rebuilt", place
        )
        for start, end in self._parts(last, FIRST_FORECAST):
            self.doing = f"Past forecasts for {place}, {start:%Y} to {end:%Y}"
            body = await self._ask(
                client,
                PAST,
                place,
                counts((end - start).days + 1),
                hourly=",".join(f"temperature_2m_previous_day{n + 1}" for n in range(AHEAD)),
                models=MODELS["gfs"],
                start_date=start,
                end_date=end,
            )
            await self._save_forecasts(
                [(place, "gfs", *found, True) for found in _read(past_forecasts, body)]
            )

    @staticmethod
    def _parts(last: date | None, beginning: date) -> list[tuple[date, date]]:
        """What to ask for, up to the last day that is over."""
        start = last - OVERLAP if last else beginning
        until = datetime.now(UTC).date() - timedelta(days=1)
        found = []
        while start <= until:
            end = min(start + CHUNK, until)
            found.append((start, end))
            start = end + timedelta(days=1)
        return found

    async def _save_forecasts(self, rows: list[tuple]) -> None:
        await self._database.pool.executemany(
            "INSERT INTO weather_forecasts (place, model, known_at, day, mean, rebuilt)"
            " VALUES ($1, $2, $3, $4, $5, $6) ON CONFLICT DO NOTHING",
            rows,
        )

    async def _ask(
        self, client: httpx.AsyncClient, url: str, place: str, count: int, **more: Any
    ) -> dict[str, Any]:
        where = PLACES[place]
        params = {"latitude": where.latitude, "longitude": where.longitude, "timezone": "GMT"}
        try:
            answer = await client.get(url, params=params | {k: str(v) for k, v in more.items()})
        except httpx.HTTPError:
            raise JobFailed("Open-Meteo does not answer.") from None
        if answer.status_code == 429:
            raise JobFailed("Open-Meteo has a break: its free limit is used up.")
        if answer.status_code != 200:
            raise JobFailed(f"Open-Meteo answered {answer.status_code}.")
        await asyncio.sleep(PAUSE * count)
        if len(answer.content) > MOST:
            raise JobFailed("Open-Meteo sent too much.")
        return _read(lambda a: a.json(), answer)


def _read(how, *what):
    try:
        return how(*what)
    except ValueError, KeyError, TypeError, AttributeError:
        raise JobFailed("Open-Meteo sent something unreadable.") from None
