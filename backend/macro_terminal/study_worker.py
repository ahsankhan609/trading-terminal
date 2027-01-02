"""Learns, predicts, checks what came true and tests the past years: the heavy part of the
predictions. It runs as a process of its own with a low priority, so that the app stays quick:

    python -m macro_terminal.study_worker learn | daily | renew | tests

It writes one line of JSON for each step, and one with "message" at the end.
"""

import asyncio
import json
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

import asyncpg
import numpy as np
import psutil

from . import study_goods
from . import study_learn as models
from . import study_renewal as renewal
from .backup_file import connect_to
from .config import Config
from .database import prepare
from .study_backtest import FIRST_TEST, Target, logistic_years, of_year, targets, trees_year
from .study_facts import BENCHMARK, HORIZONS, MIN_HISTORY, Series, Table, outcomes
from .study_goods import GOODS, Past, both
from .study_home import SOURCES, clock, load, needed
from .study_home import table as table_of
from .study_learn import FACTS, KINDS
from .study_markets import market_of
from .study_models import LOGISTIC, Answer, Trees

THREADS = 2
SHOWN_SINCE = 2025  # tests from this year on are kept one by one, with their reasons
ENOUGH = timedelta(days=900)  # the facts of a day need 250 trading days before it
FILLED = timedelta(days=450)  # missed days are predicted later for so long. They need facts too
LONGEST_BREAK = timedelta(days=7)  # no market has more holidays: the prices must be old
MOOD_DAYS = timedelta(days=7)
STEPS = 20  # of the chances, 5 points each
FIFTH = 5
CLOSED = "The app was not running before the next session began."
LATE = "The computer slept, the task was paused, or the final prices came too late."
NO_PRICE = "It had no price on this day."


def say(**what: Any) -> None:
    print(json.dumps(what), flush=True)


@dataclass
class World:
    """All prices, and what the database knows of their owners. Gold, silver, oil and gas have
    those of IC Markets here, on which they are predicted and judged."""

    series: dict[tuple[str, str], Series]
    events: dict[str, np.ndarray]
    rows: dict[tuple[str, str], asyncpg.Record]
    spells: dict[int, list[tuple[date, date]]]
    goods: study_goods.World | None = None
    tables: dict[str, Table] = field(default_factory=dict)  # those that were asked for

    @classmethod
    async def read(cls, db: asyncpg.Connection, since: date | None = None) -> World:
        series, events = await load(db, since)
        rows = await db.fetch("SELECT id, kind, symbol, broker_symbol, yahoo_at FROM study_series")
        spells: dict[int, list[tuple[date, date]]] = {}
        for r in await db.fetch("SELECT series_id, joined, gone FROM index_members"):
            until = r["gone"] or date.max
            spells.setdefault(r["series_id"], []).append((r["joined"] or date.min, until))
        goods = await study_goods.load(db, series, events, broker=True)
        for symbol, s in goods.goods.items():
            kind = GOODS[symbol].group
            series[kind, symbol] = replace(s, kind=kind)
        return cls(series, events, {(r["kind"], r["symbol"]): r for r in rows}, spells, goods)

    def table(self, kind: str) -> Table:
        """What the models are asked about."""
        if kind not in self.tables:
            self.tables[kind] = (
                study_goods.table(self.goods, kind)
                if kind in study_goods.FACTS
                else table_of(self.series, self.events, kind)
            )
        return self.tables[kind]

    async def school(self, db: asyncpg.Connection, kind: str) -> Table:
        """What the models of the tests learn from."""
        if kind in study_goods.FACTS:
            return study_goods.table(await study_goods.load(db, self.series, self.events), kind)
        return self.table(kind)

    async def lesson(self, db: asyncpg.Connection, kind: str) -> Table:
        """What the models learn from that are used: of the goods, also the days of IC Markets."""
        school = await self.school(db, kind)
        if kind in study_goods.FACTS and school.symbols:
            return study_goods.lesson(school, self.table(kind))
        return school

    def owner(self, kind: str, symbol: str) -> asyncpg.Record:
        return self.rows[kind, symbol]

    def present(self, kind: str, symbol: str, day: date) -> bool:
        """Whether it is predicted on this day."""
        if kind != "share":
            return True
        spells = self.spells.get(self.owner(kind, symbol)["id"], [])
        return any(joined <= day < gone for joined, gone in spells)

    def fresh(self, kind: str, symbol: str, day: date) -> bool:
        """Whether all that the models look at was read after it was final."""
        ready = market_of(kind, symbol).ready(day)
        if kind in study_goods.FACTS:  # its own prices are only here when they are final
            looked_at = list(study_goods.FACTORS)
        else:
            looked_at = needed(symbol) if kind == "index" else [BENCHMARK, ("index", "US500")]
        if kind == "share":
            looked_at += [k for k in self.series if k[0] == "factor"]
        return all(
            k in self.rows
            and self.rows[k]["yahoo_at"] is not None
            and self.rows[k]["yahoo_at"] >= clock(*k).last_ready(ready)
            for k in looked_at
        )

    def next_opening(self, kind: str, symbol: str, day: date) -> datetime:
        """When the session after `day` began, or will begin."""
        market, days = market_of(kind, symbol), self.series[kind, symbol].day
        after = np.searchsorted(days, np.datetime64(day), side="right")
        if after < len(days):
            return market.opening(days[after].item())
        if kind in study_goods.FACTS:
            return market.next_opening(day, self.goods.read_at[symbol])
        return market.next_opening(day, self.owner(kind, symbol)["yahoo_at"])


