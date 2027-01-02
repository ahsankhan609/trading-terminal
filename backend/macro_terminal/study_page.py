"""What the Predictions page shows. It only reads, except for the user's own notes."""

from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal, get_args

import asyncpg
import numpy as np
from pydantic import BaseModel, Field

from . import charts
from . import study_words as words
from .study_backtest import judge, lead
from .study_facts import MIN_HISTORY
from .study_home import AMERICAN
from .study_learn import METHODS
from .study_markets import market_of
from .study_renewal import ENOUGH_DAYS as PROOF_DAYS
from .study_renewal import Proof

Kind = Literal["share", "index", "metals", "energy"]
Ahead = Annotated[int, Field(ge=1, le=3)]
Method = Annotated[int, Field(ge=1, le=3)]  # one of METHODS

RECENT = timedelta(days=12)  # a longer holiday than this does not exist
ENOUGH_DAYS = 60  # with results, before anybody can win
LUCK = 0.05
ROWS = 60  # of one page of the history
FEW_DAYS = 30  # a pattern of fewer is marked
NEAR = 0.03  # a similar prediction has nearly the same chance
BEFORE = timedelta(days=130)  # on the chart, before the prediction
SAME_PRICE = 0.05  # more between two sources is a split, or another thing


class Version(BaseModel):
    kind: Kind
    number: int
    learned_until: date
    learned_at: datetime
    rows: int


class Said(BaseModel):
    """What one model predicts for one goal."""

    ahead: int
    against: bool
    method: int
    chance: float
    low: float
    high: float


class Result(BaseModel):
    ahead: int
    day: date
    move: float
    other: float | None
    late: bool


class Row(BaseModel):
    id: int
    kind: Kind
    symbol: str
    name: str
    day: date
    made_at: datetime
    live: bool
    later: bool  # a missed day, predicted afterwards from what was known at its close
    close: float
    said: list[Said]
    results: list[Result]
    noted: bool
    after: float  # hours from the close until it was made
    borrowed: bool  # by the first models of the indices, which saw America and not the home country


def _row(found: asyncpg.Record) -> Row:
    closed = market_of(found["kind"], found["symbol"]).closing(found["day"])
    return Row(**found, after=(found["made_at"] - closed).total_seconds() / 3600)


class Missed(BaseModel):
    kind: Kind
    day: date
    reason: str
    symbols: list[str]


class Honest(BaseModel):
    """How often it came true in the tests when a model said such a chance."""

    kind: Kind
    against: bool
    ahead: int
    method: int
    step: int
    count: int
    came_true: float


class State(BaseModel):
    """What goes on in the background."""

    doing: str = ""
    problem: str = ""
    paused: bool = False
    next: datetime | None = None
    testing: str = ""


class Today(BaseModel):
    state: State = State()
    versions: list[Version]
    rows: list[Row]
    missed: list[Missed]
    too_new: list[str]
    honest: list[Honest]


_ROW = f"""
    SELECT m.id, s.kind, s.symbol, s.name, m.day, m.made_at, m.live, m.later, m.close,
        (SELECT jsonb_agg(jsonb_build_object('ahead', p.ahead, 'against', p.against,
            'method', p.method, 'chance', p.chance, 'low', p.low, 'high', p.high)
            ORDER BY p.against, p.ahead, p.method)
         FROM study_predictions p WHERE p.moment_id = m.id) AS said,
        (SELECT coalesce(jsonb_agg(jsonb_build_object('ahead', r.ahead, 'day', r.day,
            'move', r.move, 'other', r.other, 'late', r.late) ORDER BY r.ahead), '[]')
         FROM study_results r WHERE r.moment_id = m.id) AS results,
        EXISTS (SELECT FROM study_notes n WHERE n.moment_id = m.id) AS noted,
        s.kind = 'index' AND s.symbol NOT IN {AMERICAN} AND 'to_bank' <> ALL(v.facts) AS borrowed
    FROM study_moments m JOIN study_series s ON s.id = m.series_id
    JOIN study_versions v ON v.id = m.version_id"""  # noqa: S608 - only our own names


