"""What an analyst report is written from: the big traders, the Fed, one figure or one result.

A model that gets only the numbers of the screen can only repeat them. So the comparisons that an
analyst would make are calculated here: who bought new and who only closed, what happened after
earlier extremes, which part of a figure moved it, and what prices did after a result. They are
given in words where a bare number would be misread.
"""

import asyncio
import logging
import re
from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal, NamedTuple

import asyncpg
import httpx

from . import credentials, events, macro, rates, relations
from .credentials import PROVIDERS
from .events import CANDLE, between, start_of_candle
from .figures_list import BY_ID, MARKETS, OTHER_PRICES, Market
from .macro import BIG, CURRENCIES, EXTREME, FULL, Points, rank_of, value_on
from .macro_report import compared, figure_fact, general_facts, rounded
from .macro_sources import FRED

log = logging.getLogger(__name__)

WHO = {
    "managed": "money managers (funds that trade for profit)",
    "asset": "asset managers (pension and investment funds, slow)",
    "leveraged": "hedge funds (fast, with borrowed money)",
    "producers": "producers and users (they protect their business)",
    "swap": "swap dealers (banks that hedge for clients)",
    "dealers": "dealers (banks on the other side of their clients)",
    "other": "other large traders",
    "small": "small traders",
}
TOLD = timedelta(days=3)  # positions of a Tuesday are published on Friday
AFTER = timedelta(days=28)
APART = timedelta(days=91)  # two extremes closer than this are one
CROWDED = 0.9
SURE = 0.001
FEWEST = 5  # earlier cases, or nothing is said about them
MOST_NEWS = 12
TIMEOUT = 20.0
TRIES = 3


# ------------------------------------------------------------------------ big traders
def what_they_did(long: float, short: float) -> str:
    """The changes of what is bought and sold, in words. New bets and closed ones are different."""
    if not round(long) and not round(short):
        return "nothing changed"
    net = long - short
    if net > 0:
        return (
            "more bullish, mostly by new buying"
            if long >= -short
            else "more bullish, mostly because sellers closed their bets (short covering)"
        )
    if net < 0:
        return (
            "more bearish, mostly by new selling"
            if short >= -long
            else "more bearish, mostly because buyers closed their bets (long liquidation)"
        )
    return "as many bought as sold"


def _of_big(report: asyncpg.Record) -> tuple[float, float]:
    sides = [(long, short) for who, long, short in report["sides"] if who in BIG]
    return sum(s[0] for s in sides), sum(s[1] for s in sides)


def _before(past: list[asyncpg.Record], days: int) -> asyncpg.Record | None:
    """The report from so many days before the last one."""
    wanted = past[-1]["report_date"] - timedelta(days=days)
    n = bisect_right(past, wanted, key=lambda r: r["report_date"])
    found = past[n - 1] if n else None
    return found if found and (wanted - found["report_date"]).days <= 10 else None


def after_extremes(
    nets: Points, parts: list[Points], bullish: bool
) -> tuple[int, int, float] | None:
    """How often, how often up, and how far the price moved in the 4 weeks after each time that the
    big traders came to such an extreme. Only with what was known on that day."""
    moves = []
    last = date.min
    was = True  # a series that begins at an extreme did not come to it
    start = 0
    values = [v for _, v in nets]
    for n, (day, net) in enumerate(nets):
        while (day - nets[start][0]).days > EXTREME:
            start += 1
        if n - start + 1 < FULL:
            continue
        rank = rank_of(values[start : n + 1], net)
        there = rank >= CROWDED if bullish else rank <= 1 - CROWDED
        came, was = there and not was, there
        if not came or day - last < APART:
            continue
        last = day
        opened, closed = day + TOLD, day + TOLD + AFTER
        for points in parts:  # never two sources in one move
            if points[0][0] <= opened and points[-1][0] >= closed:
                before, after = value_on(points, opened), value_on(points, closed)
                if before and after and before > 0:
                    moves.append((after / before - 1) * 100)
                break
    if len(moves) < FEWEST:
        return None
    return len(moves), sum(m > 0 for m in moves), sum(moves) / len(moves)


async def _prices(db: asyncpg.Pool, market: Market) -> tuple[list[Points], bool]:
    """Daily prices, a list for each source, and whether they are in percent already."""
    if figure := {"VIX": "^VIX", "US02Y": "DGS2"}.get(market.symbol):
        points, _ = await macro.points_of(db, BY_ID[figure])
        return [points] if points else [], market.symbol == "US02Y"
    parts = await relations.price(db, market.symbol, None)
    if not parts and market.symbol in OTHER_PRICES:
        points, _ = await macro.stored(db, OTHER_PRICES[market.symbol][0])
        return [points] if points else [], False
    return [p.points for p in parts], market.symbol.startswith("US10Y")


def _change(points: Points, start: date, end: date, in_points: bool) -> str | None:
    a, b = value_on(points, start), value_on(points, end)
    if a is None or b is None or points[-1][0] < end - timedelta(days=6) or not a:
        return None
    if in_points:
        return f"{b - a:+.2f} points (it is a yield)"
    return f"{(b / a - 1) * 100:+.1f} percent"