async def _kinds(db: asyncpg.Connection) -> list[str]:
    """Without those that have no older history to learn from."""
    return [k for k in KINDS if k not in study_goods.FACTS or await study_goods.there(db, k)]


# ---------------------------------------------------------------------- learning
async def learn(db: asyncpg.Connection) -> None:
    """The first models of each kind, and new ones when they have other facts to look at."""
    versions = {k: await _live_version(db, k) for k in await _kinds(db)}
    missing = [k for k, v in versions.items() if v is None or not _up_to_date(k, v)]
    if "index" in missing and await _not_read(db):
        missing.remove("index")
        say(message="The indices wait for the prices of their home countries")
        if not missing:
            return
    world = await World.read(db) if missing else None
    for kind in missing:
        await _learn_one(db, world, kind, used=True)
    say(
        message=f"{len(missing)} groups of models have learned" if missing else "",
        learned=len(missing),
    )


async def _learn_one(db: asyncpg.Connection, world: World, kind: str, *, used: bool) -> None:
    table = await world.lesson(db, kind)

    def tell(done: int, total: int) -> None:
        say(doing=f"Learning from the {KINDS[kind]}", done=done, total=total)

    learned = models.learn_all(table, kind, Trees(THREADS), tell)
    known = ~np.isnan(table.moves[:, 0])
    await db.execute(
        "INSERT INTO study_versions"
        " (kind, live, number, learned_until, rows, facts, usual, models, used_at)"
        " SELECT $1, true, coalesce(max(number), 0) + 1, $2, $3, $4, $5, $6,"
        "  CASE WHEN $7 THEN now() END FROM study_versions WHERE kind = $1 AND live",
        *(kind, table.day[known].max().item(), int(known.sum()), models.columns(table.seen)),
        *([m.usual for m in learned], models.pack(learned), used),
    )


async def _live_version(
    db: asyncpg.Connection, kind: str, at: datetime | None = None
) -> asyncpg.Record | None:
    """The models that are in use, or were at this time."""
    return await db.fetchrow(
        "SELECT id, number, learned_at, learned_until, facts, models FROM study_versions"
        " WHERE kind = $1 AND live AND used_at <= coalesce($2, now()) ORDER BY number DESC LIMIT 1",
        *(kind, at),
    )