async def today(db: asyncpg.Pool) -> Today:
    """The newest prediction of each instrument."""
    versions = await db.fetch(
        "SELECT DISTINCT ON (kind) kind, number, learned_until, learned_at, rows"
        " FROM study_versions WHERE live AND used_at IS NOT NULL ORDER BY kind DESC, number DESC"
    )
    newest = (
        " WHERE m.id IN (SELECT DISTINCT ON (series_id) id FROM study_moments"
        "  WHERE live AND day > current_date - $1::interval ORDER BY series_id, day DESC)"
        " ORDER BY s.kind DESC, s.symbol"
    )
    rows = await db.fetch(_ROW + newest, RECENT)
    too_new = await db.fetch(
        "SELECT s.symbol FROM study_series s JOIN index_members i ON i.series_id = s.id"
        " AND i.gone IS NULL WHERE (SELECT count(*) FROM study_prices p"
        "  WHERE p.series_id = s.id AND p.source = 'yahoo') < $1 ORDER BY 1",
        MIN_HISTORY,
    )
    honest = await db.fetch(
        "SELECT kind, against, ahead, method, step, sum(count)::int AS count,"
        " sum(came_true)::float / sum(count) AS came_true FROM study_test_chances"
        " GROUP BY 1, 2, 3, 4, 5"
    )
    return Today(
        versions=[Version(**v) for v in versions],
        rows=[_row(r) for r in rows],
        missed=await _missed(db, "m.day > current_date - 12", newest=True),
        too_new=[r["symbol"] for r in too_new],
        honest=[Honest(**h) for h in honest],
    )


async def _missed(db: asyncpg.Pool, where: str, *values: Any, newest: bool = False) -> list[Missed]:
    """`newest` leaves out those that have a later prediction."""
    later = (
        " AND NOT EXISTS (SELECT FROM study_moments n WHERE n.live"
        "  AND n.series_id = m.series_id AND n.day > m.day)"
        if newest
        else ""
    )
    rows = await db.fetch(
        "SELECT s.kind, m.day, m.reason, array_agg(s.symbol ORDER BY s.symbol) AS symbols"  # noqa: S608
        f" FROM study_missed m JOIN study_series s ON s.id = m.series_id WHERE {where}{later}"
        " GROUP BY 1, 2, 3 ORDER BY 2 DESC, 1 DESC LIMIT 200",
        *values,
    )
    return [Missed(**r) for r in rows]


# ---------------------------------------------------------------------- history
class Filters(BaseModel):
    ahead: Ahead = 1
    against: bool = False
    method: Method = 2
    kind: Kind | None = None
    symbol: Annotated[str, Field(max_length=40)] = ""
    came: Literal["", "right", "wrong", "open"] = ""  # for `method`
    since: date | None = None
    until: date | None = None
    tests: bool = False
    skip: Annotated[int, Field(ge=0, le=10**9)] = 0


class History(BaseModel):
    count: int
    rows: list[Row]
    missed: list[Missed]


async def history(db: asyncpg.Pool, f: Filters) -> History:
    """One row for each instrument and day, newest first."""
    values: list[Any] = []

    def take(value: Any) -> str:
        values.append(value)
        return f"${len(values)}"

    where = ["TRUE"] if f.tests else ["m.live"]
    either: list[str] = []  # what a missed day also has
    if f.kind or f.against:
        either.append(f"s.kind = {take(f.kind or 'share')}")
    if f.symbol:
        either.append(f"upper(s.symbol) = upper({take(f.symbol)})")
    if f.since:
        either.append(f"m.day >= {take(f.since)}")
    if f.until:
        either.append(f"m.day <= {take(f.until)}")
    missed = [] if f.came or f.skip else await _missed(db, " AND ".join(["TRUE", *either]), *values)
    result = (
        "SELECT FROM study_results r JOIN study_predictions p USING (moment_id, ahead)"
        f" WHERE r.moment_id = m.id AND r.ahead = {take(f.ahead)} AND p.method = {take(f.method)}"
        f" AND p.against = {take(f.against)}"
    )
    move = "(CASE WHEN p.against THEN r.move - r.other ELSE r.move END)"
    if f.came == "open":
        where.append(f"NOT EXISTS ({result})")
    elif f.came:
        same = "=" if f.came == "right" else "<>"
        where.append(f"EXISTS ({result} AND (p.chance > 0.5) {same} ({move} > 0))")
    else:
        where.append(f"EXISTS ({result}) IS NOT NULL")  # uses the same values
    condition = " WHERE " + " AND ".join(where + either)
    count = await db.fetchval(
        "SELECT count(*) FROM study_moments m JOIN study_series s ON s.id = m.series_id"  # noqa: S608
        + condition,
        *values,
    )
    rows = await db.fetch(
        f"{_ROW}{condition} ORDER BY m.day DESC, s.kind DESC, s.symbol, m.id"
        f" LIMIT {ROWS} OFFSET {f.skip}",
        *values,
    )
    return History(count=count, rows=[_row(r) for r in rows], missed=missed)