async def _market(
    db: asyncpg.Pool,
    market: Market,
    position: macro.Position,
    past: list[asyncpg.Record],
    expiry: date | None,
) -> dict[str, Any]:
    day, last = position.day, past[-1]
    old = {s[0]: s for r in [_before(past, 7)] if r for s in r["sides"]}
    long, short = _of_big(last)
    facts: dict[str, Any] = {
        "market": market.name,
        "day": f"{day:%d %B %Y}",
        "big_traders": {
            "bought": round(long),
            "sold": round(short),
            "net": round(position.net),
            "net_as_percent_of_all_open_contracts": round(position.share * 100),
            "compared_with_the_last_three_years": compared(position.rank),
        },
        "all_open_contracts": round(position.open_interest),
        "each_group": [
            {
                "who": WHO.get(s.who, s.who),
                "bought": round(s.long),
                "sold": round(s.short),
                "net": round(s.net),
                "change_of_net_in_a_week": None if s.week is None else round(s.week),
            }
            for s in position.sides
        ],
    }
    big = facts["big_traders"]
    if old:
        more = sum(s[1] - old[s[0]][1] for s in last["sides"] if s[0] in BIG and s[0] in old)
        sold = sum(s[2] - old[s[0]][2] for s in last["sides"] if s[0] in BIG and s[0] in old)
        big["in_the_last_week"] = {
            "bought_changed_by": round(more),
            "sold_changed_by": round(sold),
            "in_words": what_they_did(more, sold)
            + (
                ". But futures ended in this week, so it can be only that"
                if expiry and market.financial
                else ""
            ),
        }
    for name, days in (("four_weeks", 28), ("a_year", 364)):
        if before := _before(past, days):
            big[f"net_{name}_ago"] = round(macro.net_of(before))
    if before := _before(past, 7):
        change = position.open_interest - before["open_interest"]
        facts["all_open_contracts_changed_in_a_week_by"] = round(change)
    parts, in_points = await _prices(db, market)
    if not parts:
        facts["price"] = "not known in this app"
        return facts
    newest = parts[0]
    name = market.symbol.split(".")[0]
    facts["price_of"] = f"the yield, {name}" if in_points else name
    if market.against:
        facts["take_care"] = f"when this future rises, {name} falls"
    facts["price_changes"] = {
        "in_the_week_until_the_report": _change(newest, day - macro.WEEK, day, in_points),
        "in_the_four_weeks_until_the_report": _change(
            newest, day - timedelta(days=28), day, in_points
        ),
        "since_the_report": _change(newest, day, newest[-1][0], in_points),
    }
    rank = position.rank
    if rank is not None and not in_points and (rank >= CROWDED or rank <= 1 - CROWDED):
        nets = [(r["report_date"], macro.net_of(r)) for r in past]
        if found := after_extremes(nets, parts, rank >= CROWDED):
            times, up, average = found
            # Without the numbers when they prove nothing: they would be told as if they did.
            facts["after_earlier_extremes_like_this"] = (
                f"no help: after {times} earlier ones the price went up about as often as down"
                if relations.is_luck(up, times)
                else {
                    "times": times,
                    f"times_{name}_was_higher_four_weeks_later": up,
                    "average_change_percent": round(average, 1),
                    "judgement": "more than luck, but the past need not repeat",
                }
            )
    return facts


def habits(past: list[asyncpg.Record], parts: list[Points], against: bool) -> list[macro.Habit]:
    """`past` has the oldest first. `against` when the price is that of the other side, such as a
    yield for a bond."""
    since = past[-1]["report_date"] - timedelta(days=EXTREME)
    counted: dict[str, list[list[bool]]] = defaultdict(lambda: [[], []])
    n = 0  # the first report of the last eight days
    for report in past:
        day = report["report_date"]
        while (day - past[n]["report_date"]).days > 8:
            n += 1
        old = past[n]
        if day < since or (day - old["report_date"]).days < 6:
            continue
        before = {who: long - short for who, long, short in old["sides"]}
        told = day + TOLD
        weeks = ((old["report_date"], day), (told, told + timedelta(days=7)))
        rises = [_rose(parts, *week) for week in weeks]
        for who, long, short in report["sides"]:
            change = long - short - before.get(who, long - short)
            for found, rose in zip(counted[who], rises, strict=True):
                if change and rose is not None:
                    found.append((change > 0) == (rose != against))
    return [
        macro.Habit(
            who=who,
            same_week=(sum(same), len(same)),
            same_week_is_luck=_by_chance(same),
            week_after=(sum(after), len(after)),
            week_after_is_luck=_by_chance(after),
        )
        for who, (same, after) in counted.items()
        if len(after) >= FULL // 2
    ]


def _by_chance(went: list[bool]) -> bool:
    """Stricter than elsewhere: of the 105 groups of all markets, chance alone makes five look
    clear at 1 in 20. That was the number found for the week after a report."""
    hits = max(sum(went), len(went) - sum(went))
    return relations.by_luck(hits, len(went)) > SURE


def _rose(parts: list[Points], start: date, end: date) -> bool | None:
    for points in parts:  # never two sources in one move
        if points[0][0] <= start and points[-1][0] >= end:
            a, b = value_on(points, start), value_on(points, end)
            return None if a is None or b is None or a == b else b > a
    return None


async def habits_of(db: asyncpg.Pool, code: str) -> list[macro.Habit]:
    market = next(m for m in MARKETS if m.code == code)
    past = (await macro.reports(db, [code], EXTREME + 60)).get(code)
    parts, _ = await _prices(db, market)
    return habits(past, parts, market.against) if past and parts else []


def _habit_words(habit: macro.Habit, name: str) -> dict[str, str]:
    def words(hits: int, count: int, luck: bool) -> str:
        if luck:
            return "no clear connection"
        if hits * 2 < count:
            return f"{name} moved against them in {count - hits} of {count} weeks"
        return f"{name} moved in their direction in {hits} of {count} weeks"

    return {
        "who": WHO.get(habit.who, habit.who),
        "in_the_same_week": words(*habit.same_week, habit.same_week_is_luck),
        "in_the_week_after_the_report_came_out": words(*habit.week_after, habit.week_after_is_luck),
    }


