"""The whole way from prices to the page, with invented prices and small models."""

import asyncio
import json
from datetime import UTC, date, datetime, timedelta

import asyncpg
import httpx
import numpy as np
import pytest
from conftest import TOKEN

from macro_terminal import (
    predictions,
    study_backtest,
    study_goods,
    study_learn,
    study_models,
    study_page,
    study_renewal,
    study_worker,
)
from macro_terminal import study_facts as facts
from macro_terminal.api import create_app
from macro_terminal.jobs import JobFailed
from macro_terminal.predictions import PastTests, Predictions, Workers
from macro_terminal.study_home import FACTS as FACT_SETS
from macro_terminal.study_home import HOMES, INDEX_FACTS, SHARE_FACTS, SOURCES, load, table
from macro_terminal.study_learn import METHODS, columns
from macro_terminal.study_markets import AMERICA, FRANKFURT, AllDay, Market
from macro_terminal.study_markets import GOODS as GOODS_MARKET
from macro_terminal.study_models import Trees
from macro_terminal.study_words import FACTS, Seen

NOW = datetime.now(UTC)
LAST = AMERICA.last_ready(NOW).date()  # the last day that New York has closed
YEAR = (LAST - timedelta(days=3 if LAST.weekday() == 0 else 1)).year  # of the last known result
FACTORS = ("VIX", "DXY", "US10Y", "US3M", "GOLD", "WTI", "SEMIS", "CREDIT", "BONDS")
SHARES = tuple(f"S{i:02}" for i in range(12))
STARTED = NOW - timedelta(minutes=5)


@pytest.fixture(autouse=True)
def small_models(monkeypatch):
    first = YEAR - 3
    monkeypatch.setattr(study_models, "ROUNDS", 8)
    monkeypatch.setattr(study_backtest, "FIRST_LOGISTIC", first)
    monkeypatch.setattr(study_worker, "FIRST_TEST", YEAR - 1)
    monkeypatch.setattr(study_worker, "SHOWN_SINCE", YEAR)


@pytest.fixture(autouse=True)
def before_the_next_session(monkeypatch):
    """While a market is open, no prediction can be made. The tests have to pass at every hour."""

    def patch(of):
        real = of.opening

        def opening(market, day):
            running = real(market, day) <= datetime.now(UTC) < market.ready(day)
            return market.ready(day) if running else real(market, day)

        monkeypatch.setattr(of, "opening", opening)

    patch(AllDay)
    patch(Market)


def weekdays(until, years=5):
    days = np.arange(
        until - timedelta(days=365 * years), until + timedelta(days=1), dtype="datetime64[D]"
    )
    return [d.item() for d in days[np.is_busday(days)]]


PRICED = ("XLF", "^VXN", "HG=F")  # of the sources at home, what the American indices look at


async def add_series(db, symbol, kind, seed, *, days, read_at=NOW):
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(rng.normal(0.0002, 0.01, len(days))))
    id = await db.fetchval(
        "INSERT INTO study_series (symbol, kind, name, yahoo_symbol, broker_symbol, yahoo_at)"
        " VALUES ($1, $2, $1, $1, $1 || '.NAS', $3) RETURNING id",
        *(symbol, kind, read_at),
    )
    rows = [
        (id, "yahoo", d, float(c), float(c) * 1.01, float(c) * 0.99, float(c), 1000)
        for d, c in zip(days, close, strict=True)
    ]
    columns = ["series_id", "source", "day", "open", "high", "low", "close", "volume"]
    await db.copy_records_to_table("study_prices", records=rows, columns=columns)
    if kind == "share":
        await db.execute(
            "INSERT INTO index_members (series_id, joined) VALUES ($1, '2000-1-1')", id
        )
    return id


@pytest.fixture
async def db(database):
    """Twelve shares, two indices and what they are compared with, until the last close."""
    days = weekdays(LAST)
    async with database.pool.acquire() as conn:
        names = [("index", "USTEC"), ("index", "US500"), *(("factor", f) for f in FACTORS)]
        names += [("share", s) for s in SHARES]
        for n, (kind, symbol) in enumerate(names):
            await add_series(conn, symbol, kind, n, days=days)
        await add_series(conn, "US2000", "index", 99, days=[])  # the others look at it
        for n, symbol in enumerate(SOURCES, start=100):
            await add_series(conn, symbol, "home", n, days=days if symbol in PRICED else [])
        yield conn


@pytest.fixture
def said(capsys):
    def read():
        return [json.loads(line) for line in capsys.readouterr().out.splitlines() if line[0] == "{"]

    return read


LEARNED: list[tuple] = []  # by the first test that needs it, for all others


@pytest.fixture
async def learned(db, said):
    """The first models are there."""
    columns = ["kind", "live", "number", "learned_until", "rows", "facts", "usual", "models"]
    columns += ["used_at"]
    if not LEARNED:
        await study_worker.learn(db)
        rows = await db.fetch("SELECT * FROM study_versions")
        LEARNED.extend(tuple(r[c] for c in columns) for r in rows)
    else:
        await db.copy_records_to_table("study_versions", records=LEARNED, columns=columns)
    said()


async def another_day(db, *, without=()):
    """The next weekday has closed, and its prices are read."""
    last = await db.fetchval("SELECT max(day) FROM study_prices")
    day = weekdays(last + timedelta(days=4))
    day = next(d for d in day if d > last)
    await db.execute(
        "INSERT INTO study_prices (series_id, source, day, open, high, low, close, volume)"
        " SELECT p.series_id, 'yahoo', $1, close, close * 1.02, close * 0.99, close * 1.01, 1000"
        " FROM study_prices p JOIN study_series s ON s.id = p.series_id"
        " WHERE p.day = $2 AND s.symbol <> ALL($3::text[])",
        *(day, last, list(without)),
    )
    return day