# ---------------------------------------------------------------------- new models
class Renewed(BaseModel):
    """New models that are compared with those in use."""

    kind: Kind
    number: int
    learned_until: date
    learned_at: datetime
    proof: Proof
    enough_days: int = PROOF_DAYS
    passed: bool


async def renewed(db: asyncpg.Pool) -> list[Renewed]:
    rows = await db.fetch(
        "SELECT DISTINCT ON (kind) kind, number, learned_until, learned_at, proof"
        " FROM study_versions v WHERE live AND used_at IS NULL AND refused_at IS NULL"
        " AND number > (SELECT max(number) FROM study_versions u WHERE u.kind = v.kind"
        "  AND u.live AND u.used_at IS NOT NULL) ORDER BY kind DESC, number DESC"
    )
    result = []
    for r in rows:
        proof = Proof(**r["proof"] or {"days": 0})
        result.append(Renewed(**dict(r) | {"proof": proof}, passed=proof.passed))
    return result


async def decide(db: asyncpg.Pool, kind: Kind, number: int, *, use: bool) -> bool:
    """Use the new models from the next close on, or never. False when there are no such ones, or
    they have not proved themselves."""
    found = next((r for r in await renewed(db) if (r.kind, r.number) == (kind, number)), None)
    if found is None or (use and not found.passed):
        return False
    column = "used_at" if use else "refused_at"
    done = await db.execute(
        f"UPDATE study_versions SET {column} = now() WHERE kind = $1 AND live AND number = $2"  # noqa: S608
        " AND used_at IS NULL AND refused_at IS NULL",
        *(kind, number),
    )
    return done == "UPDATE 1"


# ---------------------------------------------------------------------- contest
class Score(BaseModel):
    method: int
    rows: int
    days: int
    right: float
    usual_right: float
    lead: float  # in being right, a mean of the days
    luck: float  # how likely chance alone gives such a lead
    error: float  # the mean squared error of the chances
    usual_error: float
    inside: float
    spread: float | None


class YearScore(BaseModel):
    year: int
    method: int
    rows: int
    days: int
    right: float
    usual_right: float
    inside: float
    spread: float | None


class Contest(BaseModel):
    scores: list[Score]
    days: int
    later: int  # of the predictions, made for a missed day afterwards
    enough_days: int = ENOUGH_DAYS
    winner: int | None  # a method. 0: the usual direction
    since: date | None
    years: list[YearScore]


