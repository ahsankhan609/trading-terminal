import asyncio
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest

from macro_terminal import ai_use, macro, macro_report, rates, relations, unfinished
from macro_terminal.credentials import PROVIDERS, write
from macro_terminal.figures_list import BY_ID, FIGURES, MARKETS
from macro_terminal.macro_alerts import MacroAlerts, fed_jump, unusual
from macro_terminal.macro_sources import MacroSources, coming_months, contract, meetings
from macro_terminal.yahoo import Yahoo


def test_meetings_of_the_fed_page():
    page = """
    <h4><a id="1">2027 FOMC Meetings</a></h4>
    <div class="fomc-meeting__month col"><strong>January</strong></div>
    <div class="fomc-meeting__date col">26-27</div>
    <div class="fomc-meeting__month col"><strong>March</strong></div>
    <div class="fomc-meeting__date col">16-17*</div>
    <div class="fomc-meeting__month col"><strong>Apr/May</strong></div>
    <div class="fomc-meeting__date col">30-1</div>
    <div class="fomc-meeting__month col"><strong>August</strong></div>
    <div class="fomc-meeting__date col">22 (notation vote)</div>
    <h4><a id="2">2026 FOMC Meetings</a></h4>
    <div class="fomc-meeting__month col"><strong>December</strong></div>
    <div class="fomc-meeting__date col">8-9*</div>
    """
    assert meetings(page) == [
        date(2026, 12, 9),
        date(2027, 1, 27),
        date(2027, 3, 17),
        date(2027, 5, 1),
    ]


def test_names_of_the_futures():
    months = coming_months(date(2026, 12, 25))
    assert months[:2] == [date(2026, 12, 1), date(2027, 1, 1)]
    assert [contract(m) for m in months[:2]] == ["ZQZ26.CBT", "ZQF27.CBT"]


def test_chances_from_futures():
    """The month after the meeting has none, so its average is the rate after it."""
    days = [date(2027, 1, 27), date(2027, 3, 17), date(2027, 4, 28)]
    averages = {date(2027, 2, 1): 4.34, date(2027, 4, 1): 4.4, date(2027, 5, 1): 4.59}
    first, second, third = rates.expect(days, averages, effective=4.14, low=4.0)
    assert first.change == pytest.approx(0.20)
    assert (first.lower, first.same, first.higher) == pytest.approx((0, 0.2, 0.8))
    # April has a meeting on the 28th, so its average is still 28 of 30 days of the rate before.
    assert third.rate == pytest.approx(4.59)
    assert second.rate == pytest.approx((4.4 * 30 - 4.59 * 2) / 28)
    for meeting in (first, second, third):
        assert sum(c.chance for c in meeting.chances) == pytest.approx(1)
    assert [c.low for c in first.chances] == pytest.approx([4.0, 4.25])


def test_a_cut_counts_as_lower():
    (meeting,) = rates.expect([date(2027, 1, 27)], {date(2027, 2, 1): 3.99}, 4.14, 4.0)
    assert (meeting.lower, meeting.same) == pytest.approx((0.6, 0.4))


def test_chances_end_where_the_prices_end():
    days = [date(2027, 1, 27), date(2027, 3, 17)]
    assert len(rates.rates_after(days, {date(2027, 2, 1): 4.3})) == 1
    assert rates.rates_after(days, {date(2027, 4, 1): 4.3}) == []


def _fed(*higher: float) -> rates.Fed:
    past = [
        rates.Moment(day=date(2026, 12, 1 + n), lower=0, same=1 - h, higher=h, rate=4)
        for n, h in enumerate(higher)
    ]
    meeting = rates.expect([date(2027, 1, 27)], {date(2027, 2, 1): 4.3}, 4.14, 4.0)[0]
    return rates.Fed(
        low=4, high=4.25, effective=4.14, day=past[-1].day, meetings=[meeting], past=past
    )


def test_only_a_large_change_of_the_chances_is_an_alert():
    assert fed_jump(_fed(0.5, 0.58)) is None
    key, alert = fed_jump(_fed(0.5, 0.64))
    assert (key, alert.macro) == ("fed:2026-12-02", "fed")
    assert "50% → 64%" in alert.title


