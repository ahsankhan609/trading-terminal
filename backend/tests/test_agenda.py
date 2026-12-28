import asyncio
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest
from conftest import TOKEN
from test_events import add

from macro_terminal import agenda, events, study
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


GBPUSD = Instrument(symbol="GBPUSD", asset_class="fx")
DE40 = Instrument(symbol="DE40", asset_class="index")
UK100 = Instrument(symbol="UK100", asset_class="index")
FER = Instrument(symbol="FER.MAD", asset_class="stock")


def chosen(instrument, events, now=NOON, zone="UTC"):
    return agenda.choose(instrument, events, now, ZoneInfo(zone))


def titles(events):
    return [e.title for e in events]


def test_today_has_all_of_it_and_next_only_what_follows():
    found = chosen(
        GOLD,
        [
            event("GDP q/q", hours=-30, actual="4.3%"),
            event("CPI m/m", hours=-2, actual="0.1%"),
            event("CPI y/y", hours=-2, actual="3.4%"),
            event("Fed Chair Speech", hours=-1, kind="event"),
            event("Retail Sales m/m", hours=5, importance="medium"),
            event("Mortgage Applications", hours=5, importance="low"),
            event("PPI m/m", hours=30),
            event("New Year", hours=100, kind="holiday", whole_day=True),
            event("Christmas", hours=-12, kind="holiday", whole_day=True),
        ],
    )
    assert titles(found.today) == ["CPI y/y", "CPI m/m", "Fed Chair Speech", "Retail Sales m/m"]
    assert found.today[0].actual == "3.4%"
    assert found.next == []  # something is still to come today
    assert titles(found.closed) == ["Christmas"]


def test_a_currency_that_is_done_for_today_shows_what_comes_next():
    events_ = [
        event("Unemployment Claims", hours=-2, actual="181 K"),
        event("Old Speech", hours=-1, kind="event", currency="EUR"),
        event("Chicago PMI", hours=50, importance="medium"),
        event("CPI Flash", hours=30, currency="EUR", importance="medium"),
        event("Core CPI Flash", hours=30, currency="EUR", importance="medium"),
        event("Later", hours=60, currency="EUR"),
    ]
    found = chosen(EURUSD, events_)
    assert titles(found.today) == ["Unemployment Claims", "Old Speech"]
    assert [titles(m) for m in found.next] == [["CPI Flash", "Core CPI Flash"], ["Chicago PMI"]]
    found = chosen(EURUSD, [*events_, event("Sentiment", hours=3, currency="EUR")])
    assert [titles(m) for m in found.next] == [["Chicago PMI"]]
    # What is over and without a result stays in today and never comes again.
    found = chosen(EURUSD, [event("Speech", hours=-1, kind="event", currency="EUR")])
    assert (titles(found.today), found.next) == (["Speech"], [])
    assert chosen(EURUSD, [event("Far", hours=30)]).next[0][0].title == "Far"


def test_both_currencies_of_a_pair_are_listed():
    both = [event("GDP", currency="GBP", importance="medium"), event("CPI")]
    both += [event("ZEW", currency="EUR", countries=["DE"])]
    assert titles(chosen(EURUSD, both).today) == ["ZEW", "CPI"]
    assert titles(chosen(GBPUSD, both).today) == ["GDP", "CPI"]


def test_an_index_abroad_lists_its_own_and_only_the_big_american_figures():
    events_ = [
        event("Housing", currency="GBP", importance="medium", countries=["GB"]),
        event("Claims", importance="medium"),
        event("CPI y/y"),
        event("Low", currency="GBP", importance="low"),
    ]
    assert titles(chosen(UK100, events_).today) == ["Housing", "CPI y/y"]


def test_a_german_index_lists_germany_and_the_euro_area():
    def euro(title, country=None, **more):
        return event(title, currency="EUR", countries=[country] if country else [], **more)

    events_ = [
        event("CPI y/y"),
        euro("ECB Interest Rate Decision", "EU"),
        euro("German Sales", "DE", importance="medium"),
        euro("French CPI", "FR"),
        euro("Italian PMI"),  # from Forex Factory, which names no country
        euro("German PMI"),
    ]
    assert titles(chosen(DE40, events_).today) == [
        "German Sales",
        "ECB Interest Rate Decision",
        "German PMI",
        "CPI y/y",
    ]
    for wide in (EURUSD, Instrument(symbol="STOXX50", asset_class="index")):
        assert len(chosen(wide, events_).today) == 6