async def test_it_learns_predicts_and_checks(db, database, learned, said):
    await study_worker.learn(db)
    assert said()[-1]["message"] == "", "only once"

    await study_worker.daily(db, STARTED)
    assert said()[-1]["made"] == len(SHARES) + 2
    assert await db.fetchval("SELECT count(*) FROM study_predictions") == 12 * 6 * 3 + 2 * 3 * 3
    rows = await db.fetch("SELECT DISTINCT day, live, made_at > $1 AS now FROM study_moments", NOW)
    assert [tuple(r) for r in rows] == [(LAST, True, True)]
    assert await db.fetchval("SELECT bool_and(low < high AND chance > 0 AND chance < 1) FROM"
                             " study_predictions")  # fmt: skip

    # A second run on the same evening adds nothing.
    await study_worker.daily(db, STARTED)
    assert said()[-1]["made"] == 0
    assert said() == []

    # The next close decides the first of the three days.
    day = await another_day(db)
    await study_worker.daily(db, STARTED)
    assert said()[-1]["judged"] == len(SHARES) + 2
    results = await db.fetch("SELECT DISTINCT ahead, day, late, round(move::numeric, 4) AS move"
                             " FROM study_results")  # fmt: skip
    assert [tuple(r)[:3] for r in results] == [(1, day, False)]
    assert float(results[0]["move"]) == pytest.approx(np.log(1.01), abs=1e-4)

    page = await study_page.today(database.pool)
    assert len(page.rows) == len(SHARES) + 2
    assert page.versions[0].kind == "share"
    share = next(r for r in page.rows if r.kind == "share")
    assert len(share.said) == 18
    assert share.results[0].other == pytest.approx(np.log(1.01), abs=1e-4)


async def test_nothing_is_ever_changed(db, learned, said):
    await study_worker.daily(db, STARTED)
    await another_day(db)
    await study_worker.daily(db, STARTED)
    for change in (
        "UPDATE study_moments SET close = 1",
        "UPDATE study_predictions SET chance = 0.9",
        "UPDATE study_results SET move = 1",
        "DELETE FROM study_moments WHERE live",
    ):
        with pytest.raises(asyncpg.PostgresError):
            await db.execute(change)
    # Nobody can write one for a time in the past either.
    await db.execute(
        "INSERT INTO study_moments (series_id, version_id, live, day, made_at, close, seen)"
        " SELECT series_id, version_id, true, day - 100, '2020-1-1', 1, seen FROM study_moments"
        " LIMIT 1"
    )
    assert await db.fetchval("SELECT min(made_at) FROM study_moments") > NOW


async def test_a_prediction_after_the_next_opening_is_missed(db, database, learned, said):
    """The computer was off for three days."""
    await db.execute("UPDATE study_versions SET learned_at = now() - interval '20 days'")
    await db.execute("DELETE FROM study_prices WHERE day > $1", LAST - timedelta(days=16))
    old = await db.fetchval("SELECT max(day) FROM study_prices")
    days = [old] + [await another_day(db) for _ in range(3)]
    await db.execute("DELETE FROM study_prices WHERE day = $1 AND series_id ="
                     " (SELECT id FROM study_series WHERE symbol = 'S03')", days[1])  # fmt: skip
    await study_worker.daily(db, NOW)
    assert said()[-1]["made"] == 0, "nothing starts from a close of two weeks ago"
    rows = await db.fetch(
        "SELECT s.symbol, m.day, m.reason FROM study_missed m"
        " JOIN study_series s ON s.id = m.series_id WHERE m.day >= $1",
        old,
    )
    assert {r["day"] for r in rows} == set(days[:-1])
    reasons = {(r["symbol"], r["day"]): r["reason"] for r in rows}
    assert reasons["USTEC", days[1]] == study_worker.CLOSED
    assert reasons["S03", days[1]] == study_worker.NO_PRICE
    before = len(rows)
    await study_worker.daily(db, NOW)
    assert said()[-1]["missed"] == 0
    assert await db.fetchval("SELECT count(*) FROM study_missed WHERE day >= $1", old) == before

    page = await study_page.today(database.pool)
    assert page.rows == [] and {m.day for m in page.missed} <= set(days)
    listed = await study_page.history(database.pool, study_page.Filters())
    assert listed.count == 0
    assert sum(len(m.symbols) for m in listed.missed) >= before


async def test_a_missed_day_is_predicted_later_and_counts(db, database, learned, said):
    """By the models of that day, which had not learned from it."""
    missed = weekdays(LAST)[-6]
    await db.execute(
        "UPDATE study_versions SET learned_at = now() - interval '30 days',"
        " used_at = now() - interval '30 days', learned_until = $1",
        missed - timedelta(days=5),
    )
    await db.execute(  # learned since, also from that day
        "INSERT INTO study_versions (kind, live, number, learned_until, rows, facts, usual, models,"
        " used_at) SELECT kind, true, 2, $1, rows, facts, usual, models, now() FROM study_versions",
        LAST,
    )
    symbols = ("USTEC", "S01", "S02")
    await db.execute(
        "INSERT INTO study_missed (series_id, day, reason) SELECT id, $1,"
        " CASE symbol WHEN 'S02' THEN $3 ELSE $4 END FROM study_series WHERE symbol = ANY($2)",
        *(missed, list(symbols), study_worker.NO_PRICE, study_worker.CLOSED),
    )
    before = await db.fetchval("SELECT count(*) FROM study_missed")
    await study_worker.daily(db, NOW)
    told = said()[-1]
    assert told["later"] == 2 and told["made"] == len(SHARES) + 2 and told["judged"] >= 2 * 3
    assert before == 3
    left = await db.fetchval("SELECT s.symbol FROM study_missed m JOIN study_series s"
                             " ON s.id = m.series_id WHERE m.day = $1", missed)  # fmt: skip
    assert left == "S02", "a day without a price stays missed"
    rows = await db.fetch(
        "SELECT v.number, m.made_at > $1 AS now, m.more, bool_or(r.late) AS late, count(*) AS n"
        " FROM study_moments m JOIN study_versions v ON v.id = m.version_id"
        " JOIN study_results r ON r.moment_id = m.id WHERE m.later GROUP BY m.id, v.id",
        NOW,
    )
    assert [tuple(r) for r in rows] == [(1, True, {}, False, 3)] * 2

    # The same facts as on that evening: what came afterwards is not seen.
    seen = await db.fetchval("SELECT seen FROM study_moments m JOIN study_series s"
                             " ON s.id = m.series_id WHERE m.later AND"
                             " symbol = 'USTEC'")  # fmt: skip
    await db.execute("DELETE FROM study_prices WHERE day > $1", missed)
    then = table(*await load(db), "index")
    row = np.flatnonzero(then.day == then.day.max())[then.symbols.index("USTEC")]
    np.testing.assert_allclose(np.array(seen, float), then.facts[row], rtol=1e-3, atol=1e-4)

    contest = await study_page.contest(database.pool, "index", 1, False)
    assert contest.later == 1 and contest.days == 1
    listed = await study_page.history(database.pool, study_page.Filters(symbol="USTEC"))
    assert [r.later for r in listed.rows] == [False, True]
    await study_worker.daily(db, NOW)
    assert said()[-1]["later"] == 0, "only once"


