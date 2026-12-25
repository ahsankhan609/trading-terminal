"""How much the AI models are used, and whether their ratings of the news were right."""

import asyncio
from datetime import UTC, date, datetime, timedelta

import httpx

from macro_terminal import ai, ai_models, ai_use, ratings
from macro_terminal.ai_use import Busy, Rank, Refused
from macro_terminal.ratings import RatingCheck, price_at
from macro_terminal.settings import AppSettings

NOW = datetime.now(UTC).replace(second=0, microsecond=0)


def test_the_day_of_the_limits_is_that_of_california():
    night = datetime(2026, 12, 26, 7, 30, tzinfo=UTC)
    assert ai_use.day_of(night) == date(2026, 12, 25)
    assert ai_use.next_day(night) == datetime(2026, 12, 26, 8, tzinfo=UTC)


STRONG, LIGHT = ai_models.MODELS["gemini-3.8-flash"], ai_models.MODELS["gemini-3.5-flash-lite"]


async def asked(answer, model=STRONG, rank=Rank.CLICK, times=1):
    """How many requests were sent, and what came of the last one."""
    sent = []

    def google(request):
        sent.append(request)
        if isinstance(answer, Exception):
            raise answer
        return answer

    result = None
    async with httpx.AsyncClient(transport=httpx.MockTransport(google)) as client:
        for _ in range(times):
            try:
                result = await ai.ask_google(client, "secret-key", model, "Macro reports", rank, {})
            except (Refused, httpx.HTTPError) as exc:
                result = exc
                assert "secret-key" not in str(exc)
    return len(sent), result


OK = httpx.Response(200, json={"usage": {"total_input_tokens": 7000}})


async def test_requests_are_counted_by_model(database):
    await asked(OK)
    await asked(httpx.Response(503))
    full = httpx.Response(429, text="Quota exceeded: requests per day, limit: 25, secret-key")
    ai_use.USE._rests.clear()
    sent, stopped = await asked(full, times=3)
    assert (sent, stopped.day) == (1, True)  # and it is not asked again on this day
    sent, short = await asked(httpx.Response(429, text="limit: 15 per minute"), LIGHT, times=3)
    assert (sent, type(short)) == (1, Busy)
    await asked(httpx.ConnectError("no internet"), ai_models.MODELS["gemini-helium"])
    page = {m.model: m for m in await ai_use.today(database.pool)}
    strong, light, unused = page[STRONG.id], page[LIGHT.id], page["gemini-helium"]
    assert (strong.answered, strong.refused, strong.used, strong.a_day) == (1, 2, 3, 25)
    assert (strong.limit_reached, strong.last) == (True, "limit")
    assert (light.refused, light.a_day, light.limit_reached, light.last) == (1, 500, False, "busy")
    assert light.rests_until > datetime.now(UTC)
    assert (unused.used, unused.last) == (0, None)
    ai_use.USE.__init__()  # after a restart
    await ai_use.USE.load(database.pool)
    assert ai_use.USE.used(STRONG) == 3
    assert ai_use.USE.closed(STRONG, Rank.CLICK).day
    assert ai_use.USE.closed(LIGHT, Rank.CLICK) is None


async def test_no_more_than_the_limit_of_a_minute_is_sent(monkeypatch):
    """The sixth request of a minute waits, and what was clicked goes before everything else."""
    monkeypatch.setattr(ai_use, "MINUTE", 0.6)
    use, order, start = ai_use.USE, [], asyncio.get_running_loop().time()

    async def one(name, rank):
        await use.turn(STRONG, rank, 10)
        order.append((name, asyncio.get_running_loop().time() - start))

    async with asyncio.TaskGroup() as group:
        for n in range(5):
            group.create_task(one(n, Rank.NEW))
        await asyncio.sleep(0.05)
        for name, rank in (("old", Rank.OLD), ("new", Rank.NEW), ("click", Rank.CLICK)):
            group.create_task(one(name, rank))
    assert [name for name, _ in order[5:]] == ["click", "new", "old"]
    assert order[4][1] < 0.3
    assert all(at >= 0.6 for _, at in order[5:])