def _up_to_date(kind: str, version: asyncpg.Record) -> bool:
    """Whether it looks at what this version of the app looks at."""
    return version["facts"] == models.columns(FACTS[kind])


async def _not_read(db: asyncpg.Connection) -> bool:
    """Whether the first reading of the home countries is not finished."""
    read = await db.fetchval(
        "SELECT count(*) FROM study_series WHERE kind = 'home' AND yahoo_at IS NOT NULL"
        " AND symbol = ANY($1::text[])",
        list(SOURCES),
    )
    return read < len(SOURCES)


# ---------------------------------------------------------------------- every day
async def daily(db: asyncpg.Connection, app_started: datetime) -> None:
    """Predict what can still be predicted, fill what was missed, and check what came true."""
    today = datetime.now(UTC).date()
    world = await World.read(db, today - ENOUGH)
    made: list[str] = []
    missed = later = 0
    for kind in KINDS:
        version = await _live_version(db, kind)
        if version is None:
            continue
        if not _up_to_date(kind, version):
            continue  # the new models have not learned yet
        made += await _predict(db, world, kind, version)
        missed += await _note_missed(db, world, kind, version["learned_at"], app_started)
        later += await _fill_missed(db, world, kind)
    judged = await _judge(db, world)
    parts = [f"{len(made)} new predictions"] if made else []
    parts += [f"{later} made later"] if later else []
    parts += [f"{judged} results"] if judged else []
    parts += [f"{missed} missed"] if missed else []
    say(
        message=", ".join(parts) or "Nothing new",
        made=len(made),
        judged=judged,
        missed=missed,
        later=later,
        waits=await _waits(db, world),
    )


async def _waits(db: asyncpg.Connection, world: World) -> bool:
    """Whether gold, silver, oil or gas can still be predicted today, but had no final prices."""
    now = datetime.now(UTC)
    for kind in study_goods.FACTS:
        if not await _live_version(db, kind):
            continue
        for symbol in [s for s, good in GOODS.items() if good.group == kind]:
            if (kind, symbol) not in world.series:
                continue
            market = market_of(kind, symbol)
            day = market.last_ready(now).astimezone(market.zone).date()
            if now < market.next_opening(day, now) and not await db.fetchval(
                "SELECT EXISTS (SELECT FROM study_moments WHERE live AND series_id = $1"
                " AND day = $2)",
                *(world.owner(kind, symbol)["id"], day),
            ):
                return True
    return False


async def _judge(db: asyncpg.Connection, world: World) -> int:
    rows = await db.fetch(
        "SELECT m.id, s.kind, s.symbol, m.day, m.made_at, m.later, h.ahead FROM study_moments m"
        " JOIN study_series s ON s.id = m.series_id"
        " CROSS JOIN unnest($1::smallint[]) AS h(ahead)"
        " LEFT JOIN study_results r ON r.moment_id = m.id AND r.ahead = h.ahead"
        " WHERE m.live AND r.moment_id IS NULL",
        list(HORIZONS),
    )
    came: dict[tuple[str, str], tuple[np.ndarray, ...]] = {}
    results = []
    for r in rows:
        key = (r["kind"], r["symbol"])
        if key not in world.series:
            continue
        s = world.series[key]
        at = int(np.searchsorted(s.day, np.datetime64(r["day"])))
        if at + r["ahead"] >= len(s.day) or s.day[at] != np.datetime64(r["day"]):
            continue
        if key not in came:
            came[key] = outcomes(s, world.series[BENCHMARK])
        moves, others, _ = came[key]
        column = HORIZONS.index(r["ahead"])
        benchmark_is_there = world.series[BENCHMARK].day[-1] >= s.day[at + r["ahead"]]
        if r["kind"] == "share" and not benchmark_is_there:
            continue  # the index is read a little later than the share
        late = not r["later"] and r["made_at"] >= world.next_opening(*key, r["day"])
        day, move = s.day[at + r["ahead"]].item(), float(moves[at, column])
        results.append((r["id"], r["ahead"], day, move, _number(others[at, column]), late))
    await db.copy_records_to_table(
        "study_results",
        records=results,
        columns=["moment_id", "ahead", "day", "move", "other", "late"],
    )
    return len(results)