async def test_a_missed_day_waits_for_models_that_did_not_know_it(db, learned, said):
    missed = weekdays(LAST)[-6]
    await db.execute("UPDATE study_versions SET learned_at = now() - interval '30 days',"
                     " used_at = now() - interval '30 days'")  # fmt: skip
    await db.execute("INSERT INTO study_missed (series_id, day, reason) SELECT id, $1, $2"
                     " FROM study_series WHERE symbol = 'USTEC'",
                     missed, study_worker.CLOSED)  # fmt: skip
    await study_worker.daily(db, NOW)
    assert said()[-1]["later"] == 0, "these models had learned from that day"


async def test_it_waits_until_everything_it_looks_at_is_final(db, learned, said):
    old = AMERICA.ready(LAST) - timedelta(hours=1)
    await db.execute("UPDATE study_series SET yahoo_at = $1 WHERE symbol = 'VIX'", old)
    await study_worker.daily(db, STARTED)
    assert said()[-1]["made"] == 0
    await db.execute("UPDATE study_series SET yahoo_at = now()")
    await study_worker.daily(db, STARTED)
    assert said()[-1]["made"] == len(SHARES) + 2


async def test_the_last_years_give_the_same_facts_as_all_years(db):
    since = LAST - study_worker.ENOUGH
    # One share joined lately. That must not shorten the prices of the others, or its own.
    lately = LAST - timedelta(days=9)
    await db.execute(
        "UPDATE index_members SET joined = $1"
        " WHERE series_id = (SELECT min(id) FROM study_series WHERE kind = 'share')",
        lately,
    )
    (some, events), (every, _) = [await load(db, d) for d in (since, None)]
    first, *_ = weekdays(LAST)
    assert {s.day[0].item() for s in every.values()} == {first}
    assert {s.day[0].item() for s in some.values()} == {
        min(d for d in weekdays(LAST) if d >= since)
    }
    for kind in FACT_SETS:
        short, long = [table(series, events, kind) for series in (some, every)]
        a, b = short.facts[short.day == short.day.max()], long.facts[long.day == long.day.max()]
        np.testing.assert_allclose(a, b, rtol=1e-3, atol=1e-4)


async def test_saved_models_say_the_same(db):
    rows = table(*await load(db), "index")
    trees = Trees()
    learned = study_learn.learn_all(rows, "index", trees, lambda *_: None)
    again = study_learn.unpack(study_learn.pack(learned))
    for one, other in zip(learned, again, strict=True):
        assert one.seen == other.seen == INDEX_FACTS
        first = study_learn.answers(one, rows.facts[-20:], trees)
        second = study_learn.answers(other, rows.facts[-20:], trees)
        for name in METHODS.values():
            for part in ("chance", "low", "high", "why"):
                np.testing.assert_allclose(
                    getattr(first[name], part), getattr(second[name], part), rtol=1e-6, atol=1e-9
                )


async def test_new_models_wait_for_their_proof_and_for_the_user(
    db, database, learned, said, monkeypatch
):
    pool = database.pool
    await study_worker.renew(db)
    assert said()[-1]["learned"] == 0, "these models are of this month"
    await db.execute("UPDATE study_versions SET learned_at = now() - interval '32 days'")
    await study_worker.renew(db)
    assert said()[-1]["learned"] == 2
    await study_worker.daily(db, STARTED)
    used = await db.fetch("SELECT DISTINCT v.number FROM study_moments m JOIN study_versions v"
                          " ON v.id = m.version_id")  # fmt: skip
    assert [r["number"] for r in used] == [1], "the new ones are only on trial"
    page = await study_page.today(pool)
    assert {v.number for v in page.versions} == {1}
    found = await study_page.renewed(pool)
    assert {(r.kind, r.number, r.proof.days) for r in found} == {("share", 2, 0), ("index", 2, 0)}
    assert not await study_page.decide(pool, "index", 2, use=True), "not proved yet"

    monkeypatch.setattr(study_renewal, "ENOUGH_DAYS", 2)
    for _ in range(3):
        await another_day(db)
    said()
    await study_worker.renew(db)
    told = said()[-1]
    # Both learned from the same days here, so they say the same.
    assert sorted(told["ready"]) == ["Nasdaq 100 shares", "stock indices"] and told["learned"] == 0
    proof = next(r for r in await study_page.renewed(pool) if r.kind == "index").proof
    assert proof.days == 3 and proof.passed and proof.error.old == pytest.approx(proof.error.new)
    await study_worker.renew(db)
    assert said()[-1]["ready"] == [], "it is told once"

    assert await study_page.decide(pool, "index", 2, use=True)
    assert not await study_page.decide(pool, "index", 2, use=True), "only once"
    assert await study_page.decide(pool, "share", 2, use=False)
    assert await study_page.renewed(pool) == []
    assert (await study_worker._live_version(db, "index"))["number"] == 2
    assert (await study_worker._live_version(db, "share"))["number"] == 1