async def test_the_words_of_a_minute_are_limited_too(monkeypatch):
    monkeypatch.setattr(ai_use, "MINUTE", 0.4)
    gemma, clock = ai_models.MODELS[ai_models.GEMMA], asyncio.get_running_loop().time
    start = clock()
    await ai_use.USE.turn(gemma, Rank.NEW, 9_000)
    await ai_use.USE.turn(gemma, Rank.NEW, 6_000)
    assert clock() - start < 0.2
    await ai_use.USE.turn(gemma, Rank.NEW, 9_000)
    assert clock() - start >= 0.4
    await ai_use.USE.turn(gemma, Rank.NEW, 99_000)  # too large for any minute, so it goes alone


async def test_a_busy_model_is_left_alone_for_longer_each_time():
    use = ai_use.USE
    waits = []
    for _ in range(5):
        use.answer(STRONG, "Macro reports", "busy")
        use.answer(STRONG, "Macro reports", "busy")  # sent together with the first one
        rest = use._rests[STRONG.id]
        waits.append(round((rest.until - rest.since).total_seconds()))
        assert (use.closed(STRONG, Rank.CLICK).until - rest.since).total_seconds() <= 120
        use._rests[STRONG.id] = rest._replace(until=datetime.now(UTC))
    assert waits == [120, 600, 1800, 3600, 3600]
    use.answer(STRONG, "Macro reports", "ok")
    assert use.closed(STRONG, Rank.WAITING) is None


def test_only_models_that_fit_can_be_chosen():
    chosen = {
        "report": ["gemini-3.8-flash", "gone", "gemini-decision-2", "gemini-3.8-flash"],
        "sentiment": ["gemini-decision-2", "jev-1.13-free"],  # as we have it
        "unknown": ["gemini-helium"],
        "small": [],
    }
    assert AppSettings(ai_models=chosen).ai_models == {"report": ["gemini-3.8-flash"]}
    for job in ai_models.JOBS.values():
        assert all(ai_models.MODELS[m].kind == job.kind for m in job.models)


def test_no_price_while_the_market_is_closed():
    ends = [NOW, NOW + timedelta(minutes=1)]
    assert price_at((ends, [1.0, 2.0]), NOW + timedelta(minutes=5)) == 2.0
    assert price_at((ends, [1.0, 2.0]), NOW + timedelta(minutes=30)) is None
    assert price_at((ends, [1.0, 2.0]), NOW - timedelta(minutes=1)) is None


async def test_ratings_are_compared_with_prices(database):
    """Gold rises for a day after the news. Three items of one hour are one call."""
    db, at = database.pool, NOW.replace(minute=0) - timedelta(hours=30)
    gold = await db.fetchval("SELECT id FROM instruments WHERE symbol = 'GOLD'")
    await db.execute("UPDATE instruments SET in_watchlist = true WHERE id = $1", gold)
    await db.executemany(
        "INSERT INTO candles (instrument_id, timeframe, ts, bid_open, bid_high, bid_low, bid_close)"
        " VALUES ($1, '1m', $2, $3, $3, $3, $3)",
        [
            (gold, at + timedelta(minutes=after), price)
            for after, price in (
                (-1, 100.0),
                (8, 100.0),
                (59, 101.0),
                (68, 101.0),
                (24 * 60, 103.0),
            )
        ],
    )
    items = ((0, 0.5, "right"), (5, 0.7, "right"), (9, -0.5, "wrong"), (9, 0.1, "right"))
    for n, (minutes, rating, model) in enumerate(items):
        news_id = await db.fetchval(
            "INSERT INTO news (published_at, title, source_api, content_hash, rating_model,"
            " rated_at) VALUES ($1, $2, 'test', $2, $3, now()) RETURNING id",
            at + timedelta(minutes=minutes),
            f"News {n}",
            model,
        )
        await db.execute(
            "INSERT INTO news_instruments (news_id, instrument_id, sentiment) VALUES ($1, $2, $3)",
            news_id,
            gold,
            rating,
        )
    job = RatingCheck(database)
    assert (await job.work())["message"] == "4 ratings compared with prices"
    await db.execute("UPDATE news_instruments SET sentiment = -1")
    await job.work()  # what was said at first counts, also when it is rated again
    found = {(r.model, r.after): r for r in await ratings.records(db)}
    assert set(found) == {(m, a) for m in ("right", "wrong") for a in ("hour", "day")}
    hour = found["right", "hour"]
    assert (hour.calls, hour.right, round(hour.average, 6), hour.few) == (1, 1, 1.0, True)
    assert found["wrong", "day"].right == 0
    assert round(found["wrong", "day"].average, 6) == -3.0