def test_unusual_moves():
    days = [date(2025, 1, 1) + timedelta(days=n) for n in range(300)]
    calm = [(d, 15 + (n % 2) * 0.5) for n, d in enumerate(days)]
    assert unusual(calm, only_up=True) is None
    assert unusual([*calm[:-1], (days[-1], 22.0)], only_up=True) == pytest.approx(7)
    assert unusual([*calm[:-1], (days[-1], 9.0)], only_up=True) is None
    assert unusual([*calm[:-1], (days[-1], 9.0)], only_up=False) == pytest.approx(-6)


def test_changes_to_a_year_before():
    points = [(date(2025, 1, 1), 100.0), (date(2025, 2, 1), 101.0), (date(2026, 1, 1), 103.0)]
    ((day, value),) = macro.changed(points, "year")
    assert (day, value) == (date(2026, 1, 1), pytest.approx(3))
    assert [round(v, 1) for _, v in macro.changed(points, "change")] == [1, 2]


def test_rank():
    assert macro.rank_of([1, 2, 3, 4, 5], 5) == 1
    assert macro.rank_of([1, 2, 3, 4, 5], 1) == 0
    assert macro.rank_of([2, 2, 2], 2) == 0.5


def test_correlation():
    assert relations.correlation([(1, 2), (2, 4), (3, 6)]) == pytest.approx(1)
    assert relations.correlation([(1, 3), (2, 2), (3, 1)]) == pytest.approx(-1)
    assert relations.correlation([(1, 3), (1, 2)]) is None


def test_changes_leave_out_gaps():
    points = [(date(2026, 1, 1), 100.0), (date(2026, 1, 2), 110.0), (date(2026, 2, 2), 220.0)]
    assert relations.changes(points, in_percent=True) == {date(2026, 1, 2): pytest.approx(10)}


def test_numbers_that_are_not_in_the_facts():
    def check(text, facts):
        both = macro_report.Text(urdu="", english=text)
        return macro_report.unknown_numbers([both], facts)

    facts = {"rate": 4.25, "net": -105651, "chance": 86, "price": 3637.02}
    assert (
        check("The rate is 4.25%, with 86% and 105,651 contracts, or 105.7 thousand.", facts) == []
    )
    assert check("Gold costs 3,637 and has 3 reasons.", facts) == []
    assert check("The rate is 4.75% and gold 3700.", facts) == ["4.75", "3700"]
    assert check("6,000 jobs were lost, not 7,000.", {"result": "-6 K"}) == ["7,000"]


def test_levels():
    bars = [(date(2026, 1, 1) + timedelta(days=n), 100 + n, 90 + n, 95 + n) for n in range(60)]
    found = macro_report.levels_of(bars, 154, 1)
    assert found["high_20"] == {
        "name": "20-day high",
        "price": 159,
        "the_price_is": "3.1 percent below it",
    }
    assert found["average_20"]["price"] == 144.5
    assert "average_200" not in found


def test_every_figure_is_explained_and_has_a_name_of_its_own():
    assert len({f.id for f in FIGURES}) == len(FIGURES)
    assert all(f.english and "\u0600" <= max(f.urdu) for f in FIGURES)
    assert len({m.code for m in MARKETS}) == len(MARKETS)


async def _series(db, code: str, values: dict[date, float], provider="fred", released=None):
    id = await db.fetchval(
        "INSERT INTO macro_series (provider, code, title) VALUES ($1, $2, $2)"
        " ON CONFLICT (provider, code) DO UPDATE SET title = $2 RETURNING id",
        provider,
        code,
    )
    await db.executemany(
        "INSERT INTO macro_observations VALUES ($1, $2, $3, $4)",
        [(id, d, released or d, v) for d, v in values.items()],
    )


async def test_a_corrected_figure_counts_with_its_newest_version(database):
    day = date(2026, 11, 1)
    await _series(database.pool, "UNRATE", {day: 4.2}, released=date(2026, 12, 4))
    await _series(database.pool, "UNRATE", {day: 4.1}, released=date(2027, 1, 8))
    found = await macro.figure(database.pool, "UNRATE")
    assert found.points == [(day, 4.1)]
    assert found.figure.released == date(2027, 1, 8)


async def test_dollars_in_the_system(database):
    day = date(2026, 12, 16)
    await _series(database.pool, "WALCL", {day: 6_750_000})
    await _series(database.pool, "WTREGEN", {day: 850_000})
    await _series(database.pool, "RRPONTSYD", {day: 10})
    points, _ = await macro.points_of(database.pool, BY_ID["LIQUIDITY"])
    assert points == [(day, pytest.approx(5.89))]


