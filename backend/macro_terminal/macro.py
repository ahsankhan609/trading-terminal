"""The key figures, the countries and the positions of big traders, for the Macro screen."""

from bisect import bisect_right
from collections import defaultdict
from datetime import date, datetime, timedelta

import asyncpg
from pydantic import BaseModel

from .figures_list import BY_ID, FIGURES, MARKETS, Figure, Market

Points = list[tuple[date, float]]  # oldest first

RANKED = timedelta(days=5 * 365)
SPARK = timedelta(days=2 * 365)
SPARK_POINTS = 80
WEEK = timedelta(days=7)
EXTREME = 3 * 365  # days over which the positions of traders are compared
FULL = 100  # reports, or "the last three years" would promise too much
NEAR = timedelta(days=10)  # a report from longer before that is not "a week ago"

# Whose positions are followed most: they trade for profit, not to protect a business.
BIG = ("managed", "asset", "leveraged")

RATES = {
    "USD": "Fed Interest Rate Decision",
    "EUR": "ECB Deposit Facility Rate Decision",
    "GBP": "BoE Interest Rate Decision",
    "JPY": "BoJ Interest Rate Decision",
    "CHF": "SNB Interest Rate Decision",
    "CAD": "BoC Interest Rate Decision",
    "AUD": "RBA Interest Rate Decision",
    "NZD": "RBNZ Interest Rate Decision",
    "CNY": "Loan Prime Rate",
}
CURRENCIES = list(RATES)
FACTORY = {  # names at Forex Factory, of monthly figures only
    "1-y Loan Prime Rate": "Loan Prime Rate",
    "Unemployment Rate": "Unemployment Rate",
}
COMPARED = {
    "inflation": "CPI y/y",
    "core": "Core CPI y/y",
    "unemployment": "Unemployment Rate",
    "growth": "GDP y/y",
}


class Summary(BaseModel):
    id: str
    name: str
    group: str
    unit: str
    digits: int
    english: str
    urdu: str
    mark: float | None  # a line worth showing, such as the goal of the Fed
    daily: bool
    value: float | None = None
    day: date | None = None  # what the value is about
    released: date | None = None
    before: float | None = None  # the value before this one
    week: float | None = None  # the change in a week, month and year
    month: float | None = None
    year: float | None = None
    rank: float | None = None  # how many values of the last five years were lower, 0 to 1
    spark: list[float] = []


class FigureDetails(BaseModel):
    figure: Summary
    points: Points
    recessions: list[tuple[date, date]]


class Fact(BaseModel):
    value: float
    day: date
    before: float | None  # the last one that was different
    since: date  # when it changed to this value


class Country(BaseModel):
    currency: str
    rate: Fact | None
    inflation: Fact | None
    core: Fact | None
    unemployment: Fact | None
    growth: Fact | None
    real: float | None  # the rate less inflation
    next_decision: datetime | None


class Side(BaseModel):
    who: str
    long: float
    short: float
    net: float
    week: float | None


class Position(BaseModel):
    code: str
    name: str
    symbol: str
    against: bool
    financial: bool
    day: date
    open_interest: float
    net: float  # of the big traders, in contracts
    share: float  # of all open contracts, -1 to 1
    week: float | None  # the change of `net`
    rank: float | None  # among the last three years, 0 to 1
    sides: list[Side]


class Habit(BaseModel):
    """How often the price of a market went the way of one group, over three years."""

    who: str
    same_week: tuple[int, int]  # so many weeks, of so many
    same_week_is_luck: bool
    week_after: tuple[int, int]  # the week after the report was published
    week_after_is_luck: bool


class Shown(BaseModel):
    position: Position
    habits: list[Habit] = []
    past: list[tuple[date, float, float]]  # net and open interest, oldest first


def changed(points: Points, show: str) -> Points:
    """The change to the year before in percent, or to the value before."""
    if show == "level":
        return points
    if show == "change":
        return [(d, v - points[n][1]) for n, (d, v) in enumerate(points[1:])]
    by_day = dict(points)
    found = []
    for day, value in points:
        before = by_day.get(day.replace(year=day.year - 1)) if day.day < 29 else None
        if before:
            found.append((day, (value / before - 1) * 100))
    return found


def value_on(points: Points, day: date) -> float | None:
    n = bisect_right(points, day, key=lambda p: p[0])
    return points[n - 1][1] if n else None


def rank_of(values: list[float], value: float) -> float:
    """0 when all others are higher, 1 when all are lower."""
    others = len(values) - 1
    if others < 1:
        return 0.5
    lower = sum(v < value for v in values)
    equal = sum(v == value for v in values) - 1
    return (lower + max(0, equal) / 2) / others


