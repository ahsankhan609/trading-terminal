from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from macro_terminal import preparation, prices
from macro_terminal.candles import ICMARKETS_CLOCK
from macro_terminal.hours import Closure
from macro_terminal.mt5 import Mt5Link
from macro_terminal.prices import Broker, Prices, SourceStatus
from macro_terminal.sentiment import Rater
from macro_terminal.yahoo import Yahoo

NOW = datetime.now(UTC)


def a_service() -> Prices:
    link = Mt5Link(Path("terminal64.exe"))  # never opened here
    service = Prices(
        None, [Broker("icmarkets", "IC Markets", ICMARKETS_CLOCK, link, None)], Yahoo()
    )
    service._yahoo_status = SourceStatus(state="ok", message="")
    return service


async def add_story(db, title: str, symbols: dict[str, float | None], hours: int, **more) -> int:
    news_id = await db.fetchval(
        "INSERT INTO news (published_at, title, publisher, url, source_api, content_hash,"
        " rated_at, commented_at) VALUES ($1, $2, 'p', $2, 's', $2, $3, $4) RETURNING id",
        NOW - timedelta(hours=hours),
        title,
        NOW if any(m is not None for m in symbols.values()) else None,
        NOW if more.get("explained") else None,
    )
    for symbol, mood in symbols.items():
        await db.execute(
            "INSERT INTO news_instruments (news_id, instrument_id, sentiment)"
            " SELECT $1, id, $3 FROM instruments WHERE symbol = $2",
            news_id,
            symbol,
            mood,
        )
    return news_id


async def test_how_far_each_instrument_is(database):
    db = database.pool
    await db.execute(
        "INSERT INTO history (instrument_id, timeframe, complete, candles)"
        " SELECT id, t, t <> '1m', 100 FROM instruments, unnest(ARRAY['1m', '1h', '1d']) t"
        " WHERE symbol = 'GOLD'"
    )
    await add_story(db, "clear and explained", {"GOLD": 0.6}, 2, explained=True)
    await add_story(db, "clear", {"GOLD": -0.4}, 3)
    await add_story(db, "no effect", {"GOLD": 0.05}, 4)
    await add_story(db, "not rated", {"GOLD": None}, 5)
    await add_story(db, "too old", {"GOLD": 0.9}, 24 * 40)

    listed = {p.symbol: p for p in await preparation.overview(db, "GOLD")}
    gold = listed["GOLD"]
    assert (gold.charts, gold.charts_total, gold.candles, gold.first) == (2, 8, 300, True)
    assert (gold.news, gold.rated, gold.important, gold.explained) == (4, 3, 2, 1)
    assert listed["SILVER"].news == listed["SILVER"].charts == 0

    symbol = await db.fetchval("SELECT broker_symbol FROM instruments WHERE symbol = 'GOLD'")
    assert (await preparation.loaded(db))["icmarkets", symbol] == 25


async def test_news_about_the_chosen_one_is_rated_first(database):
    newest = await add_story(database.pool, "silver", {"SILVER": None}, 1)
    chosen = await add_story(database.pool, "gold", {"GOLD": None}, 3)
    await database.pool.execute("UPDATE news SET fetched_at = now()")  # there is no page to read
    rater = Rater(database, SimpleNamespace(paused=False))

    async def order() -> list[int]:
        rows = await rater._find(NOW - timedelta(days=2), 10, important=True)
        return [r["id"] for r in rows]

    assert await order() == [newest, chosen]
    rater.first = "GOLD"
    assert await order() == [chosen, newest]


def test_an_instrument_goes_first_until_it_is_removed():
    service = a_service()
    assert not service.load_first("GOLD")
    service._order.append("GOLD")
    assert service.load_first("GOLD")
    assert service.first == "GOLD"


def test_older_candles_wait_when_the_disk_is_nearly_full():
    service = a_service()
    assert not service._only_newest
    service.low_space = True
    assert service._only_newest


async def test_a_quote_says_why_its_market_is_closed(monkeypatch):
    service = a_service()
    old = datetime.now(UTC) - timedelta(hours=3)
    service._order.append("GOLD")
    service._classes["GOLD"] = "metal"
    service._quotes["GOLD"] = prices.Quote(
        symbol="GOLD", source="yahoo", bid=1.0, ask=None, change_pct=None, time=old
    )
    service._hours = {"GOLD": frozenset()}
    service._hours_at = float("inf")
    opens = datetime(2026, 12, 27, 23, tzinfo=UTC)
    monkeypatch.setattr(
        prices.hours, "why_closed", lambda *_: Closure("Closed for Christmas", opens)
    )
    await service._look_at_hours()
    [quote] = service.snapshot().quotes
    assert (quote.state, quote.closed, quote.opens_at) == ("idle", "Closed for Christmas", opens)