async def _report(db, code: str, day: date, long: float, short: float):
    await db.execute("INSERT INTO cot_reports VALUES ($1, $2, 1000)", code, day)
    await db.execute("INSERT INTO cot_positions VALUES ($1, $2, 'managed', $3, $4)",
                     code, day, long, short)  # fmt: skip


async def test_positions_with_two_reports_in_a_week(database):
    db, last = database.pool, date.today() - timedelta(days=4)
    for n in range(120):
        await _report(db, "088691", last - timedelta(days=7 * n), 200 - n, 50)
    await _report(db, "088691", last - timedelta(days=5), 500, 50)
    (gold,) = await macro.positions(db)
    assert (gold.net, gold.share, gold.day) == (150, 0.15, last)
    assert gold.week == 1  # against the report of seven days before, not the one of five
    assert gold.rank == pytest.approx(119 / 120)
    (before,) = await macro.positions(db, before=last)
    assert before.day == last - timedelta(days=5)


async def test_traders_at_an_extreme_are_told_once(database):
    db, last = database.pool, date.today() - timedelta(days=4)
    for n in range(1, 121):
        await _report(db, "088691", last - timedelta(days=7 * n), 100 + n % 9, 50)
    alerts = MacroAlerts(database, MacroSources(database, Yahoo()))
    assert await alerts.look() == []
    await _report(db, "088691", last, 300, 50)
    alerts._due = await alerts.look()
    (alert,) = await alerts.take()
    assert "Gold bullish" in alert.title
    assert alert.macro == "positions"
    assert await alerts.look() == []


class Answers:
    """FRED with one figure that is corrected later."""

    def __init__(self):
        self.updated, self.asked = "2026-12-04", []
        self.values = [("2026-10-01", "2026-11-06", "10"), ("2026-11-01", "2026-12-04", "20")]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request.url)
        if request.url.path.endswith("/observations"):
            since = request.url.params["realtime_start"]
            rows = [
                {"date": d, "realtime_start": max(r, since), "value": v} for d, r, v in self.values
            ]
            return httpx.Response(200, json={"count": len(rows), "observations": rows})
        about = {"title": "t", "units_short": "u", "frequency_short": "M"}
        return httpx.Response(200, json={"seriess": [{**about, "last_updated": self.updated}]})


async def test_fred_keeps_each_version(database, monkeypatch):
    monkeypatch.setattr("macro_terminal.macro_sources.PAUSE", 0)
    monkeypatch.setattr("macro_terminal.macro_sources.FIGURES", [BY_ID["PAYEMS"]])
    monkeypatch.setattr("macro_terminal.macro_sources.HELPERS", [])
    write(PROVIDERS["fred"], {"api_key": "k" * 32})
    source, fred = MacroSources(database, Yahoo()), Answers()
    async with httpx.AsyncClient(transport=httpx.MockTransport(fred)) as client:
        await source._fred(client)
        await source._fred(client)
        assert len(fred.asked) == 3  # nothing new, so the values are not asked for again
        fred.updated = "2027-01-08"
        fred.values += [("2026-11-01", "2027-01-08", "25"), ("2026-12-01", "2027-01-08", "30")]
        await source._fred(client)
    rows = await database.pool.fetch(
        "SELECT obs_date, released_on, value FROM macro_observations ORDER BY 1, 2"
    )
    assert [(str(d), str(r), v) for d, r, v in rows] == [
        ("2026-10-01", "2026-11-06", 10),
        ("2026-11-01", "2026-12-04", 20),
        ("2026-11-01", "2027-01-08", 25),
        ("2026-12-01", "2027-01-08", 30),
    ]