def _number(value: float) -> float | None:
    return None if np.isnan(value) else float(value)


async def _predict(
    db: asyncpg.Connection, world: World, kind: str, version: asyncpg.Record
) -> list[str]:
    there = {
        (r["series_id"], r["day"])
        for r in await db.fetch(
            "SELECT series_id, day FROM study_moments WHERE live AND day > $1",
            datetime.now(UTC).date() - timedelta(days=30),
        )
    }
    wanted: dict[str, date] = {}
    for of, symbol in world.series:
        s = world.series[of, symbol]
        if of != kind or len(s.day) < MIN_HISTORY:
            continue
        day = s.day[-1].item()
        opening = world.next_opening(kind, symbol, day)
        if kind == "share" and s.day[-1] != world.series[BENCHMARK].day[-1]:
            continue  # it was not traded
        if (
            (world.owner(kind, symbol)["id"], day) not in there
            and world.present(kind, symbol, day)
            and world.fresh(kind, symbol, day)
            and datetime.now(UTC) < opening
            and opening.date() - day <= LONGEST_BREAK
        ):
            wanted[symbol] = day
    return await _make(db, world, kind, version, wanted) if wanted else []


async def _fill_missed(db: asyncpg.Connection, world: World, kind: str) -> int:
    """Predicts missed days as it would have been done in time: by the models that were in use, and
    from the facts at that close. So their results count, as those of the others do."""
    rows = await db.fetch(
        "SELECT s.symbol, m.day FROM study_missed m JOIN study_series s ON s.id = m.series_id"
        " WHERE s.kind = $1 AND m.reason <> $2 AND m.day > $3 ORDER BY m.day",
        *(kind, NO_PRICE, datetime.now(UTC).date() - FILLED),
    )
    groups: dict[tuple[date, int], dict[str, date]] = {}
    versions: dict[int, asyncpg.Record] = {}
    for symbol, day in rows:
        s = world.series.get((kind, symbol))
        if s is None or np.datetime64(day) not in s.day or not world.fresh(kind, symbol, day):
            continue
        version = await _live_version(db, kind, world.next_opening(kind, symbol, day))
        if version and version["learned_until"] < day and _up_to_date(kind, version):
            versions[version["id"]] = version
            groups.setdefault((day, version["id"]), {})[symbol] = day
    made = 0
    for (_, id), wanted in groups.items():
        made += len(await _make(db, world, kind, versions[id], wanted, later=True))
    return made


async def _make(
    db: asyncpg.Connection,
    world: World,
    kind: str,
    version: asyncpg.Record,
    wanted: dict[str, date],
    *,
    later: bool = False,
) -> list[str]:
    """Predicts from one day of each instrument. Returns those that were still in time, or all."""
    say(doing=f"Predicting {len(wanted)} {KINDS[kind]}")
    table = world.table(kind)
    last = np.array([wanted.get(s, date.min) for s in table.symbols], dtype="datetime64[D]")
    rows = np.flatnonzero(table.day == last[table.symbol])
    trees = Trees(THREADS)
    if not len(rows):
        return []
    found = [models.answers(m, table.facts[rows], trees) for m in models.unpack(version["models"])]
    more = (
        None
        if later
        else [
            await _known_now(db, world.owner(kind, table.symbols[i])["broker_symbol"])
            for i in table.symbol[rows]
        ]
    )
    async with db.transaction():
        now = datetime.now(UTC)
        keep = [
            n
            for n, row in enumerate(rows)
            if later or now < world.next_opening(kind, table.symbols[table.symbol[row]], wanted[
                table.symbols[table.symbol[row]]])
        ]  # fmt: skip
        await _save(
            db,
            world,
            kind,
            version["id"],
            table,
            rows,
            found,
            more,
            keep=keep,
            live=True,
            later=later,
        )
        made = [table.symbols[table.symbol[rows[n]]] for n in keep]
        # Also one that only looked missed, because of a holiday that nobody knew of.
        await db.executemany(
            "DELETE FROM study_missed WHERE series_id = $1 AND day = $2",
            [(world.owner(kind, s)["id"], wanted[s]) for s in made],
        )
    return made


