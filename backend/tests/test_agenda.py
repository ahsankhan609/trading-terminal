import asyncio
from datetime import UTC, datetime, time, timedelta

import httpx
import pytest
from conftest import TOKEN
from test_events import add

from macro_terminal import agenda, events
from macro_terminal.agenda import Instrument
from macro_terminal.api import create_app
from macro_terminal.calendar_alerts import CalendarAlerts, by_luck
from macro_terminal.calendar_sources import CalendarSources, to_figure
from macro_terminal.events import Event

NOON = datetime(2026, 12, 23, 12, tzinfo=UTC)  # a Wednesday
GOLD = Instrument(symbol="GOLD", asset_class="metal")
OIL = Instrument(symbol="WTI", asset_class="energy")
EURUSD = Instrument(symbol="EURUSD", asset_class="fx")
US100 = Instrument(symbol="US100", asset_class="index")
DXY = Instrument(symbol="DXY", asset_class="index", is_reference=True)
NVDA = Instrument(symbol="NVDA.NAS", asset_class="stock")
ETHUSD = Instrument(symbol="ETHUSD", asset_class="crypto")


def event(title="CPI y/y", *, hours=1.0, kind="release", currency="USD", **more):
    more = {"importance": "high" if kind in ("release", "event") else "none"} | more
    at = NOON + timedelta(hours=hours)
    return Event(id=title, at=at, kind=kind, currency=currency, title=title, source="x", **more)


def test_an_instrument_has_its_own_events():
    assert Instrument(symbol="DE40", asset_class="index").currencies == {"USD", "EUR"}
    assert agenda.moves(GOLD, event())
    assert not agenda.moves(GOLD, event(importance="medium"))
    assert not agenda.moves(GOLD, event(currency="EUR"))
    assert agenda.moves(EURUSD, event(currency="EUR"))
    stocks = event("EIA Crude Oil Stocks Change")
    assert agenda.moves(OIL, stocks)
    assert not agenda.moves(GOLD, stocks)
    earnings = event("NVIDIA earnings", kind="earnings", symbols=["NVDA.NAS"], importance="high")
    assert agenda.moves(NVDA, earnings)
    assert not agenda.moves(US100, earnings)


def test_a_closed_market_is_explained():
    market, holiday = event("Closed", kind="market"), event("Christmas", kind="holiday")
    assert [agenda.closes(i, market) for i in (US100, NVDA, DXY, GOLD)] == [
        True,
        True,
        False,
        False,
    ]
    assert [agenda.closes(i, holiday) for i in (US100, DXY, GOLD, EURUSD)] == [
        False,
        True,
        True,
        True,
    ]
    assert not agenda.closes(ETHUSD, holiday)


def test_the_header_has_the_last_and_the_next_moment():
    found = agenda.choose(
        GOLD,
        [
            event("GDP q/q", hours=-30, actual="4.3%"),
            event("CPI m/m", hours=-2, actual="0.1%"),
            event("CPI y/y", hours=-2, actual="3.4%"),
            event("Fed Chair Speech", hours=-1, kind="event"),
            event("Retail Sales m/m", hours=5),
            event("New Year", hours=100, kind="holiday", whole_day=True),
            event("Christmas", hours=-12, kind="holiday", whole_day=True),
        ],
        NOON,
    )
    assert [e.title for e in found.last] == ["CPI y/y", "CPI m/m"]  # the main one is first
    assert [e.title for e in found.next] == ["Retail Sales m/m"]
    assert [e.title for e in found.closed] == ["Christmas"]


@pytest.mark.parametrize(
    ("text", "multiplier", "value"),
    [
        ("190K", "thousands", 190),
        ("-0.9M", "millions", -0.9),
        ("655K", "millions", 0.655),
        ("-100B", "billions", -100),
        ("3.2%", "none", 3.2),
        ("101.6", "none", 101.6),
        ("5-4-0", "none", None),
        ("<0.10%", "none", None),
    ],
)
def test_forecasts_of_forex_factory_are_read(text, multiplier, value):
    assert to_figure(text, multiplier) == value


def test_only_what_is_rarely_luck_is_told():
    assert by_luck(5, 5) == pytest.approx(0.0625)
    assert by_luck(9, 10) < 0.03
    assert by_luck(10, 14) > 0.1


async def test_a_missing_forecast_and_a_double_entry(database):
    await add(database, 1, NOON, name="GDP q/q", actual=4.3)
    await add(database, 2, NOON, name="SNB Interest Rate Decision", currency="CHF", actual=0)
    await add(
        database, 3, NOON + timedelta(minutes=30), name="SNB Interest Rate Decision", currency="CHF"
    )
    job = CalendarSources(database)
    await job._forecasts({("USD", "Final GDP q/q", NOON): {"forecast": "4.1%"}}, NOON)
    found = await events.between(database.pool, NOON, NOON + timedelta(hours=1))
    assert [e.id for e in found] == ["v2", "v1"]
    assert (found[1].forecast, found[1].surprise) == ("4.1%", "+0.2%")
    assert "forecast from Forex Factory" in found[1].source