async def test_worse_models_are_refused(db, learned, said, monkeypatch):
    monkeypatch.setattr(study_renewal, "ENOUGH_DAYS", 2)
    await db.execute("UPDATE study_versions SET learned_at = now() - interval '32 days'")
    await study_worker.renew(db)
    for _ in range(3):
        await another_day(db)
    real = study_renewal.models.answers
    newest = []

    def worse(learned, facts, trees):
        """The second of each pair is the new one."""
        newest.append(1)
        found = real(learned, facts, trees)
        if len(newest) % 2 == 0:
            for answer in found.values():
                answer.low, answer.high = answer.low * 50, answer.high * 50
        return found

    monkeypatch.setattr(study_renewal.models, "answers", worse)
    await study_worker.renew(db)
    told = said()[-1]
    assert told["ready"] == [] and "were not better" in told["message"]
    rows = await db.fetch("SELECT number, refused_at IS NOT NULL AS refused FROM study_versions"
                          " WHERE kind = 'index' AND live ORDER BY number")  # fmt: skip
    assert [tuple(r) for r in rows] == [(1, False), (2, True)], "the next ones learn next month"


def test_new_models_learn_once_a_month():
    learned = datetime(2026, 12, 30, 13, tzinfo=UTC)
    assert not study_renewal.due(learned, datetime(2026, 12, 31, 23, tzinfo=UTC))
    assert study_renewal.due(learned, datetime(2027, 1, 1, tzinfo=UTC))


async def test_past_years(db, database, learned, said):
    await study_worker.tests(db)
    years = await db.fetch("SELECT kind, number, models FROM study_versions WHERE NOT live")
    assert {(r["kind"], r["number"]) for r in years} == {
        (k, y) for k in ("share", "index") for y in (YEAR - 1, YEAR)
    }
    assert all(r["models"] is None for r in years)
    first = await db.fetchval("SELECT min(day) FROM study_moments WHERE NOT live")
    assert first.year == YEAR, "older years are only added up"
    # The sums of the days are the same as those of the single rows.
    whole = await db.fetchrow(
        "SELECT sum(count) AS rows, sum(hits) AS hits FROM study_test_days WHERE kind = 'share'"
        " AND NOT against AND ahead = 1 AND method = 2 AND day >= $1",
        first,
    )
    single = await db.fetchrow(
        "SELECT count(*) AS rows, count(*) FILTER (WHERE (p.chance > 0.5) = (r.move > 0)) AS hits"
        " FROM study_moments m JOIN study_series s ON s.id = m.series_id AND s.kind = 'share'"
        " JOIN study_predictions p ON p.moment_id = m.id AND NOT against AND p.ahead = 1"
        " AND method = 2 JOIN study_results r ON r.moment_id = m.id AND r.ahead = 1"
    )
    assert tuple(whole) == tuple(single)
    counted = await db.fetchval("SELECT sum(count) FROM study_test_chances WHERE kind = 'share'"
                                " AND NOT against AND ahead = 1 AND method = 2")  # fmt: skip
    assert counted == await db.fetchval("SELECT sum(count) FROM study_test_days WHERE"
                                        " kind = 'share' AND NOT against AND ahead = 1"
                                        " AND method = 2")  # fmt: skip
    said()
    await study_worker.tests(db)
    assert len(said()) == 1, "nothing is tested twice"

    pool = database.pool
    contest = await study_page.contest(pool, "share", 1, True)
    assert contest.scores == [] and contest.winner is None, "tests never count"
    assert {y.year for y in contest.years} == {YEAR - 1, YEAR}
    assert (await study_page.patterns(pool, "share", 1, True, 2, tests=False)).rows == 0
    found = await study_page.patterns(pool, "share", 1, True, 2, tests=True)
    assert {p.id for p in found.patterns} >= {"chance", "agree", "side", "symbol"}
    for pattern in found.patterns:
        if pattern.id != "earnings":
            assert sum(p.rows for p in pattern.parts) == found.rows

    filters = study_page.Filters(tests=True, method=3, against=True, symbol="s01")
    everything = await study_page.history(pool, filters)
    parts = {
        came: (await study_page.history(pool, filters.model_copy(update={"came": came}))).count
        for came in ("right", "wrong", "open")
    }
    assert sum(parts.values()) == everything.count > 0
    assert {r.symbol for r in everything.rows} == {"S01"}
    assert (await study_page.history(pool, study_page.Filters())).count == 0, "live only"

    late = everything.rows[0]
    opened = await study_page.opened(pool, late.id)
    assert opened.row.live is False
    assert len(opened.why) == 18 and all(len(w.reasons) == 5 for w in opened.why)
    assert len(opened.facts) == len(facts.NAMES)
    alike = await study_page.similar(pool, late.id, 1, True, 2)
    assert [s.of for s in alike] == ["instrument", "all"]
    assert alike[0].rows <= alike[1].rows

    # On a chart: the share around the clock has the predictions of the usual one.
    await add_to_watchlist(db, "S01.NAS-24", "S01.NAS-24")
    chart = await study_page.calls(pool, "S01.NAS-24", 1)
    assert chart.kind == "share"
    assert [c.day for c in chart.calls] == sorted(r.day for r in await all_rows(pool, filters))
    last = next(c for c in chart.calls if c.id == late.id)
    said_then = [s.chance for s in late.said if s.ahead == 1 and not s.against]
    assert last.chances == pytest.approx(said_then)
    assert last.at == AMERICA.closing(late.day) and not last.live
    assert [s.method for s in chart.scores] == [1, 2, 3]
    assert (chart.scores[0].since, chart.scores[0].until) == (YEAR - 1, YEAR)
    await study_worker.daily(db, STARTED)
    after = (await study_page.calls(pool, "S01.NAS-24", 1)).calls
    assert after[-1].live and len({c.day for c in after}) == len(after), (
        "a live one replaces a test"
    )
    assert (await study_page.calls(pool, "GOLD", 1)).kind is None


