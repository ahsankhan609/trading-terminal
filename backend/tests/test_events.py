from datetime import UTC, date, datetime, time, timedelta

import httpx
import pytest
from conftest import TOKEN

from macro_terminal import calendar_sources, credentials, events
from macro_terminal.api import create_app
from macro_terminal.calendar_sources import CalendarSources, auction_result, first_value
from macro_terminal.credentials import PROVIDERS

NOW = datetime.now(UTC).replace(microsecond=0, second=0, minute=0)
AUCTION = {
    "security_type": "Note",
    "security_term": "9-Year 10-Month",
    "original_security_term": "10-Year",
    "high_yield": "5.3000",
    "high_discnt_rate": "null",
    "inflation_index_security": "No",
}


async def add(database, number, at, *, name="CPI y/y", kind="indicator", currency="USD", **figures):
    """One value, and its kind of event when it is new."""
    event_id = await database.pool.fetchval(
        "SELECT id FROM calendar_events WHERE name = $1 AND currency = $2", name, currency
    )
    if event_id is None:
        event_id = number
        await database.pool.execute(
            "INSERT INTO calendar_events VALUES ($1, $2, $3, $4, 'x', $5, 'prices', 'month', $6,"
            " 'percent', 'none', 1, $7, 'https://www.bls.gov')",
            number,
            figures.pop("country", "US"),
            currency,
            name,
            kind,
            "date" if kind == "holiday" else "datetime",
            "none" if kind == "holiday" else "high",
        )
    await database.pool.execute(
        "INSERT INTO calendar_values (id, event_id, event_time, period, revision, actual, forecast,"
        " previous, impact, first_seen_at, updated_at)"
        " VALUES ($1, $2, $3, $4, 0, $5, $6, $7, $8, now(), now())",
        number,
        event_id,
        at,
        figures.get("period"),
        figures.get("actual"),
        figures.get("forecast"),
        figures.get("previous"),
        figures.get("impact", "na"),
    )


@pytest.mark.parametrize(
    ("value", "shape", "text"),
    [
        (3.4, ("percent", "none", 1), "3.4%"),
        (5.42, ("percent", "none", 3), "5.420%"),
        (-0.04, ("percent", "none", 1), "0.0%"),
        (184.0, ("none", "thousands", 3), "184 K"),
        (-50.25, ("usd", "billions", 2), "-$50.25 B"),
        (0, ("none", "none", 0), "0"),
        (200, ("none", "none", 0), "200"),
        (None, ("percent", "none", 1), None),
    ],
)
def test_figures_are_easy_to_read(value, shape, text):
    assert events.show(value, *shape) == text


def test_official_figures_are_found():
    assert auction_result([AUCTION], "10-Year Note Auction") == 5.3
    assert auction_result([AUCTION], "10-Year TIPS Auction") is None
    bill = AUCTION | {"security_type": "Bill", "security_term": "13-Week", "high_yield": "null"}
    assert auction_result([bill | {"high_discnt_rate": "3.8"}], "3-Month Bill Auction") == 3.8
    rows = [
        {"date": "2025-11-01", "value": "324.122"},
        {"date": "2026-11-01", "value": "336.04"},
        {"date": "2025-10-01", "value": "."},
        {"date": "2026-10-01", "value": "337.511"},
    ]
    assert first_value(rows, date(2026, 11, 1), 1, True) == 3.7
    assert first_value(rows, date(2026, 10, 1), 1, True) is None  # nothing to compare it with
    claims = [{"date": "2026-10-24", "value": "194000"}]
    assert first_value(claims, date(2026, 10, 24), 1e-3, False) == 194
    assert first_value(claims, date(2026, 10, 31), 1e-3, False) is None


@pytest.fixture
def web(monkeypatch):
    """Answers for all sources, by the start of their address."""
    answers: dict[str, httpx.Response] = {}
    real = httpx.AsyncClient

    def answer(request: httpx.Request) -> httpx.Response:
        for address, response in answers.items():
            if str(request.url).startswith(address):
                return response
        return httpx.Response(500)

    monkeypatch.setattr(
        calendar_sources.httpx,
        "AsyncClient",
        lambda **kw: real(transport=httpx.MockTransport(answer), **kw),
    )
    return answers


