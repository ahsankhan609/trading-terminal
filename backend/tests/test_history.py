"""Loading, resuming and refilling, against a real but temporary database."""

from datetime import UTC, datetime, timedelta

import asyncpg
import pytest

from macro_terminal import history
from macro_terminal.candles import Candle
from macro_terminal.history import Older, Series
from macro_terminal.prices import Loader, _refresh_aggregates

HOUR = timedelta(hours=1)
SERIES = Series(16, "XAUUSD", "GOLD", "1h", "icmarkets", False)
END = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)


def candle(ts, close=1.0):
    return Candle(ts, 1.0, 2.0, 0.5, close, 10, 0.1)


class FakeSource:
    """Has one candle for every hour, except where `holes` says so."""

    def __init__(self, hours=500, holes=()):
        self.times = [END - i * HOUR for i in range(hours)][::-1]
        self.holes = set(holes)
        self.asked = []
        self.fail_after = None

    def _check(self):
        self.asked.append(1)
        if self.fail_after is not None and len(self.asked) > self.fail_after:
            raise ConnectionError

    async def older(self, series, before):
        self._check()
        found = [t for t in self.times if t < before and t not in self.holes][-100:]
        if not found:
            return Older([], before, True)
        return Older([candle(t) for t in found], found[0], False)

    async def between(self, series, start, end):
        self._check()
        return [candle(t, 1.5) for t in self.times if start <= t < end and t not in self.holes]


@pytest.fixture
async def db(database):
    return database.pool


async def stored(db):
    return [r["ts"] for r in await db.fetch("SELECT ts FROM candles ORDER BY ts")]


async def test_loading_continues_where_it_was_interrupted(db):
    source = FakeSource()
    source.fail_after = 3
    with pytest.raises(ConnectionError):
        while await history.load_older(db, SERIES, source):
            pass
    assert len(await stored(db)) == 300
    saved = (await history.progress(db, SERIES)).next_before
    assert saved == source.times[-300]

    source.fail_after = None
    source.asked.clear()
    while await history.load_older(db, SERIES, source):
        pass
    assert await stored(db) == source.times
    assert len(source.asked) == 3, "two steps for what was left, and one that found nothing"
    assert not await history.load_older(db, SERIES, source)
    assert len(source.asked) == 3, "a complete series is never asked for again"


async def test_new_candles_after_the_app_was_closed(db):
    source = FakeSource()
    old = [candle(t) for t in source.times[:200]]
    await history.save(db, SERIES, old)
    # Interrupted halfway through catching up.
    source.fail_after = 2
    with pytest.raises(ConnectionError):
        await history.load_newer(db, SERIES, source, overlap=3 * HOUR, span=50 * HOUR)
    asked = "SELECT asked_at FROM history"
    assert await db.fetchval(asked) is None, "not everything came"
    source.fail_after = None
    await history.load_newer(db, SERIES, source, overlap=3 * HOUR, span=50 * HOUR)
    assert await db.fetchval(asked) > END
    assert await stored(db) == source.times
    # The newest stored candle was unfinished, so it must have been replaced.
    assert await db.fetchval("SELECT bid_close FROM candles WHERE ts = $1", old[-1].ts) == 1.5


async def gap_rows(db):
    return [
        (r["starts_at"], r["ends_at"], r["status"], r["attempts"])
        for r in await db.fetch("SELECT * FROM gaps ORDER BY starts_at")
    ]


async def test_gaps_are_refilled_or_explained(db, monkeypatch):
    # The fake market never closes, so every missing candle counts.
    monkeypatch.setattr(history, "without_closures", lambda gaps, *a, **k: gaps)
    source = FakeSource()
    t = source.times
    source.holes = {t[100], *t[200:205], t[300]}
    while await history.load_older(db, SERIES, source):
        pass
    await history.find_gaps(db, SERIES)
    assert [g[2:] for g in await gap_rows(db)] == [("open", 0)] * 3

    source.holes.remove(t[300])  # the source has it now
    while await history.ask_again(db, SERIES, source, span=50 * HOUR):
        pass
    await history.find_gaps(db, SERIES)
    assert await gap_rows(db) == [
        (t[100], t[101], "quiet", 1),
        (t[200], t[205], "missing", 1),
    ]
    assert t[300] in await stored(db)

    for _ in range(5):  # a long gap is asked for three times in all, a quiet one only once
        await history.reopen_missing(db, SERIES)
        await history.ask_again(db, SERIES, source, span=50 * HOUR)
    assert [g[2:] for g in await gap_rows(db)] == [("quiet", 1), ("missing", 3)]

    row = (await history.overview(db, ["GOLD"]))[0]
    assert (row["quiet"], row["missing"], row["open"]) == (1, 1, 0)
    assert (row["longest_start"], row["longest_end"]) == (t[200], t[205])
    assert (row["first_candle"], row["last_candle"]) == (t[0], t[-1])
    assert row["candles"] == 500 - 6