def _sampled(nets: Points, parts: list[Points], days: int, every: int) -> list[dict[str, Any]]:
    """The curve as a table: every so many days until the newest report."""
    last = nets[-1][0]
    found = []
    for back in range(days, -1, -every):
        day = last - timedelta(days=back)
        n = bisect_right(nets, day, key=lambda p: p[0])
        if n and (day - nets[n - 1][0]).days <= 10:
            found.append(_point(nets[n - 1], parts))
    return found


def _point(net: tuple[date, float], parts: list[Points]) -> dict[str, Any]:
    day, value = net
    points = next((p for p in parts if p[0][0] <= day), None)
    price = value_on(points, day) if points else None
    digits = 4 if price and price < 20 else 2 if price and price < 1000 else 0
    return {
        "day": f"{day:%d %B %Y}",
        "net": round(value),
        "price": None if price is None else rounded(price, digits),
    }


async def position_facts(db: asyncpg.Pool, code: str) -> dict[str, Any] | None:
    """The chart of one market: the net contracts of the big traders, and the price."""
    market = next((m for m in MARKETS if m.code == code), None)
    past = (await macro.reports(db, [code], None)).get(code) if market else None
    position = next((p for p in await macro.positions(db) if p.code == code), None)
    if not market or not past or not position:
        return None
    general = await general_facts(db)
    parts, _ = await _prices(db, market)
    name = market.symbol.split(".")[0]
    nets = [(r["report_date"], macro.net_of(r)) for r in past]
    year = [p for p in nets if (nets[-1][0] - p[0]).days <= 365]
    facts: dict[str, Any] = {
        "today": general["today"],
        "the_chart": {
            "market": market.name,
            "first_line": "net contracts of the big traders, one step for each weekly report."
            " Above the line of zero they bought more than they sold",
            "second_line": f"the price of {name}"
            + (
                f", drawn upside down, because {name} falls when this future rises"
                if market.against
                else ""
            )
            if parts
            else "none: the price is not known in this app",
        },
        "market": await _market(db, market, position, past, expiry_near(position.day)),
        "the_last_year_month_by_month": _sampled(nets, parts, 364, 28),
        "the_years_before": _sampled(nets, parts, 3 * 364, 91)[:-4],
        "highest_of_the_year": _point(max(year, key=lambda p: p[1]), parts),
        "lowest_of_the_year": _point(min(year, key=lambda p: p[1]), parts),
        "how_the_price_went_with_each_group_in_three_years": [
            _habit_words(h, f"the price of {market.name}")
            for h in habits(past, parts, market.against)
        ]
        if parts
        else [],
    }
    turns = [a[0] for a, b in zip(year[1:], year, strict=False) if (a[1] > 0) != (b[1] > 0)]
    facts["crossed_zero_in_the_last_year"] = [f"{d:%d %B %Y}" for d in turns] or "never"
    if parts:
        facts["last_thirteen_weeks"] = _apart(nets, parts[0], market)
    if "fed" in general:
        facts["fed"] = general["fed"]
    facts["figures"] = _some(general, ("DGS10", "DFII10", "DTWEXBGS", "^VIX"))
    return facts


def _apart(nets: Points, points: Points, market: Market) -> dict[str, Any]:
    """Whether the traders and the price of the market went the same way in the last quarter."""
    day = nets[-1][0]
    start = day - timedelta(days=91)
    before = value_on(nets, start)
    in_points = market.symbol.startswith(("US10Y", "US02Y"))
    moved, rose = _change(points, start, day, in_points), _rose([points], start, day)
    if before is None or moved is None or rose is None:
        return {}
    change = nets[-1][1] - before
    return {
        "net_changed_by": round(change),
        "price_changed_by": moved,
        "in_words": "traders and the market went the same way"
        if (change > 0) == (rose != market.against)
        else "traders and the market went opposite ways",
    }


def expiry_near(day: date) -> date | None:
    """The third Friday of March, June, September or December, if this report is just after it."""
    first = day.replace(day=1)
    friday = first + timedelta(days=(4 - first.weekday()) % 7 + 14)
    near = day.month % 3 == 0 and timedelta(0) <= day - friday <= timedelta(days=9)
    return friday if near else None


async def positions_facts(db: asyncpg.Pool) -> dict[str, Any] | None:
    found = {p.code: p for p in await macro.positions(db)}
    if not found:
        return None
    past = await macro.reports(db, list(found), None)
    general = await general_facts(db)
    expiry = expiry_near(max(p.day for p in found.values()))
    return {
        "today": general["today"],
        "take_care_with_the_changes_of_this_week": f"The futures of the quarter on shares, bonds"
        f" and currencies ended around {expiry:%d %B}. Then traders close them or move to the next"
        " ones, so large changes in bought, sold and open contracts can be only that, and no new"
        " opinion. The changes of net say more."
        if expiry
        else None,
        "note": "Positions of a Tuesday are published on Friday. Net is bought less sold. The big"
        " traders are money managers in goods, and asset managers plus hedge funds in money, bonds,"
        " shares and crypto.",
        "markets": [
            await _market(db, m, found[m.code], past[m.code], expiry)
            for m in MARKETS
            if m.code in found
        ],
        "fed": general.get("fed"),
        "figures": _some(
            general,
            ("DFEDTARU", "DGS2", "DGS10", "DFII10", "T10YIE", "DTWEXBGS", "^VIX", "BAMLH0A0HYM2"),
        ),
        "coming_events": general["coming_events"],
    }


