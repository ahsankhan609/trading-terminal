"""Chart data, against a real but temporary database."""

import calendar
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from conftest import TOKEN

from macro_terminal import charts, history
from macro_terminal.api import create_app
from macro_terminal.candles import ICMARKETS_CLOCK, Candle, server_to_utc
from macro_terminal.history import Series
from macro_terminal.prices import Loader

START = datetime(2026, 7, 6, 21, 0, tzinfo=UTC)  # midnight on the broker's clock
MINUTE = timedelta(minutes=1)
AUTH = {"X-MT-Token": TOKEN}


@pytest.fixture
async def gold(database):
    id = await database.pool.fetchval("SELECT id FROM instruments WHERE symbol = 'GOLD'")
    return Series(id, "XAUUSD", "GOLD", "1m", "icmarkets", False)


async def bars(database, series, timeframe, before, limit):
    row = await database.pool.fetchrow(
        "SELECT * FROM instruments WHERE id = $1", series.instrument_id
    )
    return (await charts.page(database.pool, row, timeframe, before, limit)).bars


def minutes(count, first=0):
    return [
        Candle(START + i * MINUTE, i, i + 0.5, i - 0.5, i + 0.25, 1, 0.1)
        for i in range(first, first + count)
    ]


async def test_pages_are_oldest_first_and_do_not_overlap(database, gold):
    await history.save(database.pool, gold, minutes(10))
    newest = await bars(database, gold, "1m", None, 4)
    start = int(START.timestamp())
    assert [b[0] for b in newest] == [start + 60 * i for i in (6, 7, 8, 9)]
    assert newest[-1] == (start + 540, 9, 9.5, 8.5, 9.25, 1)
    before = datetime.fromtimestamp(newest[0][0], UTC)
    older = await bars(database, gold, "1m", before, 100)
    assert [b[0] for b in older] == [start + 60 * i for i in range(6)]


@pytest.mark.parametrize("complete", [False, True])
async def test_candles_with_long_gaps_are_all_found(database, gold, complete):
    """A page is first looked for in the time that it usually takes."""
    daily = gold._replace(timeframe="1d")
    far = [START - timedelta(days=d) for d in (9000, 4000, 3999, 400, 2, 1, 0)]
    await history.save(database.pool, daily, [Candle(at, 1, 1, 1, 1, 1, None) for at in far])
    await database.pool.execute("UPDATE history SET complete = $1", complete)
    times = [int(at.timestamp()) for at in far]
    for limit in (1, 3, 4, 6, 7, 100):
        assert [b.time for b in await bars(database, daily, "1d", None, limit)] == times[-limit:]
    assert [b.time for b in await bars(database, daily, "1d", far[3], 2)] == times[1:3]
    assert await bars(database, daily, "1d", far[0], 5) == []


async def test_calculated_timeframes(database, gold):
    await history.save(database.pool, gold, minutes(120))
    for timeframe, count in {"2m": 60, "3m": 40}.items():
        found = await bars(database, gold, timeframe, None, 1000)
        assert len(found) == count
        assert found[-1].close == 119.25