async def test_sources_add_what_is_missing(database, web):
    credentials.write(PROVIDERS["finnhub"], {"api_key": "secret"})
    soon = NOW + timedelta(days=1)
    await add(database, 1, NOW - timedelta(days=2), name="10-Year Note Auction")
    await add(database, 2, soon, name="GDP q/q")

    def factory(*titles):
        rows = [
            {"title": t, "country": "USD", "date": at.isoformat(), "impact": "High"}
            for t, at in titles
        ]
        return httpx.Response(200, json=rows)

    speech, late = ("Speech", soon + timedelta(hours=1)), ("Late", soon + timedelta(hours=9))
    web[calendar_sources.FOREX_FACTORY] = factory(("Advance GDP", soon), speech, late)
    web[calendar_sources.AUCTIONS] = httpx.Response(200, json={"data": [AUCTION]})
    web[calendar_sources.HOLIDAYS] = httpx.Response(
        200,
        json={
            "data": [
                {"eventName": "Christmas", "atDate": str(soon.date()), "tradingHour": "09:30-13:00"}
            ]
        },
    )
    job = CalendarSources(database)
    await job.once()
    assert job.error == ""
    assert "1 empty results filled" in job.result["message"]

    found = await events.between(database.pool, NOW - timedelta(days=5), NOW + timedelta(days=5))
    by_title = {e.title: e for e in found}
    assert by_title["10-Year Note Auction"].actual == "5.3%"
    assert "US Treasury" in by_title["10-Year Note Auction"].source
    assert "Advance GDP" not in by_title  # MetaTrader has it, by another name
    assert by_title["Speech"].importance == "high"
    early = by_title["US stock market closes early, at 13:00 in New York (Christmas)"]
    assert early.at.astimezone(calendar_sources.NEW_YORK).time() == time(13)

    web[calendar_sources.FOREX_FACTORY] = factory(("Advance GDP", soon), late)
    await job.once()
    found = await events.between(database.pool, NOW, NOW + timedelta(days=5))
    assert "Speech" not in {e.title for e in found}  # it was called off

    web.clear()
    await job.once()
    assert job.error == "No answer about Forex Factory and early closes."


async def test_results_from_elsewhere_are_judged_too(database):
    """Fewer claims are good for the dollar, and MetaTrader said so in the weeks before."""

    async def last(number, name, filled, **figures):
        await add(database, number, NOW - timedelta(hours=1), name=name, **figures)
        if filled is not None:
            await database.pool.execute(
                "INSERT INTO calendar_fills (value_id, actual, source, taken_at)"
                " VALUES ($1, $2, 'FRED', now())",
                number,
                filled,
            )
        return (await events.details(database.pool, f"v{number}")).event.effect

    for week in range(1, 7):
        at, actual = NOW - timedelta(weeks=week), 190 if week % 2 else 170
        judged = {"actual": actual, "forecast": 180}
        good = "negative" if week % 2 else "positive"
        await add(database, week, at, name="Claims", impact=good, **judged)
        await add(database, 10 + week, at, name="Unclear", impact="positive", **judged)
    assert await last(20, "Claims", 181, forecast=184) == "positive"
    assert await last(21, "Claims", 187, forecast=184) == "negative"
    assert await last(22, "Claims", 184, forecast=184) is None
    assert await last(23, "Claims", None, actual=181, forecast=184) is None  # its own judgement
    assert await last(24, "Unclear", 181, forecast=184) is None
    assert await last(25, "New", 181, forecast=184) is None


async def test_a_fresh_result_is_looked_for_each_hour(database, web):
    """The Treasury has nothing yet. What is old is asked for only once a day."""
    await add(database, 1, NOW - timedelta(hours=3), name="10-Year Note Auction")
    await add(database, 2, NOW - timedelta(days=9), name="10-Year Note Auction")
    web[calendar_sources.AUCTIONS] = httpx.Response(200, json={"data": []})
    job = CalendarSources(database)
    asked = []

    async def auctions(client, day):
        asked.append(day)
        return []

    job._auctions = auctions
    await job._fill(None)
    assert len(asked) == 2
    job._asked = {id: at - timedelta(hours=1) for id, at in job._asked.items()}
    await job._fill(None)
    assert asked[2:] == [asked[0]]


async def test_details_show_the_past_and_how_prices_moved(database):
    gold = await database.pool.fetchval("SELECT id FROM instruments WHERE symbol = 'GOLD'")
    first = NOW - timedelta(days=150)
    while first.weekday() != 2:
        first += timedelta(days=1)
    for n in range(5):
        at = first + timedelta(weeks=4 * n)
        await add(database, 10 + n, at, actual=3.4, forecast=3.1, previous=3.0)
        for minutes, start, end in ((0, 2000, 2004), (45, 2010, 1980)):  # it falls by 1%
            await database.pool.execute(
                "INSERT INTO candles (instrument_id, timeframe, ts, bid_open, bid_high, bid_low,"
                " bid_close) VALUES ($1, '15m', $2, $3, 2020, 1970, $4)",
                gold,
                at + timedelta(minutes=minutes),
                start,
                end,
            )
    found = await events.details(database.pool, "v14")
    assert found.event.surprise == "+0.3%"
    assert [p.text for p in found.past] == ["3.4%"] * 5
    (reaction,) = found.reactions
    assert (reaction.symbol, round(reaction.typical, 2)) == ("GOLD", 1.0)
    assert (reaction.higher.count, reaction.higher.up) == (5, 0)
    assert reaction.lower is None
    assert await events.details(database.pool, "v99") is None
    assert await events.details(database.pool, "x") is None


