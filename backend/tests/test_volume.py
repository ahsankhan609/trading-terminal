"""The volume at each price, the sums for an anchored average, and the drawings themselves."""

import asyncio
from datetime import UTC, datetime, timedelta

import httpx
import numpy as np
import pytest
from conftest import TOKEN

from macro_terminal import volume
from macro_terminal.api import create_app
from macro_terminal.candles import NEW_YORK
from macro_terminal.volume import Candles, Wanted, calculate

START = datetime(2026, 7, 6, 21, 0, tzinfo=UTC)  # midnight on the broker's clock
MINUTE = timedelta(minutes=1)


def candles(*rows):
    """Rows of open, high, low, close and volume, one for each minute."""
    columns = np.array(rows, dtype=float).T
    return Candles(np.arange(len(rows)) * 60, *columns)


def test_the_volume_is_spread_over_the_range_of_each_candle():
    found = calculate(
        candles((10, 12, 10, 12, 100), (12, 12, 11, 11, 50), (11, 11, 11, 11, 7)),
        "1m",
        0.01,
        Wanted(size=2, share=70, grouped=True),
    )
    assert (found.low, found.step) == (10, 1)
    assert found.up == pytest.approx([50, 57])  # an unchanged price counts as up
    assert found.down == pytest.approx([0, 50])  # a price on an edge belongs to the row above
    assert (found.poc, found.vah, found.val) == (11.5, 12, 11)  # with 10 to 11 it is all


def test_the_value_area_grows_to_the_side_with_more_volume():
    levels = volume._levels(np.array([5.0, 10, 40, 20, 15, 10]), 100, 1, 0.68)
    assert levels == (102.5, 104, 102)  # 40 and 20; with 15 more it would be 75 of 100
    assert volume._levels(np.array([1.0, 9, 2]), 0, 1, 1) == (1.5, 3, 0)
    # Equal rows: the upper one first, then the one nearer to the most traded price.
    assert volume._levels(np.array([1.0, 5, 9, 5, 5]), 0, 1, 0.6) == (2.5, 4, 2)
    assert volume._levels(np.array([1.0, 5, 9, 5, 5]), 0, 1, 0.8) == (2.5, 4, 1)


def test_ticks_per_row():
    c = candles((10, 12, 10, 12, 100), (12, 12, 10, 10, 60))
    found = calculate(c, "1m", 0.01, Wanted(layout="ticks", size=25))
    assert (len(found.up), found.step) == (8, 0.25)
    assert sum(found.up) == pytest.approx(100)
    assert sum(found.down) == pytest.approx(60)
    tall = candles((10, 1000, 10, 12, 100))
    assert len(calculate(tall, "1m", 0.01, Wanted(layout="least", size=1)).up) == 1500
    with pytest.raises(volume.NoVolume, match="rows"):
        calculate(candles((10, 1000, 10, 12, 100)), "1m", 0.01, Wanted(layout="ticks", size=1))


def test_the_developing_levels_end_at_the_final_ones():
    rows = [(i, i + 2, i - 1, i + 1, 10 + i) for i in range(50, 90)]
    found = calculate(candles(*rows), "1m", 0.01, Wanted(size=100, developing=True))
    assert len(found.developing) == 40
    assert found.developing[-1] == (
        39 * 60,
        found.poc,
        found.vah,
        found.val,
        found.vwap,
        found.deviation,
    )
    assert found.developing[0][1] < 53


def test_the_fast_way_is_the_same_as_looking_at_every_candle():
    chance = np.random.default_rng(1)
    low = chance.uniform(100, 110, 500)
    high = low + chance.choice([0, 0.01, 0.5, 7], 500)
    c = Candles(np.arange(500), low, high, low, high, chance.uniform(0, 1e6, 500))
    edges = 100 + np.arange(321) * 0.0625
    height = np.maximum(high - low, 1e-9)
    slow = np.diff(np.clip((edges[:, None] - low) / height, 0, 1) @ c.volume)
    fast = volume._spread(c, 100, 0.0625, 320)
    assert fast.sum() == pytest.approx(c.volume.sum())
    assert fast == pytest.approx(slow, abs=c.volume.sum() * 1e-4)


