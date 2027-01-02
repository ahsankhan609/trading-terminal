"""The facts of gold, silver, oil and gas, with invented prices."""

from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta

import numpy as np
import pytest

from macro_terminal import study_goods as goods
from macro_terminal.study_facts import HORIZONS, Series
from macro_terminal.study_goods import FACTS, GOODS, Release, World

DAYS = np.arange("2012-01-02", "2021-01-01", dtype="datetime64[D]")
DAYS = DAYS[np.is_busday(DAYS)]


def series(symbol, kind, seed):
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(rng.normal(0.0002, 0.01, len(DAYS))))
    start = close * np.exp(rng.normal(0, 0.004, len(DAYS)))
    high = np.maximum(start, close) * np.exp(np.abs(rng.normal(0, 0.003, len(DAYS))))
    low = np.minimum(start, close) * np.exp(-np.abs(rng.normal(0, 0.003, len(DAYS))))
    return Series(symbol, kind, DAYS, start, high, low, close, np.ones(len(DAYS)), 0 * close)


def release(seed, every=1):
    known = DAYS[::every]
    return Release(known, np.random.default_rng(seed).normal(10, 1, len(known)))


@pytest.fixture(scope="module")
def world():
    prices = {
        symbol: series(symbol, "futures" if g.group == "energy" else "spot", i)
        for i, (symbol, g) in enumerate(GOODS.items())
    }
    places = [("factor", s) for s in ("VIX", "CREDIT", "DXY", "US10Y", "US3M")]
    places += [("index", "US500"), ("home", "HG=F")]
    factors = {place: series(place[1], place[0], 20 + i) for i, place in enumerate(places)}
    fred = {c: release(40 + i) for i, c in enumerate(("DFII10", "T10YIE", "GVZCLS", "OVXCLS"))}
    reports = {g.stocks for g in GOODS.values() if g.stocks}
    events = {name: DAYS[5::21] for name in ("fed", "jobs", "inflation")}
    return World(
        prices,
        {s: Release(DAYS, prices[s].close * 1.001) for s in ("GOLD", "SILVER")},
        factors,
        fred,
        {g.futures: release(50 + i, 5) for i, g in enumerate(GOODS.values())},
        {name: release(60 + i, 5) for i, name in enumerate(sorted(reports))},
        events | {name: DAYS[::5] for name in reports},
    )


def until(world, day):
    """The world at the end of a day. Only the dates of coming events are known ahead."""

    def cut(r):
        return Release(r.known[r.known <= day], r.value[r.known <= day])

    return World(
        {k: s.until(day) for k, s in world.goods.items()},
        {k: cut(r) for k, r in world.vwap.items()},
        {k: s.until(day) for k, s in world.factors.items()},
        {k: cut(r) for k, r in world.fred.items()},
        {k: cut(r) for k, r in world.funds.items()},
        {k: cut(r) for k, r in world.stocks.items()},
        world.events,
    )


def changed(s, day, *, close):
    values = np.where(s.day == day, close, s.close)
    low = np.minimum(s.low, values)
    return Series(s.symbol, s.kind, s.day, s.open, s.high, low, values, s.volume, s.dividend)


@pytest.mark.parametrize("group", ["metals", "energy"])
@pytest.mark.parametrize("day", [DAYS[400], DAYS[1234], np.datetime64("2020-04-22")])
def test_a_past_day_looks_the_same_then_and_now(world, group, day):
    everything = goods.table(world, group)
    then = goods.table(until(world, day), group)
    now, last = everything.day == day, then.day == day
    assert now.sum() == last.sum() == sum(g.group == group for g in GOODS.values())
    np.testing.assert_array_equal(everything.facts[now], then.facts[last])
    assert np.isnan(then.moves[last]).all(), "what comes next is not known yet"


@pytest.mark.parametrize("group", ["metals", "energy"])
def test_every_fact_has_a_value(world, group):
    table = goods.table(world, group)
    late = table.day > DAYS[1500]
    for symbol in table.symbols:
        rows = late & (table.symbol == table.symbols.index(symbol))
        empty = {n for n, c in zip(table.seen.names, table.facts[rows].T, strict=True)
                 if np.isnan(c).any()}  # fmt: skip
        assert empty == ({"spread", "spread_5"} if symbol == "XNGUSD" else set())


@pytest.mark.parametrize(
    ("place", "group", "fact", "same_day"),
    [
        (("factor", "VIX"), "metals", "fear", True),  # over at 16:15, before gold at 17:00
        (("factor", "VIX"), "energy", "fear", False),  # but not when oil is settled at 14:30
        (("factor", "DXY"), "metals", "dollar_1", False),
    ],
)
def test_a_market_counts_only_when_its_day_is_over(world, place, group, fact, same_day):
    day = DAYS[1000]
    s = world.factors[place]
    jump = changed(s, day, close=s.close[s.day == day].item() * 1.2)
    other = World(**(vars(world) | {"factors": world.factors | {place: jump}}))
    seen = FACTS[group]
    column = seen.names.index(fact)
    symbol = "GOLD" if group == "metals" else "WTI"
    a, b = (goods.facts_of(symbol, w, seen)[:, column] for w in (world, other))
    differs = world.goods[symbol].day[~np.isclose(a, b, equal_nan=True)]
    assert differs[0] == (day if same_day else DAYS[1001])