async def stored(db: asyncpg.Pool, code: str) -> tuple[Points, date | None]:
    """The newest version of each value, and when the last one became known."""
    rows = await db.fetch(
        "SELECT DISTINCT ON (o.obs_date) o.obs_date, o.value, o.released_on AS known"
        " FROM macro_observations o"
        " JOIN macro_series s ON s.id = o.series_id WHERE s.code = $1"
        " ORDER BY o.obs_date, o.released_on DESC",
        code,
    )
    points = [(r["obs_date"], r["value"]) for r in rows if r["value"] is not None]
    return points, rows[-1]["known"] if rows else None


async def points_of(db: asyncpg.Pool, figure: Figure) -> tuple[Points, date | None]:
    if figure.provider == "own":
        return await _liquidity(db)
    points, released = await stored(db, figure.id)
    scaled = [(d, v * figure.scale) for d, v in points]
    return changed(scaled, figure.show), released


async def _liquidity(db: asyncpg.Pool) -> tuple[Points, date | None]:
    """Trillions of dollars, on the days of the Fed's weekly report."""
    parts = [await points_of(db, BY_ID[code]) for code in ("WALCL", "WTREGEN", "RRPONTSYD")]
    (assets, released), (treasury, _), (parked, _) = parts
    found = []
    for day, value in assets:
        account, repo = value_on(treasury, day), value_on(parked, day)
        # Reverse repo was no regular tool before 2013, and its figures have holes.
        if account is not None and repo is not None and day.year >= 2013:
            found.append((day, value - account - repo))
    return found, released


def _thin(values: list[float]) -> list[float]:
    if len(values) <= SPARK_POINTS:
        return values
    step = (len(values) - 1) / (SPARK_POINTS - 1)
    return [values[round(n * step)] for n in range(SPARK_POINTS)]


def summary(figure: Figure, points: Points, released: date | None) -> Summary:
    found = Summary(
        **{k: getattr(figure, k) for k in ("id", "name", "group", "unit", "digits")},
        english=figure.english,
        urdu=figure.urdu,
        mark=figure.mark,
        daily=len(points) > 30 and (points[-1][0] - points[-30][0]).days < 60,
    )
    if not points:
        return found
    day, value = points[-1]

    def since(days: int) -> float | None:
        before = value_on(points, day - timedelta(days=days))
        return None if before is None else value - before

    found.value, found.day, found.released = value, day, released
    found.before = points[-2][1] if len(points) > 1 else None
    found.week = since(7) if (day - points[max(0, len(points) - 3)][0]).days < 25 else None
    found.month, found.year = since(30), since(365)
    found.rank = rank_of([v for d, v in points if d > day - RANKED], value)
    found.spark = _thin([v for d, v in points if d > day - SPARK])
    return found


async def figures(db: asyncpg.Pool) -> list[Summary]:
    return [summary(f, *await points_of(db, f)) for f in FIGURES]


async def figure(db: asyncpg.Pool, id: str) -> FigureDetails | None:
    if (wanted := BY_ID.get(id)) is None:
        return None
    points, released = await points_of(db, wanted)
    recessions = []
    months, _ = await stored(db, "USREC")
    for n, (day, value) in enumerate(months):
        if value and (n == 0 or not months[n - 1][1]):
            recessions.append((day, day))
        elif value:
            recessions[-1] = (recessions[-1][0], day)
    return FigureDetails(
        figure=summary(wanted, points, released), points=points, recessions=recessions
    )