def test_the_levels_do_not_change_with_the_rows_on_screen():
    chance = np.random.default_rng(2)
    middle = 100 + np.cumsum(chance.normal(0, 0.3, 600))
    c = Candles(np.arange(600) * 60, middle, middle + 0.4, middle - 0.4, middle, np.full(600, 10.0))
    coarse, fine = (calculate(c, "1m", 0.01, Wanted(size=n, sensitivity=10)) for n in (20, 400))
    levels = ("poc", "vah", "val", "vwap", "deviation", "peaks", "valleys")
    assert [getattr(coarse, n) for n in levels] == [getattr(fine, n) for n in levels]
    assert (fine.vwap, fine.deviation) == pytest.approx((middle.mean(), middle.std()))
    assert calculate(c, "1m", 0.01, Wanted(size=20, grouped=True)).poc != coarse.poc


def test_peaks_valleys_and_thin_places():
    row = np.arange(300)

    def hill(at, height):
        return height * np.exp(-0.5 * ((row - at) / 15) ** 2)

    traded = hill(60, 100) + hill(160, 60) + hill(260, 10)
    assert volume._nodes(traded, 12) == ([60, 160], [111])  # the third is too small
    peaks, valleys = volume._nodes(traded, 5)
    assert (len(peaks), len(valleys)) == (3, 2)
    assert volume._nodes(traded, 70) == ([60], [])
    [(first, last)] = volume._thin(traded)  # beside the third hill there is too little volume
    assert first < 111 < last
    assert traded[first : last + 1].max() <= 60 * 0.55


def test_smoothing_keeps_what_is_even():
    even = np.full(50, 7.0)
    assert volume._curve(even, 8, 1) == pytest.approx(even)
    rough = np.tile([0.0, 10], 25)
    assert np.ptp(volume._curve(rough, 4, 4)[10:-10]) < 0.1
    assert volume._curve(rough, 0, 0).tolist() == rough.tolist()


def test_only_some_hours_count():
    # In March New York is on summer time two weeks before London.
    for day, opens in ((2, 14), (12, 13), (30, 13)):
        begin = datetime(2026, 3, day, opens, 29, tzinfo=UTC)
        times = int(begin.timestamp()) + np.arange(3) * 60
        c = Candles(times, *(np.arange(3.0) for _ in range(5)))
        regular = Wanted(zone="America/New_York", opens=570, closes=960)
        assert volume._chosen(c, "1m", regular).open.tolist() == [1, 2]
        night = Wanted(zone="America/New_York", opens=960, closes=570)
        assert volume._chosen(c, "1m", night).open.tolist() == [0]
    with pytest.raises(volume.NoVolume, match="hours"):
        volume._chosen(c, "1h", regular)


async def test_each_day_has_its_own(database):
    now = datetime.now(UTC)
    midnight = (now.astimezone(NEW_YORK) + timedelta(hours=7)).date()
    rows = []
    for back in range(5):
        # Noon in New York. Each day is 10 higher than the one after it, and the last one goes up.
        noon = datetime.combine(midnight - timedelta(days=back), datetime.min.time(), NEW_YORK)
        price = 100 + back * 10
        begin = noon.astimezone(UTC) - timedelta(hours=6)
        if back:
            rows += [(begin + i * MINUTE, price, price + 1, price, price, 5) for i in range(60)]
        else:
            rows.append((begin, 100, 112, 100, 111, 5))
    long_ago = (rows[-1][0] - timedelta(days=9), 1, 1, 1, 1, 1)
    await insert(database, "GOLD", "1m", [*rows, long_ago])
    await insert(database, "GOLD", "1d", [long_ago])
    wanted = Wanted(size=10, touched=True)
    found = await volume.days(database.pool, await gold(database), 2, False, wanted)
    assert [d.low for d in found] == [120, 110]
    assert [d.touched.poc is None for d in found] == [True, False]  # only 110 was reached again
    assert found[1].start < rows[60][0].timestamp() < found[1].end == found[0].end + 86400
    [newest] = await volume.days(database.pool, await gold(database), 2, True, wanted)
    assert (newest.low, newest.touched) == (100, None)


async def insert(database, symbol, timeframe, rows):
    id = await database.pool.fetchval("SELECT id FROM instruments WHERE symbol = $1", symbol)
    await database.pool.executemany(
        "INSERT INTO candles (instrument_id, timeframe, ts, bid_open, bid_high, bid_low, bid_close,"
        " volume) VALUES ($1, $2, $3, $4, $5, $6, $7, $8)",
        [(id, timeframe, *row) for row in rows],
    )


async def gold(database):
    return await database.pool.fetchrow("SELECT * FROM instruments WHERE symbol = 'GOLD'")