async def _results(
    db: asyncpg.Pool, kind: Kind, ahead: int, against: bool, *, live: bool, more: str = ""
) -> dict[str, np.ndarray]:
    """Every moment with a result: its day, the move, and what each model said."""
    place = (4 if against else 1) + ahead - 1
    rows = await db.fetch(
        "SELECT s.symbol, m.day, m.later, r.move - CASE WHEN $3 THEN r.other ELSE 0 END AS move,"  # noqa: S608
        " v.usual[$5] AS usual, a.chance AS c1, b.chance AS c2, c.chance AS c3,"
        " a.low AS l1, b.low AS l2, c.low AS l3, a.high AS h1, b.high AS h2, c.high AS h3"
        f"{more} FROM study_moments m JOIN study_series s ON s.id = m.series_id"
        " JOIN study_versions v ON v.id = m.version_id"
        " JOIN study_results r ON r.moment_id = m.id AND r.ahead = $2"
        + "".join(
            f" JOIN study_predictions {name} ON {name}.moment_id = m.id AND {name}.ahead = $2"
            f" AND {name}.against = $3 AND {name}.method = {method}"
            for name, method in zip("abc", METHODS, strict=True)
        )
        + " WHERE s.kind = $1 AND m.live = $4 AND NOT r.late"
        # Models with other facts are other models: each has to prove itself.
        " AND v.facts = (SELECT facts FROM study_versions WHERE kind = $1 AND used_at IS NOT NULL"
        "  ORDER BY number DESC LIMIT 1)"
        " AND r.move - CASE WHEN $3 THEN r.other ELSE 0 END IS NOT NULL ORDER BY m.day",
        *(kind, ahead, against, live, place),
    )
    if not rows:
        return {}
    columns = dict(zip(rows[0].keys(), zip(*(r.values() for r in rows), strict=True), strict=True))
    kinds: dict[str, Any] = {"day": "datetime64[D]", "symbol": object}
    return {k: np.array(v, dtype=kinds.get(k, float)) for k, v in columns.items()}


async def contest(db: asyncpg.Pool, kind: Kind, ahead: int, against: bool) -> Contest:
    """Only live predictions count, also those of missed days that were made later: these models had
    not learned from their results, and saw only what was known at the close. The years of the
    tests stand beside them."""
    found = await _results(db, kind, ahead, against, live=True)
    years = await db.fetch(
        "SELECT extract(year FROM day)::int AS year, method, sum(count)::int AS rows,"
        " count(*)::int AS days, sum(hits)::float / sum(count) AS right,"
        " sum(usual_hits)::float / sum(count) AS usual_right,"
        " sum(inside)::float / sum(count) AS inside, avg(spread)::float AS spread"
        " FROM study_test_days WHERE kind = $1 AND ahead = $2 AND against = $3"
        " GROUP BY 1, 2 ORDER BY 1 DESC, 2",
        *(kind, ahead, against),
    )
    scores: list[Score] = []
    winner = None
    days = len(np.unique(found["day"])) if found else 0
    if found:
        scores = [_score(found, method, rank=kind == "share") for method in METHODS]
        winner = _winner(found) if days >= ENOUGH_DAYS else None
    return Contest(
        scores=scores,
        days=days,
        later=int(found["later"].sum()) if found else 0,
        winner=winner,
        since=found["day"][0].item() if found else None,
        years=[YearScore(**y) for y in years],
    )


def _score(found: dict[str, np.ndarray], method: int, *, rank: bool) -> Score:
    day, move, usual = found["day"], found["move"], found["usual"]
    chance, low, high = (found[f"{k}{method}"] for k in "clh")
    said = judge(day, move, chance, usual)
    up = move > 0
    return Score(
        method=method,
        rows=len(day),
        days=len(np.unique(day)),
        right=said["right"],
        usual_right=said["usual_right"],
        lead=said["more_right"],
        luck=said["luck"],
        error=float(((chance - up) ** 2).mean()),
        usual_error=float(((usual - up) ** 2).mean()),
        inside=float(((move > low) & (move < high)).mean()),
        spread=_spread(day, move, chance) if rank else None,
    )


def _spread(day: np.ndarray, move: np.ndarray, chance: np.ndarray) -> float | None:
    """The best fifth of each day less the worst, in the order of the model."""
    found = []
    for part in _parts(day):
        size = (part.stop - part.start) // 5
        if size >= 2:
            order = np.argsort(chance[part], kind="stable")
            moves = move[part][order]
            found.append(moves[-size:].mean() - moves[:size].mean())
    return float(np.mean(found)) if found else None


def _parts(day: np.ndarray) -> Iterable[slice]:
    starts = np.flatnonzero(np.r_[True, day[1:] != day[:-1]])
    return [slice(a, b) for a, b in zip(starts, [*starts[1:], len(day)], strict=True)]