def _some(general: dict[str, Any], ids: tuple[str, ...]) -> list[dict[str, Any]]:
    names = {BY_ID[id].name for id in ids if id in BY_ID}
    return [f for f in general["figures"] if f["name"] in names]


# ------------------------------------------------------------------------------- news
async def _news(
    db: asyncpg.Pool, start: datetime, end: datetime, about: str | None = None
) -> list[dict[str, str]]:
    """Headlines with the most effect on prices. `about` is a pattern that they must have."""
    rows = await db.fetch(
        "SELECT * FROM (SELECT DISTINCT ON (title) published_at, title, impact FROM news"
        " WHERE published_at >= $1 AND published_at < $2 AND impact IS NOT NULL"
        " AND ($3::text IS NULL OR title ~* $3) ORDER BY title, published_at) n"
        " ORDER BY impact DESC LIMIT $4",
        start,
        end,
        about,
        MOST_NEWS,
    )
    rows.sort(key=lambda r: r["published_at"])
    return [{"at": f"{r['published_at']:%d %B %H:%M} UTC", "headline": r["title"]} for r in rows]


# ---------------------------------------------------------------------------- the Fed
FED_NEWS = r"\y(fed|fomc|federal reserve|rate (hike|cut)s?|interest rates?|treasur(y|ies))\y"


async def fed_facts(db: asyncpg.Pool) -> dict[str, Any] | None:
    general = await general_facts(db)
    if "fed" not in general:
        return None
    facts = {k: general[k] for k in ("today", "fed", "figures") if k in general}
    if fed := await rates.fed(db):
        weekly = fed.past[::-5][::-1][-10:]
        facts["chances_of_the_next_meeting_over_time_percent"] = [
            {
                "day": f"{m.day:%d %B %Y}",
                "higher": round(m.higher * 100),
                "same": round(m.same * 100),
                "lower": round(m.lower * 100),
            }
            for m in weekly
        ]
    facts["american_results"] = [r for r in general["results"] if r["currency"] == "USD"]
    facts["coming_american_events"] = [
        e for e in general["coming_events"] if e["currency"] == "USD"
    ]
    facts["other_countries"] = general["countries"]
    last = await db.fetchval(
        "SELECT v.id FROM calendar_values v JOIN calendar_events e ON e.id = v.event_id"
        " WHERE e.currency = 'USD' AND e.name = $1 AND v.actual IS NOT NULL"
        " ORDER BY v.event_time DESC LIMIT 1",
        macro.RATES["USD"],
    )
    if last and (details := await events.details(db, f"v{last}")):
        facts["last_decisions"] = [
            {"day": f"{p.at:%d %B %Y}", "upper_end": p.text, "forecast": p.forecast_text}
            for p in details.past[-8:]
        ]
        facts["prices_after_the_last_decision"] = await _moves_after(db, details.event.at)
        facts["usual_moves_in_the_hour_after_decisions_average_of_the_past_ones"] = [
            {
                "instrument": r.symbol.split(".")[0],
                "usual_size_of_the_move_percent": round(r.typical, 2),
                "same_hour_on_other_days_percent": rounded(r.usual, 2),
            }
            for r in details.reactions
        ]
    now = datetime.now(UTC)
    facts["news"] = await _news(db, now - timedelta(days=10), now, FED_NEWS)
    return facts


# --------------------------------------------------------------------------- a figure
def last_time_as_far(points: Points) -> str | None:
    """When the value was last this high, or this low, if that is more than a year ago."""
    if len(points) < 3:
        return None
    day, value = points[-1]
    for name, as_far in (("high", lambda v: v >= value), ("low", lambda v: v <= value)):
        before = next((d for d, v in reversed(points[:-1]) if as_far(v)), None)
        if before is None:
            return f"never so {name} since {points[0][0]:%B %Y}, where our data begins"
        if (day - before).days > 365:
            return f"last so {name} in {before:%B %Y}"
    return None