async def test_longer_candles_are_put_together(database, gold):
    hours = [
        Candle(START + i * 60 * MINUTE, i, i + 0.5, i - 0.5, i + 0.25, 1, None) for i in range(72)
    ]
    del hours[0]  # like gold, which opens an hour after midnight
    await history.save(database.pool, gold._replace(timeframe="1h"), hours)
    start = int(START.timestamp())
    for timeframe, size in {"2h": 2, "3h": 3, "6h": 6, "12h": 12}.items():
        found = await bars(database, gold, timeframe, None, 1000)
        assert [b.time for b in found] == [start + i * size * 3600 for i in range(72 // size)]
        assert found[1][1:] == (size, 2 * size - 0.5, size - 0.5, 2 * size - 0.75, size)
        for limit in (1, 2, 3):
            assert await bars(database, gold, timeframe, None, limit) == found[-limit:]
            before = datetime.fromtimestamp(found[-1].time, UTC)
            page = await bars(database, gold, timeframe, before, limit)
            assert page == found[-1 - limit : -1]


async def test_candles_of_45_minutes(database, gold):
    quarters = [
        Candle(START + i * 15 * MINUTE, i, i + 0.5, i - 0.5, i + 0.25, 1, None) for i in range(12)
    ]
    await history.save(database.pool, gold._replace(timeframe="15m"), quarters)
    start = int(START.timestamp())
    found = await bars(database, gold, "45m", None, 100)
    assert [b.time for b in found] == [start + i * 2700 for i in range(4)]
    assert found[1][1:] == (3, 5.5, 2.5, 5.25, 3)
    before = datetime.fromtimestamp(found[-1].time, UTC)
    assert await bars(database, gold, "45m", before, 2) == found[1:3]


def on_broker_clock(day):
    """When the broker's day opens: on the evening before in UTC."""
    return server_to_utc(calendar.timegm(day.timetuple()), ICMARKETS_CLOCK)


def weekdays(first, last, price=0):
    """One daily candle for each, with prices that tell the days apart."""
    days = (first + timedelta(days=i) for i in range((last - first).days + 1))
    return [
        Candle(on_broker_clock(d), p, p + 0.5, p - 0.5, p + 0.25, 1, None)
        for d in days
        if d.weekday() < 5
        for p in [price + (d - date(2020, 1, 1)).days]
    ]


def by_calendar(candles, months):
    """What the candles of so many months have to be."""
    groups = {}
    for c in candles:
        day = (c.ts + timedelta(hours=12)).date()
        groups.setdefault((day.year, (day.month - 1) // months), []).append(c)
    return [
        (
            int(on_broker_clock(date(year, part * months + 1, 1)).timestamp()),
            g[0].open,
            max(c.high for c in g),
            min(c.low for c in g),
            g[-1].close,
            len(g),
        )
        for (year, part), g in groups.items()
    ]


async def pages(database, series, timeframe, limit):
    """All candles, loaded as a chart that is scrolled back does."""
    found, before = [], None
    while page := await bars(database, series, timeframe, before, limit):
        found = page + found
        before = datetime.fromtimestamp(page[0].time, UTC)
        assert len(found) < 1000
    return found


@pytest.mark.parametrize(("timeframe", "months"), [("3mo", 3), ("6mo", 6), ("12mo", 12)])
async def test_quarters_half_years_and_years(database, gold, timeframe, months):
    daily = gold._replace(timeframe="1d")
    days = weekdays(date(2022, 1, 3), date(2026, 5, 29))
    await history.save(database.pool, daily, days, complete=True)
    expected = by_calendar(days, months)
    found = await bars(database, daily, timeframe, None, 1000)
    assert found == expected
    # A year begins on the evening before in UTC.
    assert datetime.fromtimestamp(found[-1].time, UTC).year == 2025 or months != 12
    for limit in (1, 2, 3, 100):
        assert await bars(database, daily, timeframe, None, limit) == expected[-limit:]
        assert await pages(database, daily, timeframe, limit) == expected


@pytest.mark.parametrize("first", [date(2025, 2, 20), date(2025, 3, 20), date(2025, 1, 20)])
async def test_a_first_quarter_that_began_late_is_left_out(database, gold, first):
    daily = gold._replace(timeframe="1d")
    days = weekdays(first, date(2025, 12, 31))
    await history.save(database.pool, daily, days, complete=True)
    expected = by_calendar(days, 3)[1:]
    assert await bars(database, daily, "3mo", None, 100) == expected
    assert await pages(database, daily, "3mo", 2) == expected


async def test_quarters_continue_with_the_older_source(database, gold):
    """The quarter in which the main source starts comes wholly from the older one."""
    db = database.pool
    old_id = await db.fetchval("SELECT id FROM instruments WHERE symbol = 'GOLD.MQ'")
    main = gold._replace(timeframe="1d")
    new = weekdays(date(2025, 3, 20), date(2025, 12, 31))
    old = weekdays(date(2024, 1, 2), date(2025, 8, 29), price=10_000)
    await history.save(db, main, new, complete=True)
    await history.save(db, main._replace(instrument_id=old_id), old, complete=True)
    before_april = [c for c in old if c.ts < on_broker_clock(date(2025, 4, 1))]
    expected = by_calendar(before_april, 3) + by_calendar(new, 3)[1:]
    row = await db.fetchrow("SELECT * FROM instruments WHERE id = $1", gold.instrument_id)
    page = await charts.page(db, row, "3mo", None, 100)
    assert page.bars == expected
    assert page.older == [charts.Older(source="MetaQuotes", until=page.bars[5].time)]
    for limit in (1, 2, 3, 4, 5):
        assert await pages(database, main, "3mo", limit) == expected


async def test_an_indicator_on_quarters(database, gold, db_config):
    days = weekdays(date(2022, 1, 3), date(2025, 12, 31))
    await history.save(database.pool, gold._replace(timeframe="1d"), days, complete=True)
    closes = [bar[4] for bar in by_calendar(days, 3)]
    app = create_app(db_config)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test", headers=AUTH
        ) as client,
    ):
        while (await client.get("/health")).json()["state"] != "connected":
            pass
        params = {"symbol": "GOLD", "timeframe": "3mo", "length": 4, "limit": 5}
        answer = await client.get("/indicators/sma", params=params)
    assert answer.status_code == 200, answer.text
    (line,) = answer.json()["lines"].values()
    assert line == pytest.approx([sum(closes[i - 3 : i + 1]) / 4 for i in range(-5 + 16, 16)])


async def test_the_newest_candle_follows_the_minutes(database, gold):
    """A daily candle is loaded once an hour, but the chart shows what happened since."""
    db = database.pool
    stored = [
        Candle(START - timedelta(days=1), 1, 9, 0, 5, 50, 0.1),
        Candle(START, 0, 3, -2, 1, 2, 0.1),
    ]
    await history.save(db, gold._replace(timeframe="1d"), stored)
    await history.save(db, gold, minutes(10))
    first, last = await bars(database, gold, "1d", None, 10)
    assert first[1:] == (1, 9, 0, 5, 50)
    assert last[1:] == (0, 9.5, -2, 9.25, 10)
    (month,) = await bars(database, gold, "1mo", None, 10)
    assert month[1:5] == (1, 9.5, -2, 9.25)
    (quarter,) = await bars(database, gold, "3mo", None, 10)
    assert quarter[1:5] == (1, 9.5, -2, 9.25)

    older = await bars(database, gold, "1d", START + MINUTE, 10)
    assert older[-1][1:] == (0, 3, -2, 1, 2), "an older page is shown as it is stored"


async def test_years_before_come_from_the_older_source(database, gold):
    """Shown together and marked, but only when the main source has nothing more to load."""
    db = database.pool
    old_id = await db.fetchval("SELECT id FROM instruments WHERE symbol = 'GOLD.MQ'")
    day = timedelta(days=1)

    def days(first, count, price):
        return [Candle(START + i * day, *[price] * 4, 1, None) for i in range(first, first + count)]

    main, old = (
        gold._replace(instrument_id=i, timeframe="1d") for i in (gold.instrument_id, old_id)
    )
    await history.save(db, main, days(0, 5, 2.0))
    await history.save(db, old, days(-40, 43, 1.0))  # it goes on for a while after the main one
    row = await db.fetchrow("SELECT * FROM instruments WHERE id = $1", gold.instrument_id)
    set_complete = (
        "INSERT INTO history (instrument_id, timeframe, complete) VALUES ($1, '1d', $2)"
        " ON CONFLICT (instrument_id, timeframe) DO UPDATE SET complete = $2"
    )
    await db.execute(set_complete, gold.instrument_id, False)
    loading = await charts.page(db, row, "1d", None, 100)
    assert (len(loading.bars), loading.older) == (5, [])

    await db.execute(set_complete, gold.instrument_id, True)
    page = await charts.page(db, row, "1d", None, 20)
    start = int(START.timestamp())
    assert [b.close for b in page.bars] == [1.0] * 15 + [2.0] * 5
    assert page.older == [charts.Older(source="MetaQuotes", until=start)]
    before = datetime.fromtimestamp(page.bars[0].time, UTC)
    rest = await charts.page(db, row, "1d", before, 100)
    assert (len(rest.bars), rest.bars[-1].time) == (25, page.bars[0].time - 86400)
    assert (await charts.page(db, row, "1d", None, 5)).older == []

    # A third source goes on where the second one ends.
    third_id = await db.fetchval("SELECT id FROM instruments WHERE symbol = 'GOLD.YAHOO'")
    await history.save(db, main._replace(instrument_id=third_id), days(-60, 30, 0.5))
    page = await charts.page(db, row, "1d", None, 100)
    assert [b.close for b in page.bars] == [0.5] * 20 + [1.0] * 40 + [2.0] * 5
    assert [(o.source, o.until) for o in page.older] == [
        ("MetaQuotes", start),
        ("Yahoo Finance futures", start - 40 * 86400),
    ]
    before = datetime.fromtimestamp(page.bars[30].time, UTC)
    assert [b.close for b in (await charts.page(db, row, "1d", before, 15)).bars] == (
        [0.5] * 5 + [1.0] * 10
    )

    # START is 7 July: the main source misses the first days of that month, the older one has them.
    await db.execute(set_complete, gold.instrument_id, True)
    await history.save(db, main, days(30, 1, 3.0))
    months = await charts.page(db, row, "1mo", None, 100)
    assert [(b.open, b.close) for b in months.bars] == [(0.5, 0.5), (1, 1), (1, 1), (3, 3)]
    assert months.older[0].until == months.bars[-1].time


@pytest.mark.parametrize(
    ("start", "timeframe", "asset_class", "end"),
    [
        ("2026-12-24T15:35", "5m", "metal", "2026-12-24T15:40"),
        ("2026-12-24T14:00", "4h", "metal", "2026-12-24T18:00"),
        ("2026-12-23T22:00", "1d", "metal", "2026-12-24T22:00"),
        ("2026-12-19T22:00", "1w", "metal", "2026-12-25T22:00"),  # the market closes on Friday
        ("2026-12-19T22:00", "1w", "crypto", "2026-12-26T22:00"),
        ("2026-12-21T05:00", "1w", "index", "2026-12-25T22:00"),  # Yahoo's week, from Monday
        ("2026-12-24T06:00", "1d", "rate", "2026-12-24T20:00"),
        ("2026-11-30T22:00", "1mo", "fx", "2026-12-31T22:00"),
        ("2026-10-31T21:00", "1mo", "fx", "2026-11-30T22:00"),  # the clocks change in between
        ("2027-01-01T05:00", "1mo", "fx", "2027-01-29T22:00"),  # it ends on a Sunday
        ("2026-12-24T14:15", "45m", "metal", "2026-12-24T15:00"),
        ("2026-12-24T13:00", "3h", "metal", "2026-12-24T16:00"),
        ("2026-09-30T21:00", "3mo", "fx", "2026-12-31T22:00"),
        ("2026-12-31T22:00", "6mo", "fx", "2027-06-30T21:00"),
        ("2025-12-31T22:00", "12mo", "fx", "2026-12-31T22:00"),
        ("2026-12-31T22:00", "12mo", "fx", "2027-12-31T22:00"),
    ],
)
def test_when_a_candle_closes(start, timeframe, asset_class, end):
    start, end = (datetime.fromisoformat(t).replace(tzinfo=UTC) for t in (start, end))
    assert charts.closes(int(start.timestamp()), timeframe, asset_class) == end


async def test_volume_of_every_source_is_kept(database, gold):
    db = database.pool
    rows = {r["symbol"]: r for r in await db.fetch("SELECT * FROM instruments")}
    for symbol, first, volume in (("US100", 0, 9), ("US100.YAHOO", -5, 4e9)):
        series = gold._replace(instrument_id=rows[symbol]["id"], timeframe="1d")
        days = [START + timedelta(days=first + i) for i in range(5)]
        candles = [Candle(day, 1, 1, 1, 1, volume, None) for day in days]
        await history.save(db, series, candles, complete=True)
    page = await charts.page(db, rows["US100"], "1d", None, 100)
    assert [b.volume for b in page.bars] == [4e9] * 5 + [9] * 5


async def test_the_route(database, gold, db_config):
    await history.save(database.pool, gold, minutes(3))
    app = create_app(db_config)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test", headers=AUTH
        ) as client,
    ):
        while (await client.get("/health")).json()["state"] != "connected":
            pass
        get = {"symbol": "GOLD", "timeframe": "1m"}
        assert len((await client.get("/candles", params=get)).json()["bars"]) == 3
        before = (START + MINUTE).isoformat()
        assert (
            len((await client.get("/candles", params=get | {"before": before})).json()["bars"]) == 1
        )
        assert (await client.get("/candles", params=get | {"symbol": "X"})).status_code == 404
        rsi = {"length": 2, "limit": 1}
        found = (await client.get("/indicators/rsi", params=get | rsi)).json()
        assert found["lines"] == {"rsi": [100.0]}
        assert (await client.get("/indicators/rsi", params=get | {"length": 0})).status_code == 422
        assert (await client.get("/indicators/none", params=get)).status_code == 404
        assert "calculate" not in (await client.get("/indicators")).json()[0]
        for wrong in ({"timeframe": "7m"}, {"limit": 0}, {"limit": 99999}):
            assert (await client.get("/candles", params=get | wrong)).status_code == 422


async def test_minutes_on_screen_are_loaded_more_often():
    gold, silver = (Series(i, n, n, "1m", "icmarkets", False) for i, n in enumerate(("G", "S")))
    loader = Loader(
        None,
        [gold, silver],
        spans={},
        overlap=lambda tf: MINUTE,
        refresh=lambda tf: MINUTE,
        on_screen=timedelta(seconds=5),
    )
    loader._refresh_at = {gold: 99.0, silver: 99.0}
    loader.look_at({"G"})
    assert loader._refresh_at == {gold: 0.0, silver: 99.0}, "at once when a chart opens"
    loader._refresh_at[gold] = 50.0
    loader.look_at({"G", "S"})
    assert loader._refresh_at == {gold: 50.0, silver: 0.0}