async def countries(db: asyncpg.Pool) -> list[Country]:
    """The same figures of all nine currencies side by side, from the calendar."""
    rows = await db.fetch(
        "SELECT e.currency, e.name, v.event_time, coalesce(v.actual, f.actual) AS actual"
        " FROM calendar_events e JOIN calendar_values v ON v.event_id = e.id"
        " LEFT JOIN calendar_fills f ON f.value_id = v.id"
        " WHERE e.name = ANY($1) AND e.currency = ANY($2) AND v.gone_at IS NULL"
        # The euro has the figures of its countries too.
        " AND (e.currency <> 'EUR' OR e.country = 'EU')"
        " AND v.event_time > now() - interval '3 years' ORDER BY v.event_time",
        [*RATES.values(), *COMPARED.values()],
        CURRENCIES,
    )
    values: dict[tuple[str, str], Points] = defaultdict(list)
    coming: dict[str, datetime] = {}
    for currency, name, at, actual in rows:
        if actual is not None:
            values[currency, name].append((at.date(), actual))
        elif name == RATES.get(currency) and at.timestamp() > datetime.now().timestamp():
            coming.setdefault(currency, at)

    def fact(currency: str, name: str | None) -> Fact | None:
        found = values.get((currency, name or ""))
        if not found:
            return None
        day, value = found[-1]
        since, before = day, None
        for at, other in reversed(found[:-1]):
            if other != value:
                before = other
                break
            since = at
        return Fact(value=value, day=day, before=before, since=since)

    # China's own rate is not in MetaTrader's calendar, and it leaves some results empty. The one
    # before stands beside the next release at Forex Factory.
    for title, name in FACTORY.items():
        rows = await db.fetch(
            "SELECT currency, event_time, previous FROM econ_events"
            " WHERE title = $1 AND currency = ANY($2) AND gone_at IS NULL"
            " AND previous ~ '^-?[0-9.]+%$' ORDER BY event_time",
            title,
            CURRENCIES,
        )
        for currency, at, previous in rows:
            known = values[currency, name]
            month_before = (at - timedelta(days=30)).date()
            if not known or known[-1][0] < month_before - timedelta(days=5):
                known.append((month_before, float(previous.rstrip("%"))))

    # The US tells its growth only against the quarter before.
    growth, _ = await stored(db, "A191RO1Q156NBEA")
    values["USD", COMPARED["growth"]] = growth[-8:]

    listed = []
    for currency in CURRENCIES:
        rate = fact(currency, RATES.get(currency))
        facts = {key: fact(currency, name) for key, name in COMPARED.items()}
        inflation = facts["inflation"]
        listed.append(
            Country(
                currency=currency,
                rate=rate,
                **facts,
                real=rate.value - inflation.value if rate and inflation else None,
                next_decision=coming.get(currency),
            )
        )
    return listed


def _position(market: Market, past: list[asyncpg.Record]) -> Position:
    """`past` has all reports of one market, oldest first."""
    last = past[-1]
    day = last["report_date"]
    # Some weeks have more than one report, so look for the one of a week before.
    before = next((r for r in reversed(past) if r["report_date"] <= day - WEEK), None)
    if before and day - before["report_date"] > NEAR + WEEK:
        before = None
    old = {s[0]: s for s in before["sides"]} if before else {}
    sides = [
        Side(
            who=who,
            long=long,
            short=short,
            net=long - short,
            week=long - short - (old[who][1] - old[who][2]) if who in old else None,
        )
        for who, long, short in last["sides"]
    ]
    recent = [r for r in past if (day - r["report_date"]).days <= EXTREME]
    net = net_of(last)
    return Position(
        **{k: getattr(market, k) for k in ("code", "name", "symbol", "against", "financial")},
        day=day,
        open_interest=last["open_interest"],
        net=net,
        share=net / (last["open_interest"] or 1),
        week=net - net_of(before) if before else None,
        rank=rank_of([net_of(r) for r in recent], net) if len(recent) >= FULL else None,
        sides=sides,
    )


def net_of(report: asyncpg.Record) -> float:
    return sum(long - short for who, long, short in report["sides"] if who in BIG)


async def reports(
    db: asyncpg.Pool, codes: list[str], days: int | None, before: date | None = None
) -> dict[str, list[asyncpg.Record]]:
    rows = await db.fetch(
        "SELECT r.code, r.report_date, r.open_interest,"
        " array_agg((p.who, p.long, p.short) ORDER BY p.who) AS sides"
        " FROM cot_reports r JOIN cot_positions p USING (code, report_date)"
        " WHERE r.code = ANY($1) AND ($2::int IS NULL OR r.report_date > current_date - $2::int)"
        " AND ($3::date IS NULL OR r.report_date < $3)"
        " GROUP BY 1, 2, 3 ORDER BY 1, 2",
        codes,
        days,
        before,
    )
    found = defaultdict(list)
    for row in rows:
        found[row["code"]].append(row)
    return found


async def positions(db: asyncpg.Pool, before: date | None = None) -> list[Position]:
    """The newest report of each market, or the newest one before a day."""
    found = await reports(db, [m.code for m in MARKETS], EXTREME + 60, before)
    return [_position(m, found[m.code]) for m in MARKETS if m.code in found]


async def position(db: asyncpg.Pool, code: str) -> Shown | None:
    market = next((m for m in MARKETS if m.code == code), None)
    if market is None:
        return None
    past = (await reports(db, [code], None)).get(code)
    if not past:
        return None
    return Shown(
        position=_position(market, past),
        past=[(r["report_date"], net_of(r), r["open_interest"]) for r in past],
    )