async def _known_now(db: asyncpg.Connection, broker_symbol: str | None) -> dict[str, Any]:
    """What the models do not use yet, because the app has too little of the past of it."""
    if broker_symbol is None:
        return {}
    news = await db.fetchrow(
        "SELECT avg(n.sentiment) AS mood, count(*) AS news FROM news n WHERE n.rated_at IS NOT NULL"
        " AND n.published_at > now() - $2::interval AND EXISTS (SELECT FROM news_links l"
        "  JOIN news_symbols s USING (symbol) WHERE l.news_id = n.id AND $1 = ANY(s.same))",
        broker_symbol,
        MOOD_DAYS,
    )
    found: dict[str, Any] = {"news": news["news"]}
    if news["mood"] is not None:
        found["mood"] = round(float(news["mood"]), 3)
    figures = await db.fetchval(
        "SELECT c.figures FROM company_figures c JOIN instruments i ON i.id = c.instrument_id"
        " WHERE i.broker_symbol = $1 ORDER BY c.day DESC LIMIT 1",
        broker_symbol,
    )
    today = str(datetime.now(UTC).date())
    coming = [e.get("date") or "" for e in (figures or {}).get("next_earnings") or []]
    if coming := [d for d in coming if d >= today]:
        found["earnings"] = min(coming)
    return found


async def _save(
    db: asyncpg.Connection,
    world: World,
    kind: str,
    version: int,
    table: Table,
    rows: np.ndarray,
    found: list[dict[str, Answer]],
    more: list[dict[str, Any]] | None = None,
    *,
    keep: Iterable[int],
    live: bool,
    later: bool = False,
) -> list[int]:
    """The moments and their predictions. `found` has an answer for each of `rows` and target."""
    keep = list(keep)
    ids = [
        r[0]
        for r in await db.fetch(
            "SELECT nextval(pg_get_serial_sequence('study_moments', 'id'))"
            " FROM generate_series(1, $1::int)",
            len(keep),
        )
    ]
    moments = []
    for id, n in zip(ids, keep, strict=True):
        row = rows[n]
        symbol = table.symbols[table.symbol[row]]
        s, day = world.series[kind, symbol], table.day[row]
        close = float(s.close[np.searchsorted(s.day, day)])
        owner, seen = world.owner(kind, symbol)["id"], table.facts[row].tolist()
        known = more[n] if more else {}
        moments.append((id, owner, version, live, later, day.item(), close, seen, known))
    await db.executemany(
        "INSERT INTO study_moments (id, series_id, version_id, live, later, day, close, seen, more)"
        " OVERRIDING SYSTEM VALUE VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)",
        moments,
    )

    def predictions() -> Iterable[tuple[Any, ...]]:
        for target, by_name in zip(targets(kind), found, strict=True):
            for method, name in models.METHODS.items():
                answer = by_name[name]
                reasons, weights = models.strongest(answer.why[keep])
                for i, n in enumerate(keep):
                    yield (
                        *(ids[i], target.ahead, target.against, method),
                        *(float(v[n]) for v in (answer.chance, answer.low, answer.high)),
                        *(reasons[i].tolist(), weights[i].tolist()),
                    )

    await db.copy_records_to_table(
        "study_predictions",
        records=predictions(),
        columns=[
            *("moment_id", "ahead", "against", "method"),
            *("chance", "low", "high", "reasons", "weights"),
        ],
    )
    return ids