async def figure_facts(db: asyncpg.Pool, id: str) -> dict[str, Any] | None:
    details = await macro.figure(db, id)
    if details is None or details.figure.value is None or details.figure.day is None:
        return None
    f, points = details.figure, details.points
    day = details.figure.day
    general = await general_facts(db)

    def ago(days: int) -> float | int | None:
        return rounded(value_on(points, day - timedelta(days=days)), f.digits)

    recent = [p for p in points if p[0] > day - macro.RANKED]
    high, low = max(recent, key=lambda p: p[1]), min(recent, key=lambda p: p[1])
    steps = points[::-5][::-1][-13:] if f.daily else points[-13:]
    form = "%d %B %Y" if f.daily else "%B %Y"
    facts: dict[str, Any] = {
        "today": general["today"],
        "figure": {
            **figure_fact(f),
            "became_known": f"{f.released:%d %B %Y}" if f.released else None,
            "values_before": {
                "three_months_ago": ago(91),
                "six_months_ago": ago(182),
                "a_year_ago": ago(365),
                "two_years_ago": ago(730),
                "five_years_ago": ago(1826),
            },
            "highest_of_five_years": {
                "value": rounded(high[1], f.digits),
                "when": high[0].strftime(form),
            },
            "lowest_of_five_years": {
                "value": rounded(low[1], f.digits),
                "when": low[0].strftime(form),
            },
            "how_unusual": last_time_as_far(points),
            "last_values": [
                {"when": d.strftime(form), "value": rounded(v, f.digits)} for d, v in steps
            ],
        },
    }
    group = {x.name for x in BY_ID.values() if x.group == f.group and x.id != id}
    facts["figures_of_the_same_kind"] = [x for x in general["figures"] if x["name"] in group]
    facts["other_figures"] = [
        x for x in general["figures"] if x["name"] not in group and x["name"] != f.name
    ]
    if f.daily:
        in_percent = f.unit != "%" and min(v for _, v in recent) > 0
        own = relations.changes([p for p in points if p[0] > day - timedelta(days=500)], in_percent)
        others = await relations.daily_moves(db, None, day - timedelta(days=500))
        together = []
        for name, moves in others.items():
            days = sorted(own.keys() & moves.keys())
            pairs = [(own[d], moves[d]) for d in days]
            if name == id or len(pairs) < 200:
                continue
            year, quarter = relations.correlation(pairs[-250:]), relations.correlation(pairs[-60:])
            if year is not None and quarter is not None:
                together.append(
                    {
                        "with": relations.SHORT.get(name, name.split(".")[0]),
                        "last_60_days": round(quarter, 2),
                        "last_250_days": round(year, 2),
                    }
                )
        together.sort(key=lambda p: -abs(p["last_250_days"]))
        facts["moves_together"] = {
            "note": "of daily changes. 1: always the same way, -1: always the other way, near 0:"
            " no connection. Two things that move together need not cause each other",
            "pairs": together,
        }
    facts["fed"] = general.get("fed")
    facts["american_results"] = [r for r in general["results"] if r["currency"] == "USD"]
    facts["coming_american_events"] = [
        e for e in general["coming_events"] if e["currency"] == "USD"
    ]
    now = datetime.now(UTC)
    facts["news"] = await _news(db, now - timedelta(days=7), now)
    return facts


# --------------------------------------------------------------------------- a result
class Component(NamedTuple):
    code: str
    name: str
    # Change in percent to a month before, change in its own unit, or as it is.
    show: Literal["percent", "change", "level"] = "percent"
    unit: str = "%"


def _thousands(*parts: tuple[str, str]) -> list[Component]:
    return [Component(code, name, "change", "thousand") for code, name in parts]


# What is inside an American release, from FRED. The titles are those of the calendar.
COMPONENTS: list[tuple[str, list[Component]]] = [
    (
        r"\bCPI\b",
        [
            Component("CPIUFDSL", "Food"),
            Component("CPIENGSL", "Energy"),
            Component("CUSR0000SETB01", "Petrol (part of energy)"),
            Component("CUSR0000SACL1E", "Goods without food and energy"),
            Component("CUSR0000SETA01", "New cars"),
            Component("CUSR0000SETA02", "Used cars"),
            Component("CPIAPPSL", "Clothes"),
            Component("CUSR0000SASLE", "Services without energy"),
            Component("CUSR0000SAH1", "Shelter (homes, the largest part)"),
            Component("CUSR0000SEHA", "Rents"),
            Component("CPIMEDSL", "Medical care"),
            Component("CUSR0000SAS4", "Transport services"),
        ],
    ),
    (
        r"\bPCE\b|Personal (Income|Spending)",
        [
            Component("DGDSRG3M086SBEA", "Prices of goods"),
            Component("DSERRG3M086SBEA", "Prices of services"),
            Component("IA001260M", "Prices of services without energy and housing"),
            Component("DFXARG3M086SBEA", "Prices of food"),
            Component("DNRGRG3M086SBEA", "Prices of energy"),
            Component("PSAVERT", "Saving rate of households", "level"),
        ],
    ),
    (
        r"\bPPI\b",
        [
            Component("PPIDGS", "Goods"),
            Component("PPIFDS", "Services"),
            Component("PPIFES", "Without food and energy"),
        ],
    ),
    (
        r"Nonfarm Payrolls|^Unemployment Rate|Average Hourly Earnings|Participation Rate"
        r"|Average Weekly Hours|U6",
        [
            *_thousands(
                ("USCONS", "Jobs in building"),
                ("MANEMP", "Jobs in factories"),
                ("USTRADE", "Jobs in shops"),
                ("USINFO", "Jobs in information"),
                ("USFIRE", "Jobs in finance"),
                ("USPBS", "Jobs in business services"),
                ("TEMPHELPS", "Temporary helpers (often the first to go)"),
                ("USEHS", "Jobs in health and education"),
                ("USLAH", "Jobs in hotels and restaurants"),
                ("USGOVT", "Jobs in government"),
            ),
            Component("CIVPART", "Share of people who work or look for work", "level"),
            Component("U6RATE", "Wider unemployment rate (U-6)", "level"),
            Component("AWHAETP", "Hours worked in a week", "level", "hours"),
        ],
    ),
    (
        r"Jobless Claims",
        [
            Component("IC4WSA", "Average of four weeks of new claims", "level", "claims"),
            Component("CCSA", "People who still receive money", "level", "claims"),
            Component("IURSA", "Share of insured people without work", "level"),
        ],
    ),
    (
        r"JOLTS",
        [
            Component("JTSQUR", "Share of workers who quit by themselves", "level"),
            Component("JTSHIL", "Hires", "level", "thousand"),
            Component("JTSLDL", "Layoffs", "level", "thousand"),
        ],
    ),
    (
        r"^GDP\b",
        [
            Component("DPCERY2Q224SBEA", "Consumers", "level", "points of the growth"),
            Component("A008RY2Q224SBEA", "Investment of firms", "level", "points of the growth"),
            Component("A011RY2Q224SBEA", "Building of homes", "level", "points of the growth"),
            Component("A014RY2Q224SBEA", "Stocks in warehouses", "level", "points of the growth"),
            Component("A019RY2Q224SBEA", "Exports less imports", "level", "points of the growth"),
            Component("A822RY2Q224SBEA", "Government", "level", "points of the growth"),
            Component("PB0000031Q225SBEA", "Growth of private demand at home", "level"),
        ],
    ),
    (
        r"Retail Sales",
        [
            Component("RSMVPD", "Car dealers"),
            Component("RSGASS", "Petrol stations"),
            Component("RSFSDP", "Restaurants and bars"),
            Component("RSNSR", "Online shops"),
            Component("RSDBS", "Food shops"),
            Component("RSBMGESD", "Building and garden shops"),
            Component("RSGMS", "Department and general shops"),
            Component("RSCCAS", "Clothes shops"),
        ],
    ),
]
# How the result of a release belongs to the figures of the Macro screen.
GROUPS = [
    (r"CPI|PPI|PCE|Price|Inflation", "inflation"),
    (r"Payroll|Unemployment|Claims|JOLTS|Earnings|Employment|Job", "jobs"),
    (r"Rate Decision|FOMC|Fed", "rates"),
    (r"GDP|Retail|PMI|Sales|Orders|Production|Confidence|Sentiment|Housing|Permits", "growth"),
]