async def test_medium_events_only_when_they_are_asked_for(database):
    for number, level in enumerate(("high", "moderate", "low"), 1):
        await add(database, number, NOW, name=level)
        await database.pool.execute(
            "UPDATE calendar_events SET importance = $2 WHERE id = $1", number, level
        )
    for number, level in enumerate(("high", "medium", "low"), 1):
        await database.pool.execute(
            "INSERT INTO econ_events (id, source, event_time, currency, title, impact)"
            " OVERRIDING SYSTEM VALUE VALUES ($1, 'forexfactory', $2, 'GBP', $3, $3)",
            number,
            NOW,
            level,
        )
    span = database.pool, NOW, NOW + timedelta(hours=1)

    async def found(*currencies, **more):
        return sorted(e.id for e in await events.between(*span, *currencies, **more))

    assert await found(["USD", "GBP"]) == ["f1", "v1"]
    assert await found(["USD", "GBP"], medium=True) == ["f1", "f2", "v1", "v2"]
    assert len(await found()) == 6


async def test_the_screen_gets_its_events(database, db_config):
    day = datetime.combine(NOW.date(), time(), UTC)
    for number, country in ((1, "DE"), (2, "FR")):
        await database.pool.execute(
            "INSERT INTO calendar_events VALUES ($1, $2, 'EUR', 'Christmas Day', 'x', 'holiday',"
            " 'holidays', 'none', 'date', 'none', 'none', 0, 'none', '')",
            number,
            country,
        )
        await database.pool.execute(
            "INSERT INTO calendar_values (id, event_id, event_time, revision, impact,"
            " first_seen_at, updated_at) VALUES ($1, $1, $2, 0, 'na', now(), now())",
            number,
            day,
        )
    share = await database.pool.fetchval(
        "UPDATE instruments SET name = 'NVIDIA' WHERE symbol = 'US100' RETURNING id"
    )
    coming = {"date": str(NOW.date()), "hour": "amc", "year": 2027, "quarter": 4}
    await database.pool.execute(
        "INSERT INTO company_figures VALUES ($1, $2, now(), 'finnhub', $3)",
        share,
        NOW.date(),
        {"next_earnings": [coming | {"epsEstimate": 1.5, "epsActual": 1.75}]},
    )
    app = create_app(db_config)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app),
            base_url="http://test",
            headers={"X-MT-Token": TOKEN},
        ) as client,
    ):
        while (await client.get("/health")).json()["state"] != "connected":
            pass
        span = {"start": str(day), "end": str(day + timedelta(days=1))}
        page = (await client.get("/calendar", params=span)).json()
        holiday, earnings = sorted(page["events"], key=lambda e: e["kind"], reverse=True)
        assert holiday["countries"] == ["DE", "FR"]
        assert earnings["title"] == "NVIDIA earnings, after the market closes"
        assert (earnings["actual"], earnings["surprise"]) == ("$1.75", "+0.25")
        assert (await client.get("/calendar/v1")).json()["event"]["title"] == "Christmas Day"
        assert (await client.get("/calendar/v5")).status_code == 404
        assert (await client.post("/calendar/v1/note")).status_code == 409  # no key
        far = span | {"end": str(day + timedelta(days=90))}
        assert (await client.get("/calendar", params=far)).status_code == 422


async def test_an_explanation_is_kept(database):
    await add(database, 1, NOW)
    found = await events.details(database.pool, "v1")
    texts = ['{"urdu": "یہ مہنگائی ہے", "english": "This is inflation"}']

    def answer(request: httpx.Request) -> httpx.Response:
        assert "secret" not in str(request.url)
        content = [{"type": "text", "text": texts.pop(0)}]
        return httpx.Response(200, json={"steps": [{"type": "model_output", "content": content}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
        written = await events.write_note(client, "secret", found.event, found.url)
        assert written.model == "gemma-4-31b-it"
        await events.save_note(database.pool, found.event, written)
        assert (await events.details(database.pool, "v1")).note == written
        texts += ['{"urdu": "roman urdu", "english": "x"}', "nothing"]
        with pytest.raises(events.Unreadable):
            await events.write_note(client, "secret", found.event, found.url)