async def _note_missed(
    db: asyncpg.Connection, world: World, kind: str, learned_at: datetime, app_started: datetime
) -> int:
    """Days on which a prediction was possible but was not made."""
    since = learned_at.date() - timedelta(days=5)
    there = {
        (r["series_id"], r["day"])
        for r in await db.fetch(
            "SELECT series_id, day FROM study_moments WHERE live AND day >= $1"
            " UNION ALL SELECT series_id, day FROM study_missed WHERE day >= $1",
            since,
        )
    }
    benchmark = world.series[BENCHMARK].day
    benchmark = set(benchmark[benchmark >= np.datetime64(since)].tolist())
    missed = []
    for of, symbol in world.series:
        s = world.series[of, symbol]
        if of != kind or len(s.day) < MIN_HISTORY:
            continue
        owner = world.owner(kind, symbol)["id"]
        own = set(s.day[s.day >= np.datetime64(since)].tolist())
        days = benchmark if kind == "share" else own
        for day in days:
            if (owner, day) in there or not world.present(kind, symbol, day):
                continue
            # A share without a price on this day has the next session of its market.
            opening = world.next_opening(*((kind, symbol) if day in own else BENCHMARK), day)
            if not learned_at < opening <= datetime.now(UTC):
                continue
            reason = NO_PRICE if day not in own else CLOSED if app_started >= opening else LATE
            missed.append((owner, day, reason))
    await db.executemany(
        "INSERT INTO study_missed (series_id, day, reason) VALUES ($1, $2, $3)"
        " ON CONFLICT DO NOTHING",
        missed,
    )
    return len(missed)


# ---------------------------------------------------------------------- every month
async def renew(db: asyncpg.Connection) -> None:
    """Compare the new models with those in use, and learn the next ones in a new month."""
    now = datetime.now(UTC)
    recent: World | None = None
    parts, ready, due = [], [], []
    for kind in await _kinds(db):
        current = await _live_version(db, kind)
        if current is None or not _up_to_date(kind, current):
            continue  # the first ones have to learn
        newest = await db.fetchrow(
            "SELECT id, number, learned_at, learned_until, facts, models, proof FROM study_versions"
            " WHERE kind = $1 AND live AND number > $2 AND refused_at IS NULL"
            " ORDER BY number DESC LIMIT 1",
            *(kind, current["number"]),
        )
        if newest is not None:
            say(doing=f"Comparing old and new models for the {KINDS[kind]}")
            recent = recent or await World.read(db, now.date() - ENOUGH)
            proof = _proof(recent, kind, current, newest)
            refused = not _up_to_date(kind, newest) or (proof.enough and not proof.passed)
            await db.execute(
                "UPDATE study_versions SET proof = $2, refused_at = CASE WHEN $3 THEN now() END"
                " WHERE id = $1 AND used_at IS NULL AND refused_at IS NULL",
                *(newest["id"], proof.model_dump(mode="json"), refused),
            )
            if not refused:
                if proof.passed and not renewal.Proof(**newest["proof"] or {"days": 0}).passed:
                    ready.append(KINDS[kind])
                continue
            parts.append(f"the new models for the {KINDS[kind]} were not better")
        last = await db.fetchval(
            "SELECT max(learned_at) FROM study_versions WHERE kind = $1 AND live", kind
        )
        if renewal.due(last, now):
            due.append(kind)
    if due:
        world = await World.read(db)
        for kind in due:
            await _learn_one(db, world, kind, used=False)
        parts.append(f"new models have learned from the {', '.join(KINDS[k] for k in due)}")
    parts += [f"new models for the {k} can be used" for k in ready]
    text = ", and ".join(parts)
    say(message=text[:1].upper() + text[1:] or "Nothing new", ready=ready, learned=len(due))


def _proof(world: World, kind: str, old: asyncpg.Record, new: asyncpg.Record) -> renewal.Proof:
    if not _up_to_date(kind, new):
        return renewal.Proof(days=0)
    since = max(old["learned_until"], new["learned_until"])
    both = (models.unpack(v["models"]) for v in (old, new))
    return renewal.compare(world.table(kind), kind, *both, since, Trees(THREADS))