def components_of(title: str) -> list[Component]:
    return next((parts for pattern, parts in COMPONENTS if re.search(pattern, title)), [])


def component_fact(part: Component, points: Points, period: date | None) -> dict[str, Any] | None:
    """`points` has the oldest first. None when the period of the release is not there yet."""
    if period:
        points = points[: bisect_right(points, period, key=lambda p: p[0])]
        if not points or (period - points[-1][0]).days > 25:
            return None
    if len(points) < 3:
        return None

    def shown(n: int) -> float:
        value, before = points[n][1], points[n - 1][1]
        if part.show == "percent":
            return round((value / before - 1) * 100, 1) + 0.0  # and not -0.0
        value = value - before if part.show == "change" else value
        return round(value) if abs(value) >= 1000 or part.unit == "thousand" else round(value, 2)

    fact = {
        "part": part.name,
        "unit": f"{part.unit}, change to the month before" if part.show != "level" else part.unit,
        "about": f"{points[-1][0]:%d %B %Y}",
        "value": shown(-1),
        "before_that": shown(-2),
    }
    if part.show == "percent":
        year = value_on(points, points[-1][0] - timedelta(days=360))
        if year and points[0][0] <= points[-1][0] - timedelta(days=360):
            fact["change_to_a_year_ago_percent"] = round((points[-1][1] / year - 1) * 100, 1)
    return fact


async def _components(title: str, period: date | None) -> list[dict[str, Any]]:
    parts = components_of(title)
    saved = await asyncio.to_thread(credentials.read, PROVIDERS["fred"]) if parts else None
    if not saved:
        return []
    weekly = "Claims" in title
    limit = asyncio.Semaphore(4)

    async def one(client: httpx.AsyncClient, part: Component) -> dict[str, Any] | None:
        params = {
            "series_id": part.code,
            "observation_start": str((period or date.today()) - timedelta(days=460)),
            "api_key": saved["api_key"],
            "file_type": "json",
        }
        problem = ""
        for _ in range(TRIES):  # it answers some questions with an error, and then again not
            async with limit:
                try:
                    response = await client.get(f"{FRED}/observations", params=params)
                    response.raise_for_status()
                    points = [
                        (date.fromisoformat(o["date"]), float(o["value"]))
                        for o in response.json()["observations"]
                        if o["value"] != "."
                    ]
                    return component_fact(part, points, None if weekly else period)
                except httpx.HTTPStatusError as exc:
                    problem = f"error {exc.response.status_code}"
                except (httpx.HTTPError, ValueError, KeyError) as exc:
                    problem = type(exc).__name__  # its text can have the key in it
                await asyncio.sleep(1)
        log.warning("FRED did not give %s: %s", part.code, problem)
        return None

    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        found = await asyncio.gather(*(one(client, p) for p in parts))
    return [f for f in found if f]


async def _moves_after(db: asyncpg.Pool, at: datetime) -> list[dict[str, Any]]:
    """What the watchlist did after a time, from the price of just before it."""
    start = start_of_candle(at)
    rows = await db.fetch(
        "SELECT i.symbol, i.asset_class, c.ts, c.bid_open, c.bid_close FROM instruments i"
        " JOIN candles c ON c.instrument_id = i.id AND c.timeframe = '15m'"
        " WHERE i.in_watchlist AND c.ts >= $1 AND c.ts < $2 ORDER BY i.sort_order, c.ts",
        start,
        start + timedelta(days=1),
    )
    by_symbol: dict[str, list[asyncpg.Record]] = {}
    for row in rows:
        by_symbol.setdefault(row["symbol"], []).append(row)
    found = []
    for symbol, candles in by_symbol.items():
        if candles[0]["ts"] != start or not candles[0]["bid_open"]:
            continue  # its market was closed
        opened = float(candles[0]["bid_open"])
        a_yield = candles[0]["asset_class"] == "rate"
        moves = {}
        for name, span in (
            ("15_minutes", CANDLE),
            ("1_hour", timedelta(hours=1)),
            ("4_hours", timedelta(hours=4)),
            ("1_day", timedelta(days=1)),
        ):
            n = bisect_left(candles, start + span, key=lambda c: c["ts"])
            last = candles[n - 1]
            if start + span > datetime.now(UTC) or start + span - last["ts"] > timedelta(hours=3):
                continue
            close = float(last["bid_close"])
            moves[f"after_{name}"] = round(
                close - opened if a_yield else (close / opened - 1) * 100, 2
            )
        if moves:
            unit = "points of the yield" if a_yield else "percent"
            found.append({"instrument": symbol.split(".")[0], "unit": unit, **moves})
    return found