def test_a_share_of_madrid_is_at_home_in_spain():
    assert FER.currencies == {"USD", "EUR"}
    assert NVDA.currencies == {"USD"}
    assert Instrument(symbol="META.NAS-24", asset_class="stock").currencies == {"USD"}
    assert Instrument(symbol="BP.LSE", asset_class="stock").currencies == {"USD", "GBP"}
    events_ = [
        event("Spanish CPI", currency="EUR", countries=["ES"], importance="medium"),
        event("ECB Speech", currency="EUR", countries=["EU"]),
        event("German CPI", currency="EUR", countries=["DE"]),
        event("Claims", importance="medium"),
        event("CPI y/y"),
        event("Ferrovial earnings", kind="earnings", symbols=["FER.MAD"], whole_day=True),
    ]
    assert set(titles(chosen(FER, events_).today)) == {
        "Spanish CPI",
        "ECB Speech",
        "CPI y/y",
        "Ferrovial earnings",
    }
    spain = event("Spain", kind="holiday", currency="EUR", countries=["ES"])
    germany = event("Germany", kind="holiday", currency="EUR", countries=["DE", "FR"])
    america = event("America", kind="holiday", countries=["US"])
    market = event("Closed", kind="market", countries=["US"])
    assert [agenda.closes(FER, e) for e in (spain, germany, america, market)] == [
        True,
        False,
        False,
        False,
    ]
    assert [agenda.closes(DE40, e) for e in (spain, germany, america)] == [False, True, False]
    britain = event("Britain", kind="holiday", currency="GBP", countries=["GB"])
    assert [agenda.closes(UK100, e) for e in (britain, america)] == [True, False]
    assert agenda.closes(EURUSD, spain) and agenda.closes(EURUSD, america)


@pytest.mark.parametrize(
    ("market", "currency", "about"),
    [
        ("EUR", "EUR", ["EURUSD"]),
        ("GBP", "GBP", ["GBPUSD"]),
        ("Gold", "USD", ["GOLD"]),
        ("Silver", "USD", ["SILVER"]),
        ("Crude Oil", "USD", ["WTI"]),
        ("Natural Gas", "USD", ["XNGUSD"]),
        ("S&P 500", "USD", ["US500"]),
        ("Nasdaq 100", "USD", ["US100"]),
        ("Copper", "USD", []),
    ],
)
def test_positions_of_traders_count_only_for_their_market(market, currency, about):
    others = [
        Instrument(symbol="SILVER", asset_class="metal"),
        Instrument(symbol="XNGUSD", asset_class="energy"),
        Instrument(symbol="US500", asset_class="index"),
    ]
    title = f"CFTC {market} Non-Commercial Net Positions"
    bets = event(title, currency=currency, importance="medium")
    instruments = [GOLD, OIL, EURUSD, GBPUSD, US100, DE40, UK100, FER, NVDA, *others]
    assert [i.symbol for i in instruments if agenda.lists(i, bets)] == about


def test_the_day_is_that_of_the_reader():
    late = event("Late", hours=8.5)  # 20:30 UTC on 23 December is the 24th in Karachi
    night = NOON.replace(hour=20)  # 01:00 on the 24th there
    assert titles(chosen(GOLD, [late], zone="Asia/Karachi").today) == []
    assert titles(chosen(GOLD, [late], zone="Asia/Karachi").next[0]) == ["Late"]
    assert titles(chosen(GOLD, [late], night, "Asia/Karachi").today) == ["Late"]
    assert titles(chosen(GOLD, [late]).today) == ["Late"]


def test_a_whole_day_is_the_same_date_everywhere():
    def whole(title, hours):
        return event(title, hours=hours, whole_day=True)

    events_ = [whole("Yesterday", -36), whole("Today", -12), whole("Tomorrow", 12)]
    for zone in ("UTC", "Asia/Karachi", "America/New_York"):
        assert titles(chosen(GOLD, events_, zone=zone).today) == ["Today"]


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


def test_a_neighbour_without_a_country_is_known_by_its_title():
    dax = Instrument(symbol="DE40", asset_class="index")
    found = [agenda.lists(dax, event(f"{who} CPI m/m", currency="EUR")) for who in
        ("German", "Belgian", "Dutch", "French")]  # fmt: skip
    assert found == [True, False, False, False]
    assert agenda.lists(dax, event("Main Refinancing Rate", currency="EUR"))


def test_only_american_indices_are_taken_for_american():
    home = {s: Instrument(symbol=s, asset_class="index").country for s, _, _ in study.INDICES}
    assert {s for s, country in home.items() if country is None} == {
        "USTEC", "US500", "US30", "US2000"}  # fmt: skip
    assert (home["MidDE50"], home["TecDE30"]) == ("DE", "DE")
    assert (home["SE30"], home["NOR25"], home["SA40"]) == ("SE", "NO", "ZA")


def test_a_share_without_an_exchange_in_its_name_is_american():
    visa = Instrument(symbol="V", asset_class="stock")
    assert (visa.country, visa.currencies) == (None, {"USD"})
    assert Instrument(symbol="SHOP.TO", asset_class="stock").currencies == {"USD", "CAD"}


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
        assert "v2" in [e["id"] for m in found["next"] for e in m]
        unknown = {"symbol": "GOLD", "timezone": "Mars/Olympus"}
        assert (await client.get("/calendar/agenda", params=unknown)).status_code == 422
        start = (now - timedelta(days=9)).isoformat()
        marks = await client.get("/calendar/marks", params={"symbol": "GOLD", "start": start})
        assert [e["id"] for e in marks.json()] == ["v1", "v2"]
        assert (await client.get("/calendar/agenda", params={"symbol": "NOPE"})).status_code == 404
        assert (await client.get("/bell")).status_code == 200
        assert (await client.post("/bell/seen", json={"last": 0})).status_code == 200
