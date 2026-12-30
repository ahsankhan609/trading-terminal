from datetime import UTC, date, datetime, timedelta

import httpx
import pytest

from macro_terminal import weather
from macro_terminal.jobs import JobFailed
from macro_terminal.weather import PLACES, Place, Weather

TODAY = datetime.now(UTC).date()


class OpenMeteo:
    """Answers as the real one does: 5 degrees everywhere."""

    def __init__(self):
        self.asked, self.status = [], 200

    def __call__(self, request: httpx.Request) -> httpx.Response:
        asked = dict(request.url.params)
        self.asked.append((request.url.host.split("-")[0].split(".")[0], asked))
        if self.status != 200:
            return httpx.Response(self.status, json={"reason": "secret detail"})
        if "forecast_days" in asked:
            days = [TODAY + timedelta(days=n) for n in range(int(asked["forecast_days"]))]
            names = [f"temperature_2m_mean_{m}" for m in asked["models"].split(",")]
            body = {n: [5.0] * len(days) for n in names}
            body[names[1]][-1] = None  # ECMWF goes a day less far
            return httpx.Response(200, json={"daily": {"time": list(map(str, days))} | body})
        start = date.fromisoformat(asked["start_date"])
        days = [
            start + timedelta(days=n)
            for n in range((date.fromisoformat(asked["end_date"]) - start).days + 1)
        ]
        if "daily" in asked:
            body = {"time": list(map(str, days)), "temperature_2m_mean": [5.0] * len(days)}
            return httpx.Response(200, json={"daily": body})
        hours = [f"{day}T{hour:02}:00" for day in days for hour in range(24)]
        body = {name: [6.0] * len(hours) for name in asked["hourly"].split(",")}
        return httpx.Response(200, json={"hourly": {"time": hours} | body})


@pytest.fixture
def source(monkeypatch):
    found = OpenMeteo()
    usual = httpx.AsyncClient

    def client(**more):
        return usual(transport=httpx.MockTransport(found), **more)

    monkeypatch.setattr(weather.httpx, "AsyncClient", client)
    monkeypatch.setattr(weather, "PAUSE", 0)
    monkeypatch.setattr(weather, "PLACES", {"Chicago": Place(41.88, -87.63, 23.7)})
    monkeypatch.setattr(weather, "BEGINNING", TODAY - timedelta(days=30))
    monkeypatch.setattr(weather, "FIRST_FORECAST", TODAY - timedelta(days=20))
    monkeypatch.setattr(weather, "CHUNK", timedelta(days=25))
    return found


async def test_all_days_once_and_then_only_the_newest(database, source):
    db, job = database.pool, Weather(database)
    assert "1 cities" in (await job.work())["message"]
    seen = await db.fetchrow("SELECT count(*), min(day), max(day) FROM weather_seen")
    assert tuple(seen) == (30, TODAY - timedelta(days=30), TODAY - timedelta(days=1))
    assert [name for name, _ in source.asked] == ["api", "archive", "archive", "previous"]
    live = dict(
        await db.fetch(
            "SELECT model, count(*) FROM weather_forecasts WHERE NOT rebuilt GROUP BY model"
        )
    )
    assert live == {"gfs": 16, "ecmwf": 15}

    source.asked.clear()
    await job.work()
    starts = [asked.get("start_date") for _, asked in source.asked]
    again = str(TODAY - timedelta(days=1) - weather.OVERLAP)
    assert starts == [None, again, again]
    assert await db.fetchval("SELECT count(*) FROM weather_seen") == 30


async def test_a_past_forecast_was_known_when_its_day_was_over(database, source):
    await Weather(database).work()
    day = TODAY - timedelta(days=3)
    rows = await database.pool.fetch(
        "SELECT known_at FROM weather_forecasts WHERE rebuilt AND day = $1 ORDER BY 1 DESC", day
    )
    midnight = datetime(day.year, day.month, day.day, tzinfo=UTC)
    assert [r[0] for r in rows] == [midnight - timedelta(days=n) for n in range(7)]


def test_a_day_with_few_hours_has_no_mean():
    hours = [f"2024-01-02T{h:02}:00" for h in range(24)]
    values = [3.0] * 19 + [None] * 5
    body = {"time": hours} | {f"temperature_2m_previous_day{n}": values for n in range(1, 8)}
    assert weather.past_forecasts({"hourly": body}) == []


@pytest.mark.parametrize(("status", "says"), [(429, "free limit"), (500, "answered 500")])
async def test_a_refusal_keeps_what_is_there(database, source, status, says):
    source.status = status
    with pytest.raises(JobFailed, match=says) as failed:
        await Weather(database).work()
    assert "secret" not in str(failed.value)


async def test_an_unreadable_answer(database, source, monkeypatch):
    monkeypatch.setattr(OpenMeteo, "__call__", lambda *_: httpx.Response(200, json={"daily": 1}))
    with pytest.raises(JobFailed, match="unreadable"):
        await Weather(database).work()


async def test_the_first_loading_stays_below_the_free_limit(database, source, monkeypatch):
    """10,000 questions in a day, where two weeks of one city count as one."""
    monkeypatch.undo()  # all years and cities, but without waiting
    waited = []

    async def sleep(seconds):
        waited.append(seconds)

    usual = httpx.AsyncClient
    monkeypatch.setattr(weather.asyncio, "sleep", sleep)
    monkeypatch.setattr(
        weather.httpx,
        "AsyncClient",
        lambda **more: usual(transport=httpx.MockTransport(source), **more),
    )
    counted = 0
    job = Weather(database)
    for _place in PLACES:
        for beginning in (weather.BEGINNING, weather.FIRST_FORECAST):
            for start, end in job._parts(None, beginning):
                counted += weather.counts((end - start).days + 1)
        counted += 2
    assert 5000 < counted < 9500
    assert 3600 / weather.PAUSE < 5000

    monkeypatch.setattr(weather, "PLACES", {"Chicago": PLACES["Chicago"]})
    await job.work()
    assert sum(waited) == pytest.approx(weather.PAUSE * counted / len(PLACES))


def test_the_weights_are_the_people_of_the_country():
    assert sum(p.people for p in PLACES.values()) == pytest.approx(331.4, abs=1)