async def test_the_chart_of_a_prediction(db, database, learned, said):
    pool = database.pool
    await study_worker.daily(db, STARTED)
    first = await db.fetchrow(
        "SELECT m.id, m.day, m.close, m.series_id FROM study_moments m"
        " JOIN study_series s ON s.id = m.series_id WHERE s.symbol = 'S01'"
    )
    day = await another_day(db)
    await study_worker.daily(db, STARTED)

    # Without live prices: the daily candles, until the newest one.
    path = await study_page.path(pool, first["id"], 2)
    assert path.symbol is None
    assert path.bars[-1].day == day
    assert path.bars[0].day >= first["day"] - study_page.BEFORE
    assert path.trail[0].id == first["id"]
    assert [s.ahead for s in path.trail[0].said] == [1, 2, 3]
    assert {(s.method, s.against) for s in path.trail[0].said} == {(2, False)}
    assert [r.day for r in path.trail[0].results] == [day]
    assert await study_page.path(pool, 999_999, 2) is None

    # The broker's candles alone, when it has live prices and the same share.
    await add_to_watchlist(db, "S01.NAS-24", "S01.NAS-24")
    assert (await study_page.path(pool, first["id"], 2)).symbol is None, "not loaded yet"
    await db.execute(
        "INSERT INTO candles (instrument_id, timeframe, ts, bid_open, bid_high, bid_low, bid_close)"
        " SELECT i.id, '1d', (p.day - 1) + time '22:00' AT TIME ZONE 'UTC',"
        "  p.close, p.close, p.close, p.close * 1.001"
        " FROM study_prices p, instruments i WHERE p.series_id = $1 AND i.symbol = 'S01.NAS-24'"
        " AND p.day > $2",
        *(first["series_id"], first["day"] - timedelta(days=20)),
    )
    path = await study_page.path(pool, first["id"], 2)
    assert path.symbol == "S01.NAS-24"
    assert path.bars[-1].day == day
    found = next(b for b in path.bars if b.day == first["day"])
    assert found.close == pytest.approx(first["close"] * 1.001)

    # After a split, the broker's old candles have other prices than the prediction.
    await db.execute("UPDATE candles SET bid_close = bid_close / 2")
    assert (await study_page.path(pool, first["id"], 2)).symbol is None


async def add_to_watchlist(db, symbol, broker_symbol):
    await db.execute(
        "INSERT INTO instruments (symbol, name, asset_class, price_decimals, broker_symbol, feed,"
        " sort_order) VALUES ($1, $1, 'stock', 2, $2, 'icmarkets', 99)",
        *(symbol, broker_symbol),
    )


async def all_rows(pool, filters):
    rows = []
    while page := (
        await study_page.history(pool, filters.model_copy(update={"skip": len(rows)}))
    ).rows:
        rows += page
    return rows


async def test_the_users_note(db, database, learned, said):
    await study_worker.daily(db, STARTED)
    id = await db.fetchval("SELECT min(id) FROM study_moments")
    pool = database.pool
    assert await study_page.save_note(pool, id, " Watch it. ")
    assert (await study_page.opened(pool, id)).note == "Watch it."
    assert await study_page.save_note(pool, id, "")
    assert (await study_page.opened(pool, id)).note == ""
    assert not await study_page.save_note(pool, 10**9, "x")
    assert await study_page.opened(pool, 10**9) is None


async def test_the_addresses_of_the_page(db, db_config, learned, said):
    await study_worker.daily(db, STARTED)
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

        async def get(path, expected=200):
            answer = await client.get(f"/predictions{path}")
            assert answer.status_code == expected, answer.text
            return answer.json()

        rows = (await get(""))["rows"]
        assert len(rows) == len(SHARES) + 2
        found = await get("/history?ahead=2&against=true&method=3&symbol=s01&tests=true&came=open")
        assert [r["symbol"] for r in found["rows"]] == ["S01"]
        assert (await get("/contest?kind=share&ahead=1&against=true"))["winner"] is None
        assert (await get("/patterns?kind=index&ahead=3&method=1&tests=true"))["rows"] == 0
        id = found["rows"][0]["id"]
        assert (await get(f"/{id}"))["row"]["symbol"] == "S01"
        assert len(await get(f"/{id}/similar?ahead=1&method=2")) == 2
        saved = await client.put(f"/predictions/{id}/note", json={"note": "Mine"})
        assert saved.status_code == 200
        assert (await get(f"/{id}"))["note"] == "Mine"
        assert (await get(f"/{id}/path?method=2"))["trail"][-1]["id"] == id
        await get(f"/{id}/path?method=4", 422)
        await get("/999999/path?method=2", 404)

        await add_to_watchlist(db, "S01", "S01.NAS")
        assert len((await get("/chart?symbol=S01&ahead=3"))["calls"]) == 1
        assert (await get("/chart?symbol=GOLD&ahead=1"))["kind"] is None
        await get("/chart?symbol=nothing&ahead=1", 404)
        await get("/chart?symbol=S01&ahead=4", 422)
        await get("/999999", 404)
        for wrong in ("ahead=4", "method=0", "kind=coin", "since=soon", "symbol=" + "x" * 50):
            await get(f"/history?{wrong}", 422)
        await get("/history?symbol=%27%3B%20DROP%20TABLE%20news")
        too_long = await client.put(f"/predictions/{id}/note", json={"note": "x" * 5001})
        assert too_long.status_code == 422


def test_nobody_wins_by_luck():
    rng = np.random.default_rng(1)
    day = np.repeat(np.arange("2026-01-01", "2026-04-11", dtype="datetime64[D]"), 20)
    move = rng.normal(0, 1, len(day))
    coin = {f"c{m}": rng.uniform(0.45, 0.55, len(day)) for m in METHODS}
    found = {"day": day, "move": move, "usual": np.full(len(day), 0.5), **coin}
    assert study_page._winner(found) is None
    found["c2"] = np.where(move > 0, 0.6, 0.4)
    assert study_page._winner(found) == 2


def test_all_that_a_model_sees_has_words():
    assert list(FACTS) == list(facts.NAMES)
    goods = ((s, study_goods.FACTS[g.group]) for s, g in study_goods.GOODS.items())
    for symbol, seen in [("AAPL", SHARE_FACTS), *((s, INDEX_FACTS) for s in HOMES), *goods]:
        names = columns(seen)
        words = Seen(names, [1.0] * len(seen.names), symbol)
        for name in names:
            label = words.label(name)
            assert label.english and label.urdu
            assert "None" not in label.english + label.urdu
        assert {f.group for f in words.facts()} == set(words.groups)
    assert Seen(["move_1"], [1.0], "AAPL").facts()[0].value.english == "+1.0 usual moves"
    assert Seen(["move_1"], [float("nan")], "AAPL").facts()[0].value is None