def _winner(found: dict[str, np.ndarray]) -> int | None:
    """The one whose chances were better than those of every other, by more than luck explains."""
    up = found["move"] > 0
    errors = {0: (found["usual"] - up) ** 2} | {m: (found[f"c{m}"] - up) ** 2 for m in METHODS}
    best = min(errors, key=lambda m: errors[m].mean())
    for other, error in errors.items():
        if other != best:
            ahead, luck = lead(found["day"], error - errors[best])
            if ahead <= 0 or luck >= LUCK:
                return None
    return best


# ---------------------------------------------------------------------- patterns
class Part(BaseModel):
    name: str
    rows: int
    days: int
    right: float
    usual_right: float
    said: float  # the average chance of the direction that was predicted
    few: bool


class Pattern(BaseModel):
    id: str
    parts: list[Part]


class Patterns(BaseModel):
    rows: int
    days: int
    patterns: list[Pattern]


type Groups = tuple[np.ndarray, list[str]]  # the place of each row in the names. -1: in none


def _bands(values: np.ndarray, edges: list[float], names: list[str]) -> Groups:
    return np.where(np.isnan(values), -1, np.digitize(values, edges)), names


def _groups(
    found: dict[str, np.ndarray], kind: Kind, method: int, against: bool
) -> dict[str, Groups]:
    chance = found[f"c{method}"]
    side = chance > 0.5
    agree = sum((found[f"c{m}"] > 0.5) == side for m in METHODS)
    event = np.fmin.reduce([found[f"to_{name}"] for name in ("fed", "bank", "jobs", "inflation")])
    fear = "Fear index" if kind == "index" else "VIX"
    symbols, place = np.unique(found["symbol"].astype(str), return_inverse=True)
    sides = ["Said worse", "Said better"] if against else ["Said down", "Said up"]
    return {
        "chance": _bands(
            np.maximum(chance, 1 - chance),
            [0.525, 0.55, 0.6, 0.65],
            ["50 to 52.5%", "52.5 to 55%", "55 to 60%", "60 to 65%", "More than 65%"],
        ),
        "agree": (agree - 1, ["Alone", "One other agrees", "All three agree"]),
        "side": (side.astype(int), sides),
        "size": _bands(
            np.exp(found["size"]) * 100,
            [1, 2, 3],
            ["Less than 1% a day", "1 to 2% a day", "2 to 3% a day", "More than 3% a day"],
        ),
        "fear": _bands(
            np.exp(found["fear"]),
            [15, 20, 30],
            [f"{fear} below 15", f"{fear} 15 to 20", f"{fear} 20 to 30", f"{fear} above 30"],
        ),
        "event": _bands(event, [1.5, 5.5], ["Today or tomorrow", "In 2 to 5 days", "Later"]),
        "earnings": _bands(
            found["earnings"], [3.5, 10.5], ["In up to 3 days", "In 4 to 10 days", "Later"]
        ),
        "symbol": (place, symbols.tolist()),
    }


async def patterns(
    db: asyncpg.Pool, kind: Kind, ahead: int, against: bool, method: int, *, tests: bool
) -> Patterns:
    """When a model is right more often. The groups were chosen before looking at any result."""
    wanted = ("size", "fear", "to_fed", "to_bank", "to_jobs", "to_inflation")
    more = "".join(f", m.seen[array_position(v.facts, '{n}')] AS {n}" for n in wanted)
    more += ", ((m.more ->> 'earnings')::date - m.day)::float AS earnings"
    found = await _results(db, kind, ahead, against, live=not tests, more=more)
    if not found:
        return Patterns(rows=0, days=0, patterns=[])
    chance, up = found[f"c{method}"], found["move"] > 0
    right, plain = (chance > 0.5) == up, (found["usual"] > 0.5) == up
    sure = np.maximum(chance, 1 - chance)
    result = []
    for id, (place, names) in _groups(found, kind, method, against).items():
        parts = []
        for n, name in enumerate(names):
            use = place == n
            if not use.any():
                continue
            days = len(np.unique(found["day"][use]))
            parts.append(
                Part(
                    name=name,
                    rows=int(use.sum()),
                    days=days,
                    right=float(right[use].mean()),
                    usual_right=float(plain[use].mean()),
                    said=float(sure[use].mean()),
                    few=days < FEW_DAYS,
                )
            )
        if parts:
            result.append(Pattern(id=id, parts=parts))
    return Patterns(rows=len(up), days=len(np.unique(found["day"])), patterns=result)


