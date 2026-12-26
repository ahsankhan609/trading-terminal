import asyncio
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest

from macro_terminal import credentials, figures
from macro_terminal.credentials import PROVIDERS
from macro_terminal.figures import Figures, trading_day
from macro_terminal.jobs import Job
from macro_terminal.news import News

ANSWERS = {
    "stock/metric": {"metric": {"peTTM": 30.5}, "series": {"quarterly": {}}},
    "stock/profile2": {"name": "Nvidia Corp"},
    "stock/recommendation": [{"buy": 37}, {"buy": 41}],
    "stock/earnings": [{"actual": 2.68, "estimate": 2.52}],
    "calendar/earnings": {"earningsCalendar": [{"date": "2027-02-23"}]},
}


@pytest.fixture
def finnhub(monkeypatch):
    """Answers for Finnhub. `status` can hold a list of codes for a ticker."""
    status: dict[str, list[int]] = {}
    asked: list[str] = []
    real = httpx.AsyncClient

    def answer(request: httpx.Request) -> httpx.Response:
        ticker = request.url.params["symbol"]
        asked.append(ticker)
        assert "secret" not in str(request.url)
        if codes := status.get(ticker):
            return httpx.Response(codes.pop(0))
        path = request.url.path.removeprefix("/api/v1/")
        return httpx.Response(200, json={} if ticker == "QQQ" else ANSWERS[path])

    monkeypatch.setattr(
        figures.httpx,
        "AsyncClient",
        lambda **kw: real(transport=httpx.MockTransport(answer), **kw),
    )
    monkeypatch.setattr(figures, "PAUSE", 0)
    monkeypatch.setattr(figures, "FULL_MINUTE", 0)
    credentials.write(PROVIDERS["finnhub"], {"api_key": "secret"})
    finnhub.status, finnhub.asked = status, asked
    return finnhub


@pytest.fixture
async def job(database):
    await database.pool.execute("UPDATE instruments SET in_watchlist = false")
    for symbol, name, kind in (
        ("NVDA.NAS", "NVIDIA", "stock"),
        ("AAPL.NAS", "Apple", "stock"),
        ("QQQ.NAS", "Invesco QQQ", "fund"),
    ):
        await database.pool.execute(
            "INSERT INTO instruments (symbol, name, asset_class, price_decimals, broker_symbol,"
            " feed, sort_order, in_watchlist) VALUES ($1, $2, $3, 2, $1, 'icmarkets', 99, true)",
            symbol,
            name,
            kind,
        )
    return Figures(database, News(database))


def test_day_and_next_time():
    # Karachi is 5 hours ahead: 8 in the morning there is still the day before in New York.
    assert trading_day(datetime(2026, 12, 25, 3, tzinfo=UTC)) == date(2026, 12, 24)
    assert trading_day(datetime(2026, 12, 25, 22, tzinfo=UTC)) == date(2026, 12, 25)
    after = Figures.after
    for hour in (3, 21):
        last = datetime(2026, 12, 25, hour, tzinfo=UTC)
        assert after(None, last) == datetime(2026, 12, 25, 22, tzinfo=UTC)
    last = datetime(2026, 12, 25, 22, tzinfo=UTC)
    assert after(None, last) == datetime(2026, 12, 26, 22, tzinfo=UTC)


async def test_saves_one_copy_for_each_share_and_day(job, finnhub, database):
    await job.once()
    await job.once()
    assert job.error == ""
    assert job.result["message"] == "2 shares saved"
    assert job.result["unknown"] == 1  # the fund
    rows = await database.pool.fetch(
        "SELECT symbol, day, figures FROM company_figures JOIN instruments i ON i.id ="
        " instrument_id ORDER BY symbol"
    )
    assert [r["symbol"] for r in rows] == ["AAPL.NAS", "NVDA.NAS"]
    assert rows[0]["day"] == trading_day(datetime.now(UTC))
    saved = rows[0]["figures"]
    assert saved["ratios"] == {"peTTM": 30.5}
    assert saved["analysts"] == [{"buy": 37}]
    assert saved["next_earnings"] == [{"date": "2027-02-23"}]


async def test_asks_again_after_a_failure(job, finnhub):
    finnhub.status["NVDA"] = [500]
    finnhub.status["AAPL"] = [429]
    await job.once()
    assert job.result["message"] == "2 shares saved"
    finnhub.status["NVDA"] = [500, 500]
    await job.once()
    assert job.result["message"] == "1 share saved. No answer for NVDA.NAS"


async def test_no_answer_and_refused_key(job, finnhub):
    finnhub.status.update(NVDA=[500] * 2, AAPL=[500] * 2, QQQ=[500] * 2)
    await job.once()
    assert job.error == "Finnhub does not answer."
    finnhub.status["NVDA"] = finnhub.status["AAPL"] = [401]
    await job.once()
    assert job.error == "Finnhub refused the key."


async def test_needs_a_key(job):
    assert not job.wanted()
    await job.once()
    assert "needs a Finnhub key" in job.error


async def test_a_paused_job_that_is_due_rests(database, monkeypatch):
    class Paused(Job):
        id, name, about = "test", "Test", ""
        looks = 0

        def wanted(self):
            type(self).looks += 1
            return False

    monkeypatch.setattr("macro_terminal.jobs.Job.after_start", -5)
    job = Paused(database)
    job.last = datetime.now(UTC) - timedelta(days=9)
    task = asyncio.create_task(job.run())
    await asyncio.sleep(0.5)
    task.cancel()
    assert job.looks <= 1