def test_the_words_name_what_the_country_looks_at():
    names = columns(INDEX_FACTS)
    british = Seen(names, [1.0] * len(INDEX_FACTS.names), "UK100")
    assert british.label("yield_5").english == "UK 10-year yield: the last 5 days"
    assert british.label("fear").english == "Fear in the market (VSTOXX, Europe)"
    assert british.label("to_bank").english == "Until the next decision of the Bank of England"
    african = Seen(names, [float("nan")] * len(INDEX_FACTS.names), "SA40")
    assert african.value("fear").english == "no free source"
    assert african.value("home_1") is None, "it has a source, but no number on this day"
    american = {f.group for f in Seen(names, [1.0] * len(INDEX_FACTS.names), "US500").facts()}
    assert "america" not in american, "it is its own home"
    # The first models of the indices saw American data. That is how they are explained.
    first = Seen(columns(SHARE_FACTS), [1.0] * len(SHARE_FACTS.names), "UK100")
    assert first.label("yield_5").english == "US 10-year yield: the last 5 days"


ONE_PREDICTION = (
    "INSERT INTO study_predictions SELECT $1, 1, false, 2, 0.6, -0.01, 0.01, '{3}', '{0.1}'"
)


async def as_before_home_data(db):
    """The indices have models that look at the facts of the shares, as in version 0.5.3."""
    await db.execute("DELETE FROM study_versions WHERE kind = 'index'")
    await db.execute(
        "INSERT INTO study_versions (kind, live, number, learned_until, rows, facts, usual, models)"
        " SELECT 'index', true, 1, learned_until, rows, facts, usual, models FROM study_versions"
        " WHERE kind = 'share'"
    )


async def test_models_with_other_facts_follow_the_old_ones(db, database, learned, said):
    await as_before_home_data(db)
    old = await db.fetchval(
        "INSERT INTO study_moments (series_id, version_id, live, day, close, seen)"
        " SELECT s.id, v.id, true, $1, 1, array_fill(1::real, ARRAY[50])"
        " FROM study_series s, study_versions v"
        " WHERE s.symbol = 'USTEC' AND v.kind = 'index' RETURNING id",
        LAST - timedelta(days=5),
    )
    await db.execute(ONE_PREDICTION, old)
    await study_worker.daily(db, STARTED)
    assert said()[-1]["made"] == len(SHARES), "the old models cannot use the new facts"

    await db.execute("UPDATE study_series SET yahoo_at = NULL WHERE symbol = 'GB10Y'")
    await study_worker.learn(db)
    assert "wait for the prices of their home" in said()[-1]["message"]
    await db.execute("UPDATE study_series SET yahoo_at = now() WHERE symbol = 'GB10Y'")
    await study_worker.learn(db)
    versions = await db.fetch("SELECT number, facts FROM study_versions WHERE kind = 'index'"
                              " AND live ORDER BY number")  # fmt: skip
    assert [v["number"] for v in versions] == [1, 2]
    assert versions[1]["facts"] == columns(INDEX_FACTS)
    assert await db.fetchval("SELECT count(*) FROM study_versions WHERE kind = 'share'") == 1
    said()
    await study_worker.learn(db)
    assert said()[-1]["message"] == "", "only once"
    await study_worker.daily(db, STARTED)
    assert said()[-1]["made"] == 2
    page = await study_page.opened(database.pool, old)
    assert page.version.number == 1 and "america" not in page.groups
    assert not page.row.borrowed, "America is the home of this one"


async def test_old_predictions_of_other_countries_are_marked(db, database, learned):
    await as_before_home_data(db)
    british = await add_series(db, "UK100", "index", 50, days=weekdays(LAST, 1))
    id = await db.fetchval(
        "INSERT INTO study_moments (series_id, version_id, live, day, close, seen)"
        " SELECT $1, id, true, $2, 1, array_fill(1::real, ARRAY[50]) FROM study_versions"
        " WHERE kind = 'index' RETURNING id",
        *(british, LAST),
    )
    await db.execute(ONE_PREDICTION, id)
    page = await study_page.today(database.pool)
    assert [r.borrowed for r in page.rows] == [True]
    assert (await study_page.opened(database.pool, id)).row.borrowed


async def test_an_index_waits_for_its_own_country_only(db, learned, said):
    old = FRANKFURT.ready(LAST) - timedelta(hours=1)
    await db.execute("UPDATE study_series SET yahoo_at = $1 WHERE symbol = '^STOXX'", old)
    await study_worker.daily(db, STARTED)
    assert said()[-1]["made"] == len(SHARES) + 2, "nobody here looks at Europe"
    world = await study_worker.World.read(db)
    assert world.fresh("index", "US500", LAST) and world.fresh("share", "S01", LAST)
    assert not world.fresh("index", "UK100", LAST)


# ---------------------------------------------------------------------- gold, silver, oil and gas
@pytest.fixture
async def metals(db, monkeypatch):
    """Gold and silver: an older history, and three years at the broker until the last close."""
    monkeypatch.setattr(study_learn, "KINDS", {"metals": "metals"})
    monkeypatch.setattr(study_worker, "KINDS", {"metals": "metals"})
    last = GOODS_MARKET.last_ready(NOW).astimezone(GOODS_MARKET.zone).date()
    ids = {r["symbol"]: r["id"] for r in await db.fetch("SELECT id, symbol FROM instruments")}
    columns = ["instrument_id", "timeframe", "ts", *(f"bid_{k}" for k in ("open", "high", "low"))]
    columns += ["bid_close", "volume"]
    for seed, symbol in enumerate(("GOLD", "SILVER")):
        await db.execute(
            "INSERT INTO study_series (symbol, kind, name, yahoo_symbol, broker_symbol, origin)"
            " SELECT $1, 'metals', $1, broker_symbol, broker_symbol, 'icmarkets' FROM instruments"
            " WHERE symbol = $1",
            symbol,
        )
        days = weekdays(last)
        close = 100 * np.exp(np.cumsum(np.random.default_rng(seed).normal(0, 0.01, len(days))))
        for name, more, first in ((f"{symbol}.MQ", 1.0, 0), (symbol, 1.001, len(days) - 780)):
            rows = [
                (ids[name], "1d", opened(d), *(float(c * more * k) for k in (1, 1.01, 0.99, 1)), 5)
                for d, c in zip(days[first:], close[first:], strict=True)
            ]
            await db.copy_records_to_table("candles", records=rows, columns=columns)
        await add_quarter(db, symbol, last)
    return last