# ---------------------------------------------------------------------- on a chart
class Call(BaseModel):
    """What the models said at the end of one day."""

    id: int
    day: date
    at: datetime  # the close that it starts from
    live: bool
    chances: list[float]  # to rise, one of each model, in the order of METHODS
    move: float | None  # what came, as a logarithm
    late: bool
    later: bool


class TestScore(BaseModel):
    """How often a model found the direction in all tests of such instruments."""

    method: int
    right: float
    usual_right: float
    since: int  # the first year
    until: int


class Calls(BaseModel):
    kind: Kind | None  # none: nothing is predicted for this instrument
    calls: list[Call]
    scores: list[TestScore]


async def calls(db: asyncpg.Pool, symbol: str, ahead: int) -> Calls:
    """Up or down for the candles of one instrument, the oldest first."""
    # The broker offers some shares also around the clock, with "-24" behind their name.
    series = await db.fetchrow(
        "SELECT s.id, s.kind, s.symbol FROM study_series s JOIN instruments i"
        " ON regexp_replace(s.broker_symbol, '-24$', '')"
        " = regexp_replace(i.broker_symbol, '-24$', '')"
        " WHERE i.symbol = $1 AND s.kind = ANY($2::text[])",
        *(symbol, list(get_args(Kind))),
    )
    if series is None:
        return Calls(kind=None, calls=[], scores=[])
    kind, market = series["kind"], market_of(series["kind"], series["symbol"])
    rows = await db.fetch(
        "SELECT DISTINCT ON (m.day) m.id, m.day, m.live, m.later, r.move,"
        " coalesce(r.late, false) AS late,"
        " (SELECT array_agg(p.chance ORDER BY p.method) FROM study_predictions p"
        "  WHERE p.moment_id = m.id AND p.ahead = $2 AND NOT p.against) AS chances"
        " FROM study_moments m LEFT JOIN study_results r ON r.moment_id = m.id AND r.ahead = $2"
        " WHERE m.series_id = $1 ORDER BY m.day, m.live DESC",  # a live one counts more than a test
        *(series["id"], ahead),
    )
    scores = await db.fetch(
        "SELECT method, sum(hits)::float / sum(count) AS right,"
        " sum(usual_hits)::float / sum(count) AS usual_right,"
        " extract(year FROM min(day))::int AS since, extract(year FROM max(day))::int AS until"
        " FROM study_test_days WHERE kind = $1 AND ahead = $2 AND NOT against"
        " GROUP BY method ORDER BY method",
        *(kind, ahead),
    )
    return Calls(
        kind=kind,
        calls=[Call(**r, at=market.closing(r["day"])) for r in rows],
        scores=[TestScore(**s) for s in scores],
    )


# ---------------------------------------------------------------------- one prediction
class Reason(BaseModel):
    label: words.Words
    value: words.Words | None
    points: float  # what it added to the chance, roughly, in points of 100


class Why(BaseModel):
    ahead: int
    against: bool
    method: int
    reasons: list[Reason]


class Opened(BaseModel):
    row: Row
    version: Version
    usual: list[float]  # for up or down in 1, 2, 3 days, and then against the index
    why: list[Why]
    facts: list[words.Fact]
    groups: dict[str, words.Words]
    more: dict[str, Any]
    note: str


def _points(weight: float) -> float:
    """The odds in points: near a chance of 50 %, a quarter of it."""
    return round(weight * 25, 2)