async def test_windows_tells_what_comes_and_what_came_out(database):
    now = NOON
    alerts = CalendarAlerts(database, lambda: now)
    alerts.morning = False
    gold = await database.pool.fetchval("SELECT id FROM instruments WHERE symbol = 'GOLD'")
    for n in range(1, 8):  # gold fell each time that the figure was above the forecast
        at = NOON - timedelta(weeks=4 * n)
        await add(database, n, at, actual=3.4, forecast=3.1)
        for minutes, start, end in ((0, 2000, 2004), (45, 2010, 1980)):
            await database.pool.execute(
                "INSERT INTO candles (instrument_id, timeframe, ts, bid_open, bid_high, bid_low,"
                " bid_close) VALUES ($1, '15m', $2, $3, 2020, 1970, $4)",
                gold,
                at + timedelta(minutes=minutes),
                start,
                end,
            )
    await add(database, 20, NOON + timedelta(minutes=20), forecast=3.2, previous=3.3)
    await add(database, 21, NOON + timedelta(minutes=20), name="GDP q/q", forecast=4.3)
    await add(database, 22, NOON + timedelta(minutes=20), name="CPI y/y", currency="CNY")
    assert await alerts.take() == []

    now = NOON + timedelta(minutes=6)
    (soon,) = await alerts.take()
    assert soon.title == "In 14 min: USD CPI y/y"
    assert soon.lines == ["Forecast 3.2% · Previous 3.3%", "Also: GDP q/q"]
    assert await alerts.take() == []

    now = NOON + timedelta(minutes=21)
    await database.pool.execute("UPDATE calendar_values SET actual = 3.4 WHERE id = 20")
    assert await alerts.take() == []  # the other result may come any moment
    now += timedelta(seconds=11)
    (result,) = await alerts.take()
    assert (result.title, result.event_id) == ("USD CPI y/y: 3.4%", "v20")
    assert result.lines[1] == "After results above the forecast: GOLD fell 7 of 7 times"
    await database.pool.execute("UPDATE calendar_values SET actual = 4.3 WHERE id = 21")
    (late,) = await alerts.take()
    assert late.lines[1] == "Exactly as forecast"

    again = CalendarAlerts(database, lambda: now)  # after a restart
    again.morning = False
    assert await again.take() == []


async def test_the_morning_summary(database):
    now = NOON.replace(hour=2, minute=59)  # 7:59 in Karachi
    alerts = CalendarAlerts(database, lambda: now)
    alerts.timezone = "Asia/Karachi"
    await add(database, 1, NOON.replace(hour=13, minute=30))
    await add(database, 2, NOON.replace(hour=19), name="Fed Interest Rate Decision")
    await add(database, 3, NOON + timedelta(hours=18), name="Next day")
    day = datetime.combine(NOON.date(), time(), UTC)
    await add(database, 4, day, name="Holiday", kind="holiday")
    assert await alerts.take() == []
    now += timedelta(minutes=2)
    (morning,) = await alerts.take()
    assert morning.title == "2 important events until tomorrow morning"
    assert morning.lines == [
        "18:30 USD CPI y/y · 00:00 USD Fed Interest Rate Decision",
        "Bank holiday: USD",
    ]
    assert await alerts.take() == []
    now = datetime(2026, 12, 26, 4, tzinfo=UTC)  # a Saturday without events
    assert await alerts.take() == []


async def test_the_windows_can_ask(database, db_config):
    now = datetime.now(UTC).replace(microsecond=0)
    await add(database, 1, now - timedelta(days=1), actual=3.4)
    await add(database, 2, now + timedelta(days=1))
    app = create_app(db_config)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app),
            base_url="http://test",
            headers={"X-MT-Token": TOKEN},
        ) as client,
    ):
        for _ in range(100):
            if (await client.get("/health")).json()["state"] == "connected":
                break
            await asyncio.sleep(0.05)
        found = (await client.get("/calendar/agenda", params={"symbol": "GOLD"})).json()
        assert [found["last"][0]["id"], found["next"][0]["id"]] == ["v1", "v2"]
        start = (now - timedelta(days=9)).isoformat()
        marks = await client.get("/calendar/marks", params={"symbol": "GOLD", "start": start})
        assert [e["id"] for e in marks.json()] == ["v1", "v2"]
        assert (await client.get("/calendar/agenda", params={"symbol": "NOPE"})).status_code == 404
        assert (await client.get("/bell")).status_code == 200
        assert (await client.post("/bell/seen", json={"last": 0})).status_code == 200