def _mean(values: list[float]) -> float:
    return round(sum(values) / len(values), 2)


def course(past: list[events.Past], monthly_change: bool) -> dict[str, Any]:
    """The trend of a figure, as an economist reads it. `past` has the oldest first."""
    values = [p.actual for p in past]
    facts: dict[str, Any] = {
        "last_results": [
            {"day": f"{p.at:%d %B %Y}", "result": p.text, "forecast": p.forecast_text}
            for p in past[-13:]
        ]
    }
    for count in (3, 6, 12):
        if len(values) >= count:
            facts[f"average_of_the_last_{count}"] = _mean(values[-count:])
            if monthly_change and count < 12:
                grown = 1.0
                for v in values[-count:]:
                    grown *= 1 + v / 100
                yearly = (grown ** (12 / count) - 1) * 100
                facts[f"last_{count}_months_as_a_yearly_rate_percent"] = round(yearly, 1)
    if len(values) >= 12:
        others = values[:-1]
        if values[-1] > max(others):
            facts["this_is"] = f"the highest of the last {len(values)} results"
        elif values[-1] < min(others):
            facts["this_is"] = f"the lowest of the last {len(values)} results"
    judged = [(p.actual, p.forecast) for p in past if p.forecast is not None]
    if len(judged) >= 6 and past[-1].forecast is not None:
        size = abs(judged[-1][0] - judged[-1][1])
        before = [abs(a - f) for a, f in judged[:-1]]
        smaller = sum(b < size - 1e-9 for b in before)
        facts["size_of_the_surprise"] = (
            "no surprise: exactly the forecast"
            if size < 1e-9
            else f"larger than {smaller} of the {len(before)} surprises before it"
        )
        last = judged[-12:]
        facts["the_last_results_against_their_forecasts"] = {
            "above": sum(a > f + 1e-9 for a, f in last),
            "below": sum(a < f - 1e-9 for a, f in last),
            "equal": sum(abs(a - f) <= 1e-9 for a, f in last),
        }
    return facts


def _result(event: events.Event) -> dict[str, Any]:
    return {
        "name": event.title,
        "result": event.actual,
        "forecast": event.forecast,
        "previous": event.previous,
        "surprise": event.surprise,
        "for_the_currency": event.effect,
    }


async def event_facts(db: asyncpg.Pool, id: str) -> dict[str, Any] | None:
    """None when there is no result to explain."""
    details = await events.details(db, id)
    if details is None or not details.event.actual:
        return None
    event = details.event
    past = [p for p in details.past if p.at <= event.at]
    newest = not any(p.at > event.at for p in details.past)
    now = datetime.now(UTC)
    revised = await db.fetchrow(
        "SELECT previous, revised_previous FROM calendar_values WHERE id = $1", int(id[1:])
    )
    facts: dict[str, Any] = {
        "today": f"{now:%A, %d %B %Y}",
        "release": {
            **_result(event),
            "currency": event.currency,
            "published": f"{event.at:%A, %d %B %Y, %H:%M} UTC",
            "about_the_month_or_week": f"{details.period:%d %B %Y}" if details.period else None,
            "previous_was_first_told_as": revised["previous"]
            if revised and revised["revised_previous"] is not None
            else "it was not revised",
        },
        "course": course(past, "m/m" in event.title and "%" in (event.actual or "")),
        "published_at_the_same_time": [
            _result(e)
            for e in await between(db, event.at, event.at + timedelta(minutes=1))
            if e.currency == event.currency
            and e.id != event.id
            and e.actual
            # The level of an index tells less than its change, and seems to say the opposite.
            and ("%" in e.actual or "%" not in event.actual or e.actual[-1].isalpha())
        ][:20],
    }
    if event.currency == "USD":
        facts["rates_and_fear_around_it"] = await _around(db, event.at.date())
        facts["parts"] = await _components(event.title, details.period)
        if fed := await rates.fed(db):
            days = [m for m in fed.past if m.day < event.at.date()][-1:]
            days += [m for m in fed.past if m.day >= event.at.date()][:1]
            facts["fed"] = {
                "rate_now_percent": [fed.low, fed.high],
                "next_meeting": f"{fed.meetings[0].day:%d %B %Y}" if fed.meetings else None,
                "what_this_result_did_to_the_chances_of_the_next_meeting": what_it_did(days),
            }
    facts["prices_after_this_result"] = await _moves_after(db, event.at)
    facts["the_hour_after_earlier_results"] = [
        {
            "instrument": r.symbol.split(".")[0],
            "usual_size_of_the_move_percent": round(r.typical, 2),
            "same_hour_on_other_days_percent": rounded(r.usual, 2),
            **{
                f"when_{side}_the_forecast": "no clear direction"
                if relations.is_luck(m.up, m.count)
                else {"average_percent": round(m.average, 2), "up": m.up, "of": m.count}
                for side, m in (("above", r.higher), ("below", r.lower))
                if m
            },
        }
        for r in details.reactions
    ]
    facts["news_around_it"] = await _news(
        db, event.at - timedelta(hours=3), event.at + timedelta(hours=36)
    )
    if not newest:
        facts["note"] = (
            "This is an older release. Newer results exist and are left out on purpose: explain"
            " what was known on that day."
        )
        facts.pop("fed", None)
        return facts
    general = await general_facts(db)
    group = next((g for pattern, g in GROUPS if re.search(pattern, event.title)), "growth")
    # Apart from the rest, so that a price of today is not told as the effect of the result.
    days = (datetime.now(UTC).date() - event.at.date()).days
    late = f"_{days}_days_after_the_result" if days > 1 else ""
    facts["numbers_of_today" + late] = today = {}
    if event.currency == "USD":
        same = {f.name for f in BY_ID.values() if f.group == group}
        today["figures_of_the_same_kind"] = [f for f in general["figures"] if f["name"] in same]
        rest = ("DGS2", "DGS10", "DFII10", "DTWEXBGS", "^VIX", "UNRATE", "GDPNOW")
        today["other_figures"] = [f for f in _some(general, rest) if f["name"] not in same]
        if "fed" in general:
            today["expected_by_futures"] = general["fed"]["expected_by_futures"][:3]
    facts["countries"] = [
        c for c in general["countries"] if c["currency"] in (event.currency, *CURRENCIES[:4])
    ]
    facts["other_results_of_this_country"] = [
        r for r in general["results"] if r["currency"] == event.currency
    ]
    facts["coming_events"] = [
        e for e in general["coming_events"] if e["currency"] in (event.currency, "USD")
    ]
    facts["coming_results_of_the_same_kind"] = await _coming(db, event, group)
    return facts