async def test_months_come_from_the_longest_source(database):
    db = database.pool
    own, old = [
        await db.fetchval(
            "INSERT INTO instruments (symbol, name, asset_class, price_decimals, broker_symbol,"
            " feed, sort_order, in_watchlist) VALUES ($1, $1, 'metal', 2, $1, $2, 900, $3)"
            " RETURNING id",
            symbol,
            feed,
            watched,
        )
        for symbol, feed, watched in (("TST", "icmarkets", True), ("TST.MQ", "mt5", False))
    ]
    rows = [(own, datetime(2026, m, 27, 22, tzinfo=UTC), 100 + m) for m in range(1, 7)]
    price = 100.0
    for year in range(2010, 2026):
        for month in range(1, 13):
            price *= 1.02 if month == 1 else 0.999
            rows.append((old, datetime(year, month, 27, 12, tzinfo=UTC), price))
    rows = [r for r in rows if r[1].weekday() < 4 or r[0] == old]
    await db.executemany(
        "INSERT INTO candles (instrument_id, timeframe, ts, bid_open, bid_high, bid_low, bid_close)"
        " VALUES ($1, '1d', $2, $3, $3, $3, $3)",
        rows,
    )
    season = await relations.season(db, "TST")
    assert (season.source, season.first) == ("MetaQuotes", 2010)
    parts = await relations.price(db, "TST", None)
    assert [p.source for p in parts] == ["IC Markets", "MetaQuotes"]
    assert parts[1].points[-1][0] < parts[0].points[0][0]


def _written(kind: str) -> dict:
    text = {"urdu": "شرح سود 4.25 ہے۔", "english": "The rate is 4.25."}
    if kind == "overview":
        return dict.fromkeys(macro_report.Overview.model_fields, text)
    return {
        "direction": "down",
        "sure": "low",
        **dict.fromkeys(("summary", "economy", "positions", "news", "patterns", "missed"), text),
        **dict.fromkeys(("speaks_for_rise", "speaks_for_fall", "would_change"), [text]),
        "levels": [],
    }


async def test_a_report_is_written_and_kept(database, monkeypatch):
    db = database.pool
    await _series(db, "DFEDTARU", {date(2026, 12, 9): 4.25, date(2026, 12, 10): 4.25})
    await _report(db, "088691", date(2026, 12, 21), 300, 100)
    asked = []

    def google(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        kind = "overview" if b"general part of a long" in request.content else "instrument"
        answer = macro_report.json.dumps(_written(kind), ensure_ascii=False)
        content = [{"type": "text", "text": answer}]
        return httpx.Response(200, json={"steps": [{"type": "model_output", "content": content}]})

    real = httpx.AsyncClient
    monkeypatch.setattr(
        macro_report.httpx,
        "AsyncClient",
        lambda **_: real(transport=httpx.MockTransport(google)),
    )
    reporter = macro_report.Reporter()
    reporter.start(db, "secret-key", ["GOLD"])
    while reporter.progress.running:
        await asyncio.sleep(0.05)
    assert reporter.progress.error == ""
    assert len(asked) == 2
    report = await macro_report.read(db, reporter.progress.last)
    assert report.content.instruments[0].symbol == "GOLD"
    assert report.content.unknown == []
    assert [r.id for r in await macro_report.listed(db)] == [report.id]
    assert "secret-key" not in await db.fetchval("SELECT facts::text FROM macro_reports")


async def test_a_report_goes_on_after_a_restart(database, monkeypatch):
    db, real, status = database.pool, httpx.AsyncClient, [503]
    await _series(db, "DFEDTARU", {date(2026, 12, 9): 4.25, date(2026, 12, 10): 4.25})
    await _report(db, "088691", date(2026, 12, 21), 300, 100)
    transport = httpx.MockTransport(lambda _: httpx.Response(status[0], text="secret-key"))
    monkeypatch.setattr(macro_report.httpx, "AsyncClient", lambda **_: real(transport=transport))
    reporter = macro_report.Reporter()
    reporter.start(db, "secret-key", ["GOLD"])
    while not reporter.progress.waiting:
        await asyncio.sleep(0.05)
    assert reporter.progress.again_at > datetime.now(UTC)
    reporter._task.cancel()  # the app closes
    assert await unfinished.wanted(db) == [(unfinished.MACRO, "", ["GOLD"])]
    status[0] = 401
    reporter, ai_use.USE._rests = macro_report.Reporter(), {}
    reporter.start(db, "secret-key", ["GOLD"], after_restart=True)
    while reporter.progress.running:
        await asyncio.sleep(0.05)
    assert reporter.progress.error == "Google refused the API key."
    assert await macro_report.listed(db) == []
    assert await unfinished.wanted(db) == []


async def test_no_report_before_the_figures_are_loaded(database):
    reporter = macro_report.Reporter()
    reporter.start(database.pool, "secret-key", ["GOLD"])
    while reporter.progress.running:
        await asyncio.sleep(0.05)
    assert reporter.progress.error == macro_report.LOADING
