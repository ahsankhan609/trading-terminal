import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from macro_terminal import tasks
from macro_terminal.jobs import Job, JobFailed
from macro_terminal.news import SourceStatus
from macro_terminal.prices import BrokerStatus, HistoryStatus, Snapshot
from macro_terminal.prices import SourceStatus as PriceStatus
from macro_terminal.tasks import Tasks, markets_are_open

NOW = datetime.now(UTC)


class FakePrices:
    def __init__(self):
        self.broker = "ok"
        self.low_space = False
        self.history = HistoryStatus(done=3, total=4, paused=False, current="GOLD 1h")

    def snapshot(self):
        return Snapshot(
            brokers=[
                BrokerStatus(id="icmarkets", name="IC Markets", state=self.broker, message="m")
            ],
            yahoo=PriceStatus(state="ok", message=""),
            quotes=[],
            history=self.history,
        )


class FakeNews:
    def __init__(self, *states):
        self.sources = [
            SourceStatus(id=str(n), name=f"S{n}", about="", state=s) for n, s in enumerate(states)
        ]
        self.paused = self.older_paused = False
        self.next_check = None
        self.checked = 0

    def status(self):
        return self.sources

    async def older_progress(self):
        return 5, 7

    def check_now(self):
        self.checked += 1


class FakeWorker:
    id, task_name, about, column = "sentiment", "Rating news", "", "rated_at"
    waits_for_limit = False
    goes_on_at = None

    def __init__(self, done=20, waiting=80):
        self.numbers = done, waiting
        self.state = SourceStatus(id="sentiment", name="", about="", state="ok")

    async def progress(self):
        return self.numbers

    def status(self):
        return self.state

    def run_now(self):
        pass


class Daily(Job):
    id, name, about = "backup", "Backup", ""

    def __init__(self, database, result=None):
        super().__init__(database)
        self.outcome = result or {"message": "5 MB saved"}
        self.times = 0

    async def work(self):
        self.times += 1
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


@pytest.fixture
def make(database):
    def _make(prices=None, news=None, worker=None, job=None):
        return Tasks(
            database,
            prices or FakePrices(),
            news or FakeNews("ok", "ok", "error"),
            [worker or FakeWorker()],
            [job or Daily(database)],
        )

    return _make


async def looked(work):
    await work.look()
    return {t.id: t for t in work.list}


async def test_progress_and_time_left(make, database):
    for n in range(20):
        await database.pool.execute(
            "INSERT INTO news (published_at, title, publisher, url, source_api, content_hash,"
            " rated_at)"
            " VALUES (now(), $1, 'p', $1, 's', $1, now())",
            f"story {n}",
        )
    found = await looked(make())
    rating = found["sentiment"]
    assert (rating.state, rating.done, rating.total) == ("working", 20, 100)
    assert rating.per_minute == 2  # 20 in the last 10 minutes
    assert rating.seconds_left == 40 * 60
    assert found["history"].state == "working"
    assert (found["older_news"].done, found["older_news"].total) == (5, 7)


async def test_one_source_that_fails_is_only_mentioned(make):
    assert (await looked(make()))["news"].message == "2 of 3 sources work. Not now: S2"
    most = await looked(make(news=FakeNews("ok", "error", "error")))
    assert most["news"].state == "error"


async def test_a_limit_is_not_a_problem(make):
    worker = FakeWorker()
    worker.state.state, worker.state.message = "error", "The free limit is reached."
    worker.waits_for_limit = True
    assert (await looked(make(worker=worker)))["sentiment"].state == "waiting"
    worker.waits_for_limit = False
    assert (await looked(make(worker=worker)))["sentiment"].state == "error"


async def test_the_line_in_the_bar(make):
    prices = FakePrices()
    work = make(prices)
    await work.look()
    assert work.summary == "Price history 75%"
    prices.history.paused = True
    await work.look()
    assert work.summary == "Older news 71%"
    prices.broker = "closed"
    await work.look()
    assert work.summary == "Problem: Live prices"