async def test_the_shortest_candles_are_used(database):
    day = timedelta(days=1)
    await insert(database, "GOLD", "1d", [(START - day, 10, 20, 10, 20, 9), (START, 1, 2, 1, 2, 9)])
    hours = [(START - day + i * 60 * MINUTE, 10, 20, 10, 20, 60) for i in range(26)]
    await insert(database, "GOLD", "1h", hours)
    # The last hour was loaded early, so it lacks the newest minutes.
    minutes = [(START + (60 + i) * MINUTE, 10, 20, 10, 20, 2) for i in range(60)]
    await insert(database, "GOLD", "1m", minutes)
    end = START + day
    wanted = Wanted(size=10)
    found = await volume.profile(database.pool, await gold(database), START - day, end, wanted)
    assert found.timeframe == "1h"
    assert sum(found.up) == pytest.approx(25 * 60 + 120)
    found = await volume.profile(
        database.pool, await gold(database), START + 90 * MINUTE, end, wanted
    )
    assert (found.timeframe, sum(found.up)) == ("1m", pytest.approx(60))


async def test_older_volume_is_made_comparable(database):
    await database.pool.execute(
        "INSERT INTO instruments (symbol, name, asset_class, price_decimals, sort_order,"
        " in_watchlist, feed)"
        " SELECT 'GOLD.MQ', name, asset_class, price_decimals, 99, false, feed FROM instruments"
        " WHERE symbol = 'GOLD' ON CONFLICT DO NOTHING"
    )
    day = timedelta(days=1)
    await insert(
        database, "GOLD.MQ", "1d", [(START + i * day, 10, 10, 10, 10, 5) for i in range(-3, 2)]
    )
    await insert(database, "GOLD", "1d", [(START + i * day, 20, 20, 20, 20, 50) for i in range(4)])
    found = await volume.sums(
        database.pool, await gold(database), "1d", START - 2 * day, START + 2 * day, "hlc3"
    )
    assert (found.volume, found.money, found.squares) == (200, 3000, 50_000)
    assert [(f.until, f.factor) for f in found.factors] == [(int(START.timestamp()), 10)]
    nothing = await volume.sums(database.pool, await gold(database), "1d", START, START, "open")
    assert (nothing.volume, nothing.factors) == (0, [])


async def test_the_windows_can_ask(database, db_config):
    await insert(database, "GOLD", "1d", [(START, 10, 20, 10, 15, 9)])
    await insert(database, "DXY", "1d", [(START, 10, 20, 10, 15, None)])
    app = create_app(db_config)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app),
            base_url="http://api",
            headers={"X-MT-Token": TOKEN},
        ) as client,
    ):
        for _ in range(200):
            if (await client.get("/health")).json()["state"] == "connected":
                break
            await asyncio.sleep(0.05)
        ask = {"symbol": "GOLD", "start": START.isoformat()}
        assert (await client.get("/volume/profile", params=ask)).json()["low"] == 10
        no_volume = await client.get("/volume/profile", params=ask | {"symbol": "DXY"})
        assert no_volume.status_code == 422
        assert "No volume" in no_volume.json()["detail"]
        for wrong in ({"size": 5000}, {"zone": "Mars/Base"}, {"smooth_low": 13}):
            bad = await client.get("/volume/profile", params=ask | wrong)
            assert bad.status_code == 422
        none = await client.get("/volume/days", params={"symbol": "GOLD", "days": 5})
        assert none.status_code == 422

        assert (await client.get("/drawings", params={"symbol": "GOLD"})).json() is None
        line = {"key": "a", "tool": "trend", "points": [{"time": 1, "price": 2.5}]}
        for shapes in ([line], []):
            await client.put("/drawings", json={"symbol": "GOLD", "shapes": shapes})
            assert (await client.get("/drawings", params={"symbol": "GOLD"})).json() == shapes
        unknown = await client.put("/drawings", json={"symbol": "NOPE", "shapes": []})
        assert unknown.status_code == 404

        look = {"tool": "rectangle", "name": "Zone", "content": {"border": {"on": False}}}
        await client.put("/drawings/templates", json=look)
        await client.put("/drawings/templates", json=look | {"name": "", "content": {}})
        saved = (await client.get("/drawings/templates")).json()
        assert saved == [look | {"name": "", "content": {}}, look]
        await client.delete("/drawings/templates", params={"tool": "rectangle", "name": "Zone"})
        assert len((await client.get("/drawings/templates")).json()) == 1