async def opened(db: asyncpg.Pool, id: int) -> Opened | None:
    row = await db.fetchrow(_ROW + " WHERE m.id = $1", id)
    if row is None:
        return None
    moment = await db.fetchrow(
        "SELECT m.series_id, m.seen, m.more, v.kind, v.number, v.learned_until, v.learned_at,"
        " v.rows, v.facts, v.usual, coalesce(n.note, '') AS note FROM study_moments m"
        " JOIN study_versions v ON v.id = m.version_id"
        " LEFT JOIN study_notes n ON n.moment_id = m.id WHERE m.id = $1",
        id,
    )
    why = await db.fetch(
        "SELECT ahead, against, method, reasons, weights FROM study_predictions"
        " WHERE moment_id = $1 ORDER BY against, ahead, method",
        id,
    )
    names = moment["facts"]
    seen = words.Seen(names, moment["seen"], row["symbol"])
    return Opened(
        row=_row(row),
        version=Version(**{k: moment[k] for k in Version.model_fields}),
        usual=moment["usual"],
        why=[
            Why(
                **{k: w[k] for k in ("ahead", "against", "method")},
                reasons=[
                    Reason(
                        label=seen.label(names[r]),
                        value=seen.value(names[r]),
                        points=_points(weight),
                    )
                    for r, weight in zip(w["reasons"], w["weights"], strict=True)
                ],
            )
            for w in why
        ],
        facts=seen.facts(),
        groups=seen.groups,
        more=moment["more"],
        note=moment["note"],
    )


# ---------------------------------------------------------------------- its chart
class Bar(BaseModel):
    day: date
    open: float
    high: float
    low: float
    close: float


class Step(BaseModel):
    """What one model said at the end of one day, and what came."""

    id: int
    day: date
    live: bool
    close: float
    said: list[Said]  # up or down, for 1, 2 and 3 days
    results: list[Result]


class Path(BaseModel):
    symbol: str | None  # in the watchlist, when the candles are the broker's: they have live prices
    bars: list[Bar]  # of one source, the oldest first
    trail: list[Step]  # one for each day, the oldest first


async def path(db: asyncpg.Pool, id: int, method: int) -> Path | None:
    """The candles from before a prediction until now, with all predictions of these days."""
    asked = await db.fetchrow(
        "SELECT m.series_id, m.day, m.close, s.broker_symbol FROM study_moments m"
        " JOIN study_series s ON s.id = m.series_id WHERE m.id = $1",
        id,
    )
    if asked is None:
        return None
    since = asked["day"] - BEFORE
    symbol, bars = await _brokers_bars(db, asked, since)
    if symbol is None:
        rows = await db.fetch(
            "SELECT day, open, high, low, close FROM study_prices"
            " WHERE series_id = $1 AND source = 'yahoo' AND day >= $2 ORDER BY day",
            *(asked["series_id"], since),
        )
        bars = [Bar(**r) for r in rows]
    trail = await db.fetch(
        "SELECT DISTINCT ON (m.day) m.id, m.day, m.live, m.close,"
        " (SELECT coalesce(jsonb_agg(jsonb_build_object('ahead', p.ahead, 'against', p.against,"
        "   'method', p.method, 'chance', p.chance, 'low', p.low, 'high', p.high)"
        "   ORDER BY p.ahead), '[]') FROM study_predictions p"
        "  WHERE p.moment_id = m.id AND p.method = $3 AND NOT p.against) AS said,"
        " (SELECT coalesce(jsonb_agg(jsonb_build_object('ahead', r.ahead, 'day', r.day,"
        "   'move', r.move, 'other', r.other, 'late', r.late) ORDER BY r.ahead), '[]')"
        "  FROM study_results r WHERE r.moment_id = m.id) AS results"
        " FROM study_moments m WHERE m.series_id = $1 AND m.day >= $2"
        # The one that is open, or a live one before a test.
        " ORDER BY m.day, m.id = $4 DESC, m.live DESC",
        *(asked["series_id"], since, method, id),
    )
    return Path(symbol=symbol, bars=bars, trail=[Step(**t) for t in trail])


