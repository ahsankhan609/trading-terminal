"""The price before each news item, what went the other way, and the moods of a day."""

from datetime import UTC, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient

from macro_terminal import news_prices
from macro_terminal.api import create_app
from macro_terminal.news import Filter, headlines
from macro_terminal.prices import Quote
from tests.conftest import TOKEN

NOW = datetime.now(UTC).replace(second=0, microsecond=0)
AGO = NOW - timedelta(hours=2)  # when the news came, if not said otherwise


@pytest.fixture
async def db(database):
    await database.pool.execute("UPDATE instruments SET in_watchlist = symbol IN ('GOLD', 'BRENT')")
    return database.pool


async def instrument(db, symbol):
    return await db.fetchval("SELECT id FROM instruments WHERE symbol = $1", symbol)


async def candle(db, symbol, start, price, timeframe="1m"):
    await db.execute(
        "INSERT INTO candles (instrument_id, timeframe, ts, bid_open, bid_high, bid_low, bid_close)"
        " VALUES ($1, $4, $2, $3, $3, $3, $3)",
        await instrument(db, symbol),
        start,
        price,
        timeframe,
    )


async def news(db, title, at=AGO, *, story=None, direct=True, **ratings):
    """`ratings` has the mood for each symbol, such as GOLD=0.5. None: not rated."""
    news_id = await db.fetchval(
        "INSERT INTO news (published_at, title, source_api, content_hash, story)"
        " VALUES ($1, $2, 'test', $2, $3) RETURNING id",
        at,
        title,
        story,
    )
    for symbol, rating in ratings.items():
        await db.execute(
            "INSERT INTO news_instruments (news_id, instrument_id, sentiment, direct)"
            " VALUES ($1, $2, $3, $4)",
            news_id,
            await instrument(db, symbol),
            rating,
            direct,
        )
    return news_id


def quote(symbol, bid, time=NOW):
    return Quote(symbol=symbol, source="icmarkets", bid=bid, ask=None, change_pct=None, time=time)


async def listed(db, *, symbol=None, against=None, before=None, limit=50):
    """As the route /news does it."""
    ids = None if against is None else await news_prices.other_way(db, against, symbol)
    wanted = Filter(symbol=symbol, watchlist=not symbol, moves=False, ids=ids)
    found = await headlines(db, wanted, before=before, limit=limit)
    return await news_prices.with_prices(db, found)


async def titles(db, **wanted):
    return [item.title for item in await listed(db, **wanted)]


async def test_the_price_is_the_last_one_before_the_news(db):
    at = AGO + timedelta(seconds=30)  # in the middle of a candle
    await candle(db, "GOLD", AGO - timedelta(minutes=2), 100.0)
    await candle(db, "GOLD", AGO - timedelta(minutes=1), 101.0)
    await candle(db, "GOLD", AGO, 102.0)  # had not ended yet
    await candle(db, "GOLD", AGO + timedelta(minutes=1), 103.0)
    await news(db, "Now", at, GOLD=0.5)
    [item] = await listed(db)
    assert (item.prices, item.price_times) == ([101.0], [AGO])


async def test_the_price_of_a_weekend_is_that_of_friday_but_not_older_than_four_days(db):
    await candle(db, "GOLD", AGO - timedelta(days=2), 100.0)
    await candle(db, "BRENT", AGO - timedelta(days=4, minutes=2), 70.0)
    await news(db, "Weekend", GOLD=0.5, BRENT=0.5)
    [item] = await listed(db)
    found = dict(zip(item.symbols, item.prices, strict=True))
    assert found == {"GOLD": 100.0, "BRENT": None}
    assert len(item.price_times) == len(item.symbols) == 2
    assert item.price_times[item.symbols.index("BRENT")] is None


async def test_missing_minutes_are_found_in_the_candles_of_five_minutes(db):
    """Else the price of days ago would count, although the market was open."""
    await candle(db, "GOLD", AGO - timedelta(days=2), 90.0)
    await candle(db, "GOLD", AGO - timedelta(minutes=8), 100.0, "5m")
    await candle(db, "GOLD", AGO - timedelta(minutes=3), 101.0, "5m")  # had not ended yet
    await candle(db, "BRENT", AGO - timedelta(minutes=6), 70.0, "5m")
    await candle(db, "BRENT", AGO - timedelta(minutes=1), 71.0)
    await news(db, "Now", GOLD=0.5, BRENT=0.5)
    [item] = await listed(db)
    assert dict(zip(item.symbols, item.prices, strict=True)) == {"GOLD": 100.0, "BRENT": 71.0}