def opened(day):
    """When a day of gold begins: at 17:00 of the day before in New York."""
    return GOODS_MARKET.closing(day - timedelta(days=1))


async def add_quarter(db, symbol, day):
    """The last quarter of an hour of a day, which ends at its close."""
    await db.execute(
        "INSERT INTO candles (instrument_id, timeframe, ts, bid_open, bid_high, bid_low,"
        " bid_close, volume) SELECT instrument_id, '15m', $2, bid_open, bid_high, bid_low,"
        " bid_close, 5 FROM candles WHERE timeframe = '1d' AND ts = $3 AND instrument_id ="
        " (SELECT id FROM instruments WHERE symbol = $1)",
        *(symbol, GOODS_MARKET.closing(day) - timedelta(minutes=15), opened(day)),
    )


async def test_gold_learns_from_old_prices_and_is_predicted_from_the_brokers(
    db, database, metals, said
):
    pool = database.pool
    await db.execute("DELETE FROM candles WHERE timeframe = '15m'")
    await study_worker.learn(db)
    assert said()[-1]["learned"] == 1
    await study_worker.daily(db, STARTED)
    told = said()[-1]
    assert told["made"] == 0 and told["waits"], "the newest daily candle may not be final"

    for symbol in ("GOLD", "SILVER"):
        await add_quarter(db, symbol, metals)
    await study_worker.daily(db, STARTED)
    told = said()[-1]
    assert told["made"] == 2 and not told["waits"]
    page = await study_page.today(pool)
    gold = next(r for r in page.rows if r.symbol == "GOLD")
    broker = await db.fetchval(
        "SELECT bid_close FROM candles WHERE timeframe = '1d' AND ts = $1 AND instrument_id ="
        " (SELECT id FROM instruments WHERE symbol = 'GOLD')",
        opened(metals),
    )
    assert (gold.kind, gold.day) == ("metals", metals)
    assert gold.close == pytest.approx(broker), "not the price of the older history"
    since = gold.made_at - GOODS_MARKET.closing(metals)
    assert gold.after == pytest.approx(since.total_seconds() / 3600)
    whole = await study_page.opened(pool, gold.id)
    assert len(whole.facts) == len(study_goods.FACTS["metals"].names)
    assert "vwap" in {f.name for f in whole.facts}

    # The next day decides, and only when it is over.
    day = next(d for d in weekdays(metals + timedelta(days=4)) if d > metals)
    await db.execute(
        "INSERT INTO candles (instrument_id, timeframe, ts, bid_open, bid_high, bid_low,"
        " bid_close, volume) SELECT instrument_id, '1d', $2, bid_open, bid_high, bid_low,"
        " bid_close * 1.02, 5 FROM candles c JOIN instruments i ON i.id = c.instrument_id"
        " WHERE timeframe = '1d' AND ts = $1 AND i.symbol IN ('GOLD', 'SILVER')",
        *(opened(metals), opened(day)),
    )
    await study_worker.daily(db, STARTED)
    assert said()[-1]["judged"] == 0


async def test_a_day_that_only_looked_missed_is_predicted(db, database, metals, said):
    """As that before New Year, until the holidays of IC Markets were known."""
    await study_worker.learn(db)
    await db.execute(
        "INSERT INTO study_missed (series_id, day, reason)"
        " SELECT id, d, $2 FROM study_series, unnest($1::date[]) d WHERE kind = 'metals'",
        *([metals, metals - timedelta(days=7)], study_worker.CLOSED),
    )
    await study_worker.daily(db, STARTED)
    assert said()[-1]["made"] == 2
    left = await db.fetch("SELECT DISTINCT day FROM study_missed")
    assert [r["day"] for r in left] == [metals - timedelta(days=7)], "the others stay"
    assert (await study_page.today(database.pool)).missed == []


async def test_gold_learns_also_from_the_broker(db, metals, said):
    world = await study_worker.World.read(db)
    older, broker = await world.school(db, "metals"), world.table("metals")
    lesson = await world.lesson(db, "metals")
    pairs = list(zip(lesson.symbol.tolist(), lesson.day.tolist(), strict=True))
    assert len(pairs) == len(set(pairs)), "no day counts twice"
    first = broker.day.min()
    assert (lesson.day < first).sum() == (older.day < first).sum() > 0
    assert (lesson.day >= first).sum() == len(broker.day)
    last = np.flatnonzero(lesson.day == lesson.day.max())
    np.testing.assert_array_equal(lesson.facts[last], broker.facts[broker.day == broker.day.max()])


async def test_the_past_of_gold(db, database, metals, said):
    await study_worker.learn(db)
    said()
    await study_worker.tests(db)
    rows = await db.fetch(
        "SELECT m.day, m.close, c.bid_close, r.move FROM study_moments m"
        " JOIN study_series s ON s.id = m.series_id JOIN instruments i ON i.symbol = s.symbol"
        " JOIN candles c ON c.instrument_id = i.id AND c.timeframe = '1d'"
        "  AND ((c.ts AT TIME ZONE 'America/New_York') + interval '7 hours')::date = m.day"
        " LEFT JOIN study_results r ON r.moment_id = m.id AND r.ahead = 1 WHERE NOT m.live"
    )
    assert rows and all(r["close"] == pytest.approx(r["bid_close"]) for r in rows)
    assert min(r["day"] for r in rows).year == YEAR, "older years are only added up"
    years = await db.fetch(
        "SELECT DISTINCT extract(year FROM day)::int, max(count) OVER () FROM study_test_days"
    )
    assert {tuple(y) for y in years} == {(YEAR - 1, 2), (YEAR, 2)}, "each day once"
    said()
    await study_worker.tests(db)
    assert len(said()) == 1, "nothing is tested twice"
    calls = await study_page.calls(database.pool, "GOLD", 1)
    assert calls.kind == "metals" and len(calls.scores) == 3