async def _brokers_bars(
    db: asyncpg.Pool, asked: asyncpg.Record, since: date
) -> tuple[str | None, list[Bar]]:
    """Daily candles of the broker, if it sends live prices for this instrument."""
    instrument = await db.fetchrow(
        "SELECT * FROM instruments WHERE in_watchlist AND feed = 'icmarkets'"
        " AND regexp_replace(broker_symbol, '-24$', '') = regexp_replace($1, '-24$', '')"
        " ORDER BY broker_symbol = $1 DESC LIMIT 1",
        asked["broker_symbol"],
    )
    if instrument is None:
        return None, []
    days = (datetime.now(UTC).date() - since).days + 1
    page = await charts.page(db, instrument, "1d", None, days)
    start = page.older[0].until if page.older else 0  # sources are never mixed
    bars = [
        # The day opens on the evening before in UTC, so the middle of it has the right date.
        Bar(
            day=datetime.fromtimestamp(b.time + 43200, UTC).date(),
            **{k: getattr(b, k) for k in ("open", "high", "low", "close")},
        )
        for b in page.bars
        if b.time >= start
    ]
    bars = [b for b in bars if b.day >= since]
    close = next((b.close for b in bars if b.day == asked["day"]), None)
    if close is None or abs(close / asked["close"] - 1) > SAME_PRICE:
        return None, []
    return instrument["symbol"], bars


# ---------------------------------------------------------------------- others like it
class Similar(BaseModel):
    """Earlier predictions with nearly the same chance, and how they ended."""

    of: Literal["instrument", "all"]
    rows: int
    days: int
    live: int
    right: float | None
    move: float | None  # the average, as a logarithm


async def similar(
    db: asyncpg.Pool, id: int, ahead: int, against: bool, method: int
) -> list[Similar]:
    """Only those whose result was known on the day of this one."""
    rows = await db.fetch(
        "WITH this AS (SELECT m.series_id, m.day, s.kind, p.chance FROM study_moments m"
        "  JOIN study_series s ON s.id = m.series_id JOIN study_predictions p ON p.moment_id = m.id"
        "  WHERE m.id = $1 AND p.ahead = $2 AND p.against = $3 AND p.method = $4)"
        " SELECT m.series_id = t.series_id AS same, m.day, m.live,"
        "  r.move - CASE WHEN $3 THEN r.other ELSE 0 END AS move, t.chance > 0.5 AS up"
        " FROM this t JOIN study_series s ON s.kind = t.kind"
        " JOIN study_moments m ON m.series_id = s.id AND m.day < t.day"
        " JOIN study_results r ON r.moment_id = m.id AND r.ahead = $2 AND r.day <= t.day"
        "  AND NOT r.late"
        " JOIN study_predictions p ON p.moment_id = m.id AND p.ahead = $2 AND p.against = $3"
        "  AND p.method = $4 AND abs(p.chance - t.chance) <= $5"
        "  AND (p.chance > 0.5) = (t.chance > 0.5)",
        *(id, ahead, against, method, NEAR),
    )
    rows = [r for r in rows if r["move"] is not None]
    kinds: list[tuple[Literal["instrument", "all"], Callable[[asyncpg.Record], bool]]] = [
        ("instrument", lambda r: r["same"]),
        ("all", lambda _: True),
    ]
    result = []
    for of, use in kinds:
        part = [r for r in rows if use(r)]
        right = [(r["move"] > 0) == r["up"] for r in part]
        result.append(
            Similar(
                of=of,
                rows=len(part),
                days=len({r["day"] for r in part}),
                live=sum(r["live"] for r in part),
                right=sum(right) / len(part) if part else None,
                move=sum(r["move"] for r in part) / len(part) if part else None,
            )
        )
    return result


async def save_note(db: asyncpg.Pool, id: int, note: str) -> bool:
    """An empty note is removed. The prediction itself never changes."""
    if not await db.fetchval("SELECT EXISTS (SELECT FROM study_moments WHERE id = $1)", id):
        return False
    if note.strip():
        await db.execute(
            "INSERT INTO study_notes (moment_id, note) VALUES ($1, $2) ON CONFLICT (moment_id)"
            " DO UPDATE SET note = $2, changed_at = now()",
            *(id, note.strip()),
        )
    else:
        await db.execute("DELETE FROM study_notes WHERE moment_id = $1", id)
    return True