async def test_the_price_went_the_other_way(db):
    for symbol in ("GOLD", "BRENT"):
        await candle(db, symbol, NOW - timedelta(days=2), 100.0)
    await news(db, "Good and fell", GOLD=0.5)
    await news(db, "Bad and rose", BRENT=-0.5)
    await news(db, "Good and rose", BRENT=0.5)
    await news(db, "Hardly rated", GOLD=0.1)
    await news(db, "Not rated", GOLD=None)
    await news(db, "Only moves", direct=False, GOLD=0.5)
    await news(db, "Too old", NOW - timedelta(hours=25), GOLD=0.5)
    quotes = [quote("GOLD", 99.9), quote("BRENT", 100.1)]
    assert set(await titles(db, against=quotes)) == {"Good and fell", "Bad and rose"}
    assert await titles(db, against=quotes, symbol="GOLD") == ["Good and fell"]
    # The same in pages of one.
    [first] = await listed(db, against=quotes, limit=1)
    [second] = await listed(db, against=quotes, before=first.id, limit=1)
    assert (first.title, second.title) == ("Bad and rose", "Good and fell")
    assert await titles(db, against=quotes, before=second.id) == []
    assert await titles(db, against=[quote("GOLD", 99.96), quote("BRENT", 100.04)]) == []
    assert await titles(db, against=[quote("GOLD", 99.9, NOW - timedelta(days=1))]) == []
    assert await titles(db, against=[]) == []


async def test_only_the_instrument_that_was_asked_for_counts_against(db):
    await candle(db, "GOLD", NOW - timedelta(days=1), 100.0)
    await candle(db, "BRENT", NOW - timedelta(days=1), 100.0)
    await news(db, "Both", GOLD=0.5, BRENT=0.5)
    quotes = [quote("GOLD", 101.0), quote("BRENT", 99.0)]
    assert await titles(db, against=quotes) == ["Both"]
    assert await titles(db, against=quotes, symbol="BRENT") == ["Both"]
    assert await titles(db, against=quotes, symbol="GOLD") == []


async def test_a_story_counts_once_in_the_moods(db):
    first = await news(db, "Story", GOLD=0.9)
    await news(db, "Same story", story=first, GOLD=-0.3)  # together 0.3, which is good
    await news(db, "Bad", GOLD=-0.5)
    await news(db, "Flat", GOLD=0.0)
    await news(db, "Not rated", GOLD=None)
    await news(db, "Only moves", direct=False, GOLD=0.5)
    await news(db, "Too old", NOW - timedelta(hours=25), GOLD=0.5)
    found = {m.symbol: (m.good, m.bad, m.neutral) for m in await news_prices.moods(db)}
    assert found == {"GOLD": (1, 1, 1), "BRENT": (0, 0, 0)}
    order = await db.fetch("SELECT symbol FROM instruments WHERE in_watchlist ORDER BY sort_order")
    assert list(found) == [r["symbol"] for r in order]


async def test_news_without_an_instrument_has_no_prices(db):
    await news(db, "About nothing here")
    [item] = await news_prices.with_prices(db, await headlines(db))
    assert (item.symbols, item.prices, item.price_times) == ([], [], [])


async def test_the_routes(db, db_config):
    """The list and the opened item have the prices, and `against` works with the other filters."""
    app = create_app(db_config)
    head = {"X-MT-Token": TOKEN}
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://localhost") as client,
    ):
        await db.execute("UPDATE instruments SET in_watchlist = symbol = 'GOLD'")
        await candle(db, "GOLD", AGO - timedelta(minutes=1), 100.0)
        news_id = await news(db, "Good and fell", GOLD=0.5)
        [item] = (await client.get("/news?watchlist=true", headers=head)).json()
        assert item["prices"] == [100.0]
        opened = (await client.get(f"/news/{news_id}", headers=head)).json()
        assert (opened["prices"], opened["price_times"]) == ([100.0], item["price_times"])
        # No live price has come, so none went the other way.
        assert (await client.get("/news?against=true", headers=head)).json() == []
        moods = (await client.get("/news/moods", headers=head)).json()
        assert moods == [{"symbol": "GOLD", "good": 1, "bad": 0, "neutral": 0}]


async def test_the_routes_need_the_token(offline_config):
    app = create_app(offline_config)
    async with AsyncClient(transport=ASGITransport(app), base_url="http://localhost") as client:
        for path in ("/news", "/news/moods"):
            assert (await client.get(path)).status_code == 401
        too_many = await client.get("/news?limit=501", headers={"X-MT-Token": TOKEN})
        assert too_many.status_code == 422