# ---------------------------------------------------------------------- the past
async def tests(db: asyncpg.Connection) -> None:
    """Each past year, predicted by models that learned only from the years before it."""
    kinds = await _kinds(db)
    done = {
        (r["kind"], r["number"])
        for r in await db.fetch("SELECT kind, number FROM study_versions WHERE NOT live")
    }
    learned = await db.fetchval(
        "SELECT min(learned_until) FROM study_versions WHERE used_at IS NOT NULL"
    )
    if learned is None:
        say(message="It waits for the first models")
        return
    last = learned.year  # after it, the live predictions are the test
    years = range(last, FIRST_TEST - 1, -1)  # the newest first: these are shown one by one
    total, count = len(kinds) * len(years), len(done)
    open_years = {k: [y for y in years if (k, y) not in done] for k in kinds}
    world = await World.read(db) if any(open_years.values()) else None
    for kind, missing in open_years.items():
        if not missing:
            continue
        if kind == "index" and await _not_read(db):  # the results would be kept for ever
            say(message="The indices wait for the prices of their home countries", waits=True)
            return
        of, goals = await _past(db, world, kind), targets(kind)
        first = []
        for goal in goals:
            say(doing=f"Testing Logistic on the {KINDS[kind]}", done=count, total=total)
            answer = logistic_years(of.school, goal, last)
            answer["why"] = answer["why"][of_year(of.school, SHOWN_SINCE)[1].argmax() :]
            first.append(answer)
        for year in missing:
            say(doing=f"Testing {year} for the {KINDS[kind]}", done=count, total=total)
            await _test_year(db, world, kind, of, goals, first, year)
            count += 1
    say(message=f"The years {FIRST_TEST} to {last} are tested")


async def _past(db: asyncpg.Connection, world: World, kind: str) -> Past:
    """The years that are shown one by one are asked about on the prices that the charts have."""
    table = await world.school(db, kind)
    if kind in study_goods.FACTS:
        return both(table, world.table(kind), np.datetime64(f"{SHOWN_SINCE}-01-01"))
    every = np.ones(len(table.day), bool)
    return Past(table, table, every, every)


async def _test_year(
    db: asyncpg.Connection,
    world: World,
    kind: str,
    of: Past,
    goals: list[Target],
    first: list[dict[str, np.ndarray]],
    year: int,
) -> None:
    table = of.table
    before, now = of_year(table, year)
    before &= of.older
    asked = of.counts[now]  # of the rows of this year
    now &= of.counts
    shown, rows = year >= SHOWN_SINCE, np.flatnonzero(now)
    skipped = len(table.day) - len(first[0]["why"])  # the rows before the shown years
    days, steps, found, usual = [], [], [], []
    for goal, said in zip(goals, first, strict=True):
        answers = {
            name: Answer(a.chance[asked], a.why[asked] if shown else None, a.low[asked],
                         a.high[asked])
            for name, a in trees_year(
                of.school, goal, year, said["told"], threads=THREADS, why=shown
            ).items()
        }  # fmt: skip
        why = said["why"][rows - skipped] if shown else None
        answers[LOGISTIC] = Answer(said["chance"][now], why, said["low"][now], said["high"][now])
        found.append(answers)
        usual.append(float(said["usual"][now][0]))
        move = goal.of(table)[now]
        for method, name in models.METHODS.items():
            key = (kind, goal.against, goal.ahead, method)
            days += [(*key, *r) for r in by_day(table.day[now], move, answers[name], usual[-1],
                                                rank=kind == "share")]  # fmt: skip
            steps += [(*key, year, *r) for r in by_chance(move, answers[name].chance)]
    async with db.transaction():
        version = await db.fetchval(
            "INSERT INTO study_versions (kind, live, number, learned_until, rows, facts, usual)"
            " VALUES ($1, false, $2, $3, $4, $5, $6) RETURNING id",
            *(kind, year, table.day[before].max().item(), int(before.sum())),
            *(models.columns(table.seen), usual),
        )
        key = ["kind", "against", "ahead", "method"]
        await db.copy_records_to_table(
            "study_test_days",
            records=days,
            columns=[
                *(*key, "day", "count", "hits", "usual_hits", "error", "usual_error"),
                *("inside", "spread"),
            ],
        )
        await db.copy_records_to_table(
            "study_test_chances",
            records=steps,
            columns=[*key, "year", "step", "count", "said", "came_true"],
        )
        if shown:
            keep = np.flatnonzero(~np.isnan(table.moves[rows, 0]))
            ids = await _save(db, world, kind, version, table, rows, found, keep=keep, live=False)
            await _save_results(db, world, kind, table, rows[keep], ids)