def loader(source):
    return Loader(
        source,
        [SERIES],
        spans={"1h": 100 * HOUR},
        overlap=lambda tf: 3 * HOUR,
        refresh=lambda tf: HOUR,
    )


async def test_pausing_stops_old_history_but_not_new_candles(db):
    source = FakeSource()
    newest = source.times[400]
    await history.save(db, SERIES, [candle(newest)], next_before=newest)
    first = loader(source)
    await first.restore(db)
    while await first.step(db, paused=True):
        pass
    assert await stored(db) == source.times[397:]

    while not first.complete:
        assert await first.step(db, paused=False)
    assert await stored(db) == source.times

    second = loader(source)  # the app starts again
    await second.restore(db)
    assert second.complete == {SERIES}


async def test_new_instruments_and_the_one_on_screen_go_first(db):
    ids = await db.fetch("SELECT id, symbol FROM instruments ORDER BY sort_order LIMIT 3")
    one, two, new = (Series(i, name, name, "1h", "icmarkets", False) for i, name in ids)
    first = loader(source := FakeSource())
    first.remove("GOLD")
    await first.add(db, [one, two])
    first.look_at({two.name})
    asked = []
    older = source.older

    async def record(series, before):
        asked.append(series.name)
        return await older(series, before)

    source.older = record
    while len(asked) < 4:
        assert await first.step(db, paused=False)
    assert asked == [two.name, one.name, two.name, two.name], "newest of all, then the focus"

    await first.add(db, [new])
    while len(asked) < 5:
        assert await first.step(db, paused=True), "its newest candles come even while paused"
    assert asked[-1] == new.name
    while await first.step(db, paused=True):
        pass
    assert len(asked) == 5

    first.remove(two.name)
    while len(asked) < 6:
        assert await first.step(db, paused=False)
    assert asked[-1] != two.name


async def test_derived_timeframes_follow_the_brokers_day(db):
    minute = timedelta(minutes=1)
    start = datetime(2026, 7, 6, 21, 0, tzinfo=UTC)  # midnight on the broker's clock
    one = SERIES._replace(timeframe="1m")
    rows = [Candle(start + i * minute, i, i + 0.5, i - 0.5, i + 0.25, 1, 0.1) for i in range(1440)]
    await history.save(db, one, rows)
    for view, count in {
        "2m": 720,
        "3m": 480,
        "10m": 144,
        "2h": 12,
        "6h": 4,
        "12h": 2,
    }.items():
        got = await db.fetch(f"SELECT * FROM candles_{view} ORDER BY ts")  # noqa: S608
        assert len(got) == count
        assert got[0]["ts"] == start
        size = 1440 // count
        assert (got[0]["bid_open"], got[0]["bid_close"]) == (0, size - 1 + 0.25)
        assert (got[0]["bid_low"], got[0]["bid_high"]) == (-0.5, size - 1 + 0.5)
        assert got[0]["volume"] == size

    # 1 July on the broker's clock is still 30 June in UTC.
    daily = [candle(datetime(2026, 6, d, 21, tzinfo=UTC)) for d in (29, 30)]
    await history.save(db, SERIES._replace(timeframe="1d"), daily)
    months = await db.fetch("SELECT ts, volume FROM candles_1mo ORDER BY ts")
    assert [m["ts"] for m in months] == [
        datetime(2026, 5, 31, 21, tzinfo=UTC),
        datetime(2026, 6, 30, 21, tzinfo=UTC),
    ]


async def test_only_the_views_that_use_the_new_candles_are_refreshed(db):
    await db.execute(
        "SELECT alter_job(job_id, scheduled => false, next_start => now() + interval '1 day')"
        " FROM timescaledb_information.jobs"
    )
    due = (
        "SELECT hypertable_name FROM timescaledb_information.jobs"
        " WHERE next_start < now() + interval '1 hour' ORDER BY 1"
    )
    await _refresh_aggregates(db, "5m")
    assert await db.fetch(due) == []
    await _refresh_aggregates(db, "1d")
    assert [r[0] for r in await db.fetch(due)] == ["candles_1mo"]
    await _refresh_aggregates(db, "1m")
    assert len(await db.fetch(due)) == 7


async def test_a_batch_is_stored_whole_or_not_at_all(db):
    bad = Candle(END, None, 1, 1, 1, 1, None)
    with pytest.raises(asyncpg.NotNullViolationError):
        await history.save(db, SERIES, [candle(END - HOUR), bad], next_before=END - HOUR)
    assert await stored(db) == []
    assert (await history.progress(db, SERIES)).next_before is None