@pytest.mark.parametrize(
    ("symbol", "year", "month", "day"),
    [
        ("WTI", 2020, 4, "2020-04-21"),  # the day after the price below zero
        ("WTI", 2024, 5, "2024-05-21"),  # the 25th was a Saturday
        ("WTI", 2024, 11, "2024-11-20"),
        ("XNGUSD", 2026, 2, "2026-01-28"),
        ("XNGUSD", 2024, 4, "2024-03-26"),  # Good Friday was the 29th
        ("BRENT", 2024, 6, "2024-05-31"),
    ],
)
def test_the_last_day_of_a_contract(symbol, year, month, day):
    assert goods.last_day(symbol, year, month) == np.datetime64(day)


def test_a_new_contract_is_no_jump():
    s = series("XNGUSD", "futures", 1)
    first = np.flatnonzero(s.day > goods.last_day("XNGUSD", 2016, 2))[0]
    dearer = np.where(np.arange(len(s.day)) >= first, 1.5, 1.0)
    prices = [p * dearer for p in (s.open, s.high, s.low, s.close)]
    path, broken = goods.one_path(Series(s.symbol, s.kind, s.day, *prices, s.volume, s.dividend))
    moves = np.diff(np.log(path.close))
    assert not broken.any()
    assert moves[first - 1] == pytest.approx(np.log(s.close[first] / s.open[first]))
    assert np.abs(moves).max() < 0.06


def test_a_price_below_zero_is_left_out_with_the_rest_of_its_contract(world):
    day = np.datetime64("2020-04-20")
    oil = changed(world.goods["WTI"], day, close=-37.63)
    path, broken = goods.one_path(oil)
    assert not np.isin(path.day, [day, np.datetime64("2020-04-21")]).any()
    assert path.day[broken] == [np.datetime64("2020-04-22")]
    other = World(**(vars(world) | {"goods": world.goods | {"WTI": oil}}))
    table = goods.table(other, "energy")
    mine = table.symbol == table.symbols.index("WTI")
    for column, ahead in enumerate(HORIZONS):
        lost = table.day[mine & np.isnan(table.moves[:, column]) & (table.day < DAYS[-10])]
        assert len(lost) == ahead and lost[-1] == np.datetime64("2020-04-17")
    facts = table.facts[mine]
    assert not np.isinf(facts).any()


def test_a_report_counts_from_the_close_after_it():
    afternoon = datetime(2024, 7, 3, 14, 30, tzinfo=UTC)  # 10:30 in New York
    evening = datetime(2024, 7, 3, 18, 30, tzinfo=UTC)  # 14:30, the moment of the settlement
    assert goods._first_close(afternoon, time(14, 30)) == date(2024, 7, 3)
    assert goods._first_close(evening, time(14, 30)) == date(2024, 7, 4)


def test_stocks_are_compared_with_the_same_week_of_earlier_years():
    weeks = np.arange("2015-01-07", "2020-01-01", 7, dtype="datetime64[D]")
    season = np.sin(2 * np.pi * (weeks - weeks[0]).astype(int) / 364)
    season[-1] += 3
    found = goods.against_season(Release(weeks, season))
    assert np.isnan(found[:50]).all(), "there is no earlier year"
    assert np.abs(found[60:-1]).max() < 0.1
    assert found[-1] == pytest.approx(3, abs=0.1)


def test_the_indicators_of_known_prices():
    up = np.arange(100.0, 400.0)
    n = len(up)
    s = Series("GOLD", "spot", DAYS[:n], up - 0.5, up + 0.5, up - 1, up, np.ones(n), np.zeros(n))
    facts = goods.technical_facts(s)
    assert facts["rsi"][-1] == pytest.approx(100)
    assert facts["adx"][-1] == pytest.approx(100, abs=0.1), "it goes one way only"
    assert facts["above_100"][-1] > 0 and facts["averages"][-1] > 0
    assert np.isnan(facts["rsi"][:14]).all() and np.isnan(facts["averages"][:200]).all()