async def test_without_the_older_history_nothing_is_learned(db, metals, said):
    await db.execute("DELETE FROM candles WHERE instrument_id = (SELECT id FROM instruments"
                     " WHERE symbol = 'SILVER.MQ')")  # fmt: skip
    await study_worker.learn(db)
    assert said()[-1]["learned"] == 0


async def test_nothing_happens_before_they_are_listed(db, metals, said):
    """After an update, the tests of the past can come before the prices that list them."""
    await db.execute("DELETE FROM study_series WHERE kind = 'metals'")
    await db.execute(
        "INSERT INTO study_versions (kind, live, number, learned_until, rows, facts, usual, models)"
        " VALUES ('share', true, 1, $1, 1, '{}', '{}', '')",
        LAST,
    )
    await study_worker.learn(db)
    assert said()[-1]["learned"] == 0
    await study_worker.tests(db)
    assert not await db.fetchval("SELECT count(*) FROM study_versions WHERE NOT live")


def test_gold_can_be_predicted_until_eight():
    friday = date(2026, 7, 10)
    assert GOODS_MARKET.closing(friday) == datetime(2026, 7, 10, 21, tzinfo=UTC)
    read = datetime(2026, 7, 10, 23, tzinfo=UTC)
    assert GOODS_MARKET.next_opening(friday, read) == datetime(2026, 7, 13, 8, tzinfo=UTC)


async def test_the_predictions_look_again_for_prices(database):
    waits = True

    class Waits(Told):
        async def run(self, what, tell):
            return await super().run(what, tell) | {"waits": waits and what == "daily"}

    job = Predictions(database, Waits())
    friday = datetime(2026, 7, 11, 1, tzinfo=UTC)  # after all have closed
    waited = []
    for _ in range(5):
        await job.work()
        waited.append(job.after(friday) - friday)
    first = predictions.LOOK_FOR_PRICES
    assert waited == [first, 2 * first, 4 * first, 8 * first, predictions.LONGEST_WAIT]
    assert "waits" not in await job.work()
    waits = False
    await job.work()
    assert job.after(friday) - friday > timedelta(days=1)


# ---------------------------------------------------------------------- the tasks
async def test_the_worker_is_a_process_of_its_own(database, db_config):
    told = []
    said = await Workers(db_config).run("tests", told.append)
    assert said == {"message": "It waits for the first models"} == told[-1]


async def test_a_worker_that_stops_is_reported(database, db_config, caplog):
    with pytest.raises(JobFailed, match="Details are in the log"):
        await Workers(db_config).run("nonsense", lambda _: None)
    assert "ValueError" in caplog.text
    assert db_config.db_password.get_secret_value() not in caplog.text


class Told:
    def __init__(self):
        self.asked = []

    async def run(self, what, tell):
        self.asked.append(what)
        tell({"doing": "Working", "done": 1, "total": 2})
        return {"message": f"{what} is done"}


async def test_prices_start_the_predictions_unless_they_are_paused(database):
    workers = Told()
    job, tests = Predictions(database, workers), PastTests(database, workers)
    job.then = tests.new_models
    task = asyncio.create_task(job.run())
    await asyncio.sleep(0.2)
    job.paused = True
    job.prices_are_in()
    await asyncio.sleep(0.2)
    assert workers.asked == []
    job.paused = False
    job.prices_are_in()
    async with asyncio.timeout(5):
        while job.last is None:
            await asyncio.sleep(0.05)
    task.cancel()
    assert workers.asked == ["learn", "daily"]
    assert job.result["message"] == "learn is done. daily is done"
    assert job.version == 1
    assert tests._now.is_set(), "the past years come after the first predictions"
    await tests.once()
    tests._now.clear()
    tests.new_models(False)
    assert not tests._now.is_set(), "only once"
    tests.new_models(True)
    assert tests._now.is_set(), "new models are tested too"


async def test_the_past_waits_until_the_models_have_learned(database, monkeypatch):
    monkeypatch.setattr(predictions, "LOOK_AGAIN", 0.05)
    workers = Told()
    tests = PastTests(database, workers)
    task = asyncio.create_task(tests.once())
    await asyncio.sleep(0.3)
    assert workers.asked == [] and tests.running and "Waits" in tests.doing
    await Predictions(database, workers).once()
    async with asyncio.timeout(5):
        await task
    assert workers.asked == ["learn", "daily", "tests"]


async def test_the_past_of_the_indices_waits_for_their_home_prices(db, database, learned, said):
    await db.execute("UPDATE study_series SET yahoo_at = NULL WHERE symbol = 'GB10Y'")
    await study_worker.tests(db)
    last = said()[-1]
    assert last["waits"] and "wait for the prices of their home" in last["message"]
    kinds = await db.fetch("SELECT DISTINCT kind FROM study_versions WHERE NOT live")
    assert [r["kind"] for r in kinds] == ["share"], "nothing wrong is kept"

    class Waits(Told):
        async def run(self, what, tell):
            return last

    await db.execute("INSERT INTO task_runs (task, last_ok) VALUES ('predictions', now())")
    job = PastTests(database, Waits())
    await job.once()
    assert job.last is None and "wait for" in job.error
    assert job.next < datetime.now(UTC) + timedelta(hours=1), "it tries again soon"


def test_a_day_is_missed_only_by_those_that_were_there():
    world = study_worker.World({}, {}, {("share", "S"): {"id": 1}}, {1: [(date(2020, 1, 1), LAST)]})
    assert world.present("share", "S", LAST - timedelta(days=1))
    assert not world.present("share", "S", LAST), "it has left"
    assert world.present("index", "DE40", LAST)