def what_it_did(days: list[rates.Moment]) -> str:
    """The chance of a higher rate at the close before a result and after it, in words."""
    if len(days) < 2:
        return "not known here"
    before, after = (round(m.higher * 100) for m in days[-2:])
    text = f"the chance of a higher rate was {before} percent at the close of {days[-2].day:%d %B}"
    cut = round(days[-1].lower * 100)
    end = f"; the chance of a lower one was then {f'{cut} percent' if cut else 'zero'}"
    if before == after:
        return f"nothing: {text}, and the same at the close of {days[-1].day:%d %B}{end}"
    return f"{text}, and {after} percent at the close of {days[-1].day:%d %B}{end}"


async def _around(db: asyncpg.Pool, day: date) -> list[dict[str, Any]]:
    """Yields and fear before and after the day of a release, which may be weeks ago."""
    found = []
    for id in ("DGS2", "DGS10", "DFII10", "^VIX"):
        figure = BY_ID[id]
        points, _ = await macro.points_of(db, figure)
        before = [p for p in points if p[0] < day][-1:]
        after = [p for p in points if p[0] >= day][:1]
        if before and after:
            found.append(
                {
                    "name": figure.name,
                    "at_the_close_before": rounded(before[0][1], figure.digits),
                    "at_the_close_of_that_day": rounded(after[0][1], figure.digits),
                    "newest": rounded(points[-1][1], figure.digits),
                }
            )
    return found


async def _coming(db: asyncpg.Pool, event: events.Event, group: str) -> list[dict[str, Any]]:
    """When the same result and its relatives come next."""
    rows = await db.fetch(
        "SELECT * FROM (SELECT DISTINCT ON (e.name) e.name, v.event_time, e.importance"
        " FROM calendar_values v JOIN calendar_events e ON e.id = v.event_id"
        " WHERE e.currency = $1 AND v.gone_at IS NULL AND v.event_time > now()"
        " AND v.event_time < now() + interval '60 days'"
        " AND (e.importance = 'high' OR e.name = $2) ORDER BY e.name, v.event_time) q"
        " ORDER BY event_time",
        event.currency,
        event.title,
    )
    pattern = next(p for p, g in GROUPS if g == group)
    return [
        {"name": r["name"], "day": f"{r['event_time']:%d %B %Y}"}
        for r in rows
        if r["name"] == event.title or re.search(pattern, r["name"])
    ][:7]


# ----------------------------------------------------------------------- what is new
async def state(db: asyncpg.Pool, topic: str) -> str | None:
    """Changes when there are newer numbers than those a report was written from."""
    kind, _, id = topic.partition("/")
    if kind == "positions":
        return str(await db.fetchval("SELECT max(report_date) FROM cot_reports"))
    if kind == "position":
        return str(
            await db.fetchval("SELECT max(report_date) FROM cot_reports WHERE code = $1", id)
        )
    if kind == "fed":
        return str(await db.fetchval("SELECT max(day) FROM fed_futures"))
    if kind == "figure":
        return str(await db.fetchval("SELECT version FROM macro_series WHERE code = $1", id))
    if kind == "event" and id[:1] == "v" and id[1:].isdigit():
        return str(
            await db.fetchval(
                "SELECT coalesce(v.actual, f.actual) FROM calendar_values v"
                " LEFT JOIN calendar_fills f ON f.value_id = v.id WHERE v.id = $1",
                int(id[1:]),
            )
        )
    return None


async def collect(db: asyncpg.Pool, topic: str) -> dict[str, Any] | None:
    """The facts for "positions", "position/<code>", "fed", "figure/<id>" or "event/<id>"."""
    kind, _, id = topic.partition("/")
    if kind == "positions":
        return await positions_facts(db)
    if kind == "position":
        return await position_facts(db, id)
    if kind == "fed":
        return await fed_facts(db)
    if kind == "figure":
        return await figure_facts(db, id)
    return await event_facts(db, id) if kind == "event" else None