async def test_prices_and_reports_from_the_database(database):
    db = database.pool
    gold = await db.fetchval("SELECT id FROM instruments WHERE symbol = 'GOLD.MQ'")
    oil = await db.fetchval("SELECT id FROM instruments WHERE symbol = 'WTI.YAHOO'")
    candle = (
        "INSERT INTO candles (instrument_id, timeframe, ts, bid_open, bid_high, bid_low,"
        " bid_close, volume) VALUES ($1, $2, $3, 10, 12, 9, 11, 5)"
    )
    # Wednesday 3 July 2024: at MetaQuotes from 17:00 of Tuesday in New York.
    await db.execute(candle, gold, "1d", datetime(2024, 7, 2, 21, tzinfo=UTC))
    await db.execute(candle, oil, "1d", datetime(2024, 7, 3, 4, tzinfo=UTC))
    for hour in range(12):
        await db.execute(candle, gold, "1h", datetime(2024, 7, 3, hour, tzinfo=UTC))
    await db.execute(
        "INSERT INTO cot_reports (code, report_date, open_interest) VALUES ('088691', $1, 200)",
        date(2024, 7, 2),
    )
    await db.execute(
        "INSERT INTO cot_positions (code, report_date, who, long, short)"
        " VALUES ('088691', $1, 'managed', 70, 20)",
        date(2024, 7, 2),
    )
    world = await goods.load(db, {}, {})
    wednesday = np.datetime64("2024-07-03")
    assert world.goods["GOLD"].day == [wednesday]
    assert world.goods["WTI"].day == [wednesday]
    assert set(world.goods) == {"GOLD", "WTI"}
    assert world.vwap["GOLD"].value == pytest.approx([32 / 3])
    funds = world.funds["088691"]
    assert funds.known == [np.datetime64("2024-07-08")], "it is released on Friday"
    assert funds.value == pytest.approx([0.25])


async def broker_day(db, symbol, day, *, quarters=("20:45",), price=11.0, quarter=11.0):
    """A summer day of IC Markets, with its quarters of an hour (UTC) and the price they end at."""
    id = await db.fetchval("SELECT id FROM instruments WHERE symbol = $1", symbol)
    candle = (
        "INSERT INTO candles (instrument_id, timeframe, ts, bid_open, bid_high, bid_low,"
        " bid_close, volume) VALUES ($1, $2, $3, 10, 12, 9, $4, 5)"
    )
    before = datetime(day.year, day.month, day.day, 21, tzinfo=UTC) - timedelta(days=1)
    await db.execute(candle, id, "1d", before, price)
    for at in quarters:
        moment = datetime.combine(day, time.fromisoformat(at), UTC)
        await db.execute(candle, id, "15m", moment, quarter)


@pytest.mark.parametrize(
    ("quarters", "quarter", "finished"),
    [
        (("20:30", "20:45"), 11.0, True),
        (("20:30",), 11.0, False),  # the last quarter of an hour is missing
        (("20:45",), 11.01, False),  # the daily candle was read before the end
        ((), 11.0, False),
    ],
)
async def test_only_finished_days_of_the_broker_count(database, quarters, quarter, finished):
    db = database.pool
    await broker_day(db, "GOLD", date(2024, 7, 2))
    await broker_day(db, "GOLD", date(2024, 7, 3), quarters=quarters, quarter=quarter)
    world = await goods.load(db, {}, {}, broker=True)
    days = [date(2024, 7, 2), date(2024, 7, 3)]
    assert world.goods["GOLD"].day.tolist() == (days if finished else days[:1])
    assert world.goods["GOLD"].kind == goods.SPOT
    assert set(world.goods) == {"GOLD"}, "the older history is another series"
    assert not await goods.there(db, "metals"), "two days are not enough"


@pytest.mark.parametrize(
    ("asked", "finished"),
    [
        ({"15m": "23:00", "1d": "23:00"}, True),
        ({"15m": "23:00", "1d": "20:00"}, False),  # the daily candle was read before the end
        ({"15m": "23:00", "1d": None}, False),
        ({}, False),
    ],
)
async def test_a_day_that_closes_early_counts_when_it_was_asked_for_later(
    database, asked, finished
):
    """As Brent on 31 December 2026, and all of them on the day before Christmas."""
    db = database.pool
    await broker_day(db, "BRENT", date(2024, 7, 3), quarters=("17:45",))
    for timeframe, at in asked.items():
        moment = at and datetime.combine(date(2024, 7, 3), time.fromisoformat(at), UTC)
        await db.execute(
            "INSERT INTO history (instrument_id, timeframe, asked_at)"
            " SELECT id, $1, $2 FROM instruments WHERE symbol = 'BRENT'",
            *(timeframe, moment),
        )
    world = await goods.load(db, {}, {}, broker=True)
    assert ("BRENT" in world.goods) == finished


def test_the_past_learns_from_one_source_and_is_asked_about_the_other(world):
    older = goods.table(world, "metals")
    other = replace(world, goods={s: x.until(DAYS[-3]) for s, x in world.goods.items()})
    broker = goods.table(other, "metals")
    broker.moves[:] = 0.5
    since = np.datetime64("2019-01-01")
    found = goods.both(older, broker, since)
    whole, counts = found.table, found.counts
    assert (np.diff(whole.day).astype(int) >= 0).all()
    assert (found.older[counts] == (whole.day[counts] < since)).all()
    asked = list(zip(whole.symbol[counts], whole.day[counts], strict=True))
    assert len(set(asked)) == len(asked), "each day once"
    assert np.isnan(found.school.moves[~found.older]).all(), "nothing is learned from the broker"
    ours = counts & ~found.older
    assert (whole.moves[ours] == 0.5).all()
    assert np.array_equal(found.school.moves[found.older], older.moves, equal_nan=True)