async def test_problems_are_kept_and_shown_once(make, database, monkeypatch):
    monkeypatch.setattr(tasks, "markets_are_open", lambda _now: True)
    prices = FakePrices()
    work = make(prices)
    prices.broker = "closed"
    await work.look()
    stopped = datetime.now(UTC)

    async def after(minutes):
        await work._note_problems(stopped + timedelta(minutes=minutes))
        return (await work.history("UTC")).problems

    assert await after(0.5) == []
    assert len(await after(2)) == 1
    assert work.take_notices() == []
    await after(12)
    await after(13)
    assert [n.title for n in work.take_notices()] == ["Live prices stopped"]
    prices.broker = "ok"
    await work.look()
    [problem] = (await work.history("UTC")).problems
    assert problem.ended_at is not None


async def test_no_alert_when_it_is_off_or_the_market_is_closed(make, monkeypatch):
    prices = FakePrices()
    prices.broker = "closed"
    work = make(prices)
    monkeypatch.setattr(tasks, "markets_are_open", lambda _now: False)
    await work.look()
    stopped = datetime.now(UTC)
    await work._note_problems(stopped + timedelta(minutes=30))
    monkeypatch.setattr(tasks, "markets_are_open", lambda _now: True)
    work.alerts = False
    await work._note_problems(stopped + timedelta(minutes=31))
    assert work.take_notices() == []


@pytest.mark.parametrize(
    ("time", "is_open"),
    [
        ("2026-12-22T14:00", True),
        ("2026-12-25T14:00", False),  # Christmas
        ("2026-12-19T14:00", False),  # a Saturday
        ("2026-12-22T22:30", False),  # the daily break
    ],
)
def test_when_markets_are_open(time, is_open):
    assert markets_are_open(datetime.fromisoformat(time).replace(tzinfo=UTC)) == is_open


async def test_days_follow_the_time_zone(make, database):
    for hour, done in (("2026-12-24T18:00", 5), ("2026-12-24T20:00", 7)):
        await database.pool.execute(
            "INSERT INTO task_counts VALUES ('history', $1, $2)",
            datetime.fromisoformat(hour).replace(tzinfo=UTC),
            done,
        )
    work = make()
    tasks.KEEP, before = timedelta(days=36500), tasks.KEEP
    try:
        karachi = (await work.history("Asia/Karachi")).days
        utc = (await work.history("UTC")).days
    finally:
        tasks.KEEP = before
    assert [(d.day.day, d.done) for d in karachi] == [(25, 7), (24, 5)]
    assert [(d.day.day, d.done) for d in utc] == [(24, 12)]


async def test_a_daily_job_runs_once_and_remembers_it(database):
    job = Daily(database)
    await job.once()
    assert job.last and job.next > NOW + timedelta(hours=23)
    again = Daily(database)
    await again._restore()
    assert again.last == job.last and again.result == {"message": "5 MB saved"}
    assert again._due(NOW) > NOW + timedelta(hours=23)


async def test_a_job_that_fails_is_tried_again_soon(database):
    job = Daily(database, JobFailed("No space."))
    await job.once()
    assert job.error == "No space." and job.last is None
    assert job.next < datetime.now(UTC) + timedelta(hours=1)


async def test_paused_jobs_run_only_when_asked(database, monkeypatch):
    monkeypatch.setattr("macro_terminal.jobs.AFTER_START", 0.0)
    job = Daily(database)
    job.paused = True
    task = asyncio.create_task(job.run())
    await asyncio.sleep(0.5)
    assert job.times == 0
    job.run_now()
    async with asyncio.timeout(5):
        while job.last is None:
            await asyncio.sleep(0.05)
    assert job.times == 1
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


async def test_a_job_that_never_ran_is_not_up_to_date(make, database):
    job = Daily(database)
    assert (await looked(make(job=job)))["backup"].state == "waiting"
    await job.once()
    found = (await looked(make(job=job)))["backup"]
    assert (found.state, found.message) == ("idle", "5 MB saved")


async def test_run_now(make):
    news = FakeNews("ok")
    work = make(news=news)
    assert work.run_now("news") and news.checked == 1
    assert not work.run_now("prices")


async def test_it_says_when_the_disk_is_nearly_full(make):
    prices = FakePrices()
    prices.low_space = True
    task = (await looked(make(prices)))["history"]
    assert task.state == "error"
    assert "20 GB" in task.message