async def _save_results(
    db: asyncpg.Connection, world: World, kind: str, table: Table, rows: np.ndarray, ids: list[int]
) -> None:
    results = []
    for id, row in zip(ids, rows, strict=True):
        s = world.series[kind, table.symbols[table.symbol[row]]]
        at = int(np.searchsorted(s.day, table.day[row]))
        for column, ahead in enumerate(HORIZONS):
            move, other = table.moves[row, column], table.others[row, column]
            if not np.isnan(move):
                day = s.day[at + ahead].item()
                results.append((id, ahead, day, float(move), _number(other), False))
    await db.copy_records_to_table(
        "study_results",
        records=results,
        columns=["moment_id", "ahead", "day", "move", "other", "late"],
    )


def by_day(
    day: np.ndarray, move: np.ndarray, answer: Answer, usual: float, *, rank: bool
) -> list[tuple[Any, ...]]:
    """How each day went: the numbers of the table study_test_days, from its day on."""
    known = ~np.isnan(move)
    day, move = day[known], move[known]
    chance, low, high = answer.chance[known], answer.low[known], answer.high[known]
    up = move > 0
    result = []
    starts = np.flatnonzero(np.r_[True, day[1:] != day[:-1]]) if len(day) else []
    for a, b in zip(starts, [*starts[1:], len(day)], strict=True):
        part = slice(a, b)
        u, m, c = up[part], move[part], chance[part].astype(float)
        spread = None
        if rank and (size := (b - a) // FIFTH) >= 2:
            order = np.argsort(c, kind="stable")
            spread = float(m[order[-size:]].mean() - m[order[:size]].mean())
        inside = int(((m > low[part]) & (m < high[part])).sum())
        result.append(
            (
                *(day[a].item(), int(b - a)),
                *(int(((c > 0.5) == u).sum()), int(((usual > 0.5) == u).sum())),
                *(float(((c - u) ** 2).sum()), float(((usual - u) ** 2).sum())),
                *(inside, spread),
            )
        )
    return result


def by_chance(move: np.ndarray, chance: np.ndarray) -> list[tuple[int, int, float, int]]:
    known = ~np.isnan(move)
    up, chance = move[known] > 0, chance[known].astype(float)
    step = np.clip((chance * STEPS).astype(int), 0, STEPS - 1)
    return [
        (int(n), int((step == n).sum()), float(chance[step == n].mean()), int(up[step == n].sum()))
        for n in np.unique(step)
    ]


async def main(what: str, app_started: datetime) -> None:
    db = await connect_to(Config())
    await prepare(db)
    try:
        match what:
            case "learn":
                await learn(db)
            case "daily":
                await daily(db, app_started)
            case "renew":
                await renew(db)
            case "tests":
                await tests(db)
            case _:
                raise ValueError(what)
    finally:
        await db.close()


if __name__ == "__main__":
    low = psutil.BELOW_NORMAL_PRIORITY_CLASS if sys.platform == "win32" else 10
    psutil.Process().nice(low)
    asyncio.run(main(sys.argv[1], datetime.fromisoformat(sys.argv[2])))
