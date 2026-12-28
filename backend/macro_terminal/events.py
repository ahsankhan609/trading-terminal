"""The calendar as the app shows it: what comes, what came out, and how prices reacted."""

import json
import re
from datetime import UTC, date, datetime, time, timedelta
from statistics import median
from typing import Any, Literal

import asyncpg
import httpx
from pydantic import BaseModel, ValidationError

from .ai import ask_google, text_of
from .ai_models import PLAN
from .ai_use import Rank, Unreadable
from .candles import NEW_YORK
from .comments import FOREIGN, URDU

LAST = 24  # releases in the chart of an event
REACTION = timedelta(hours=1)
CANDLE = timedelta(minutes=15)  # there are candles of this length since March 2023
AGAIN = timedelta(hours=2)
FEWEST = 5  # releases, or an average says nothing

SYMBOLS = {"thousands": "K", "millions": "M", "billions": "B", "trillions": "T"}

Importance = Literal["high", "medium", "low", "none"]


class Event(BaseModel):
    id: str
    at: datetime
    whole_day: bool = False
    tentative: bool = False
    kind: Literal["release", "event", "holiday", "earnings", "market"]
    currency: str
    countries: list[str] = []
    title: str
    importance: Importance = "none"
    actual: str | None = None
    forecast: str | None = None
    previous: str | None = None
    surprise: str | None = None  # the actual figure less the forecast
    effect: Literal["positive", "negative"] | None = None  # on the currency
    source: str  # of the event, and of the result when that is another one
    symbols: list[str] = []


class Past(BaseModel):
    at: datetime
    actual: float
    forecast: float | None
    text: str  # as they are shown
    forecast_text: str | None


class Moves(BaseModel):
    count: int
    average: float  # percent
    up: int  # how many times the price rose


class Reaction(BaseModel):
    symbol: str
    typical: float  # the size of the move in the hour after it, in percent
    usual: float | None  # and in the same hour of the days around it
    higher: Moves | None  # when the figure was above the forecast
    lower: Moves | None


class Note(BaseModel):
    urdu: str
    english: str
    model: str = ""  # that wrote it


class Details(BaseModel):
    event: Event
    period: date | None = None
    past: list[Past] = []  # the oldest first
    reactions: list[Reaction] = []
    note: Note | None = None
    url: str | None = None


def show(value: float | None, unit: str, multiplier: str, digits: int) -> str | None:
    """3.4 -> "3.4%", 184.0 thousand -> "184 K" """
    if value is None:
        return None
    text = f"{abs(value):,.{digits}f}"
    if unit != "percent" and "." in text:
        text = text.rstrip("0").rstrip(".")
    sign = "-" if value < 0 and text.strip("0.,") else ""
    money = "$" if unit == "usd" else ""
    end = "%" if unit == "percent" else ""
    if symbol := SYMBOLS.get(multiplier):
        end = f" {symbol}{end}"
    return f"{sign}{money}{text}{end}"


def _surprise(row: asyncpg.Record) -> str | None:
    if row["actual"] is None or row["forecast"] is None:
        return None
    difference = round(row["actual"] - row["forecast"], 9)
    text = show(difference, row["unit"], row["multiplier"], row["digits"])
    return f"+{text}" if difference > 0 else text


# MetaTrader judges only what it knows itself. When the result or the forecast came from somewhere
# else, its older judgements tell whether a high number is good for the currency. They agree in 585
# of 589 events. At least five of them are needed.
AGREED = 0.95

VALUES = (
    "SELECT v.id, v.event_id, v.event_time, v.period, v.impact,"
    " coalesce(v.forecast, g.forecast) AS forecast, g.source AS guessed,"
    " coalesce(v.revised_previous, v.previous) AS previous,"
    " coalesce(v.actual, f.actual) AS actual, f.source AS filled, e.country, e.currency, e.name,"
    " e.type, e.time_mode, e.unit, e.multiplier, e.digits, e.importance, e.source_url,"
    " CASE WHEN v.impact = 'na' AND (f.actual IS NOT NULL OR g.forecast IS NOT NULL) THEN ("
    "SELECT CASE WHEN count(*) >= 5 THEN avg(sign(h.actual - h.forecast)"
    " * CASE h.impact WHEN 'positive' THEN 1 ELSE -1 END) END FROM calendar_values h"
    " WHERE h.event_id = v.event_id AND h.impact <> 'na' AND h.actual <> h.forecast)"
    " END AS higher_is_good"
    " FROM calendar_values v JOIN calendar_events e ON e.id = v.event_id"
    " LEFT JOIN calendar_fills f ON f.value_id = v.id"
    " LEFT JOIN calendar_forecasts g ON g.value_id = v.id AND v.forecast IS NULL"
)


def _effect(row: asyncpg.Record) -> str | None:
    """Whether the result is good for the currency."""
    if row["impact"] != "na":
        return row["impact"]
    usual, actual, forecast = row["higher_is_good"], row["actual"], row["forecast"]
    if usual is None or abs(usual) < AGREED or None in (actual, forecast) or actual == forecast:
        return None
    return "positive" if (actual > forecast) == (usual > 0) else "negative"


def _release(row: asyncpg.Record) -> Event:
    shape = row["unit"], row["multiplier"], row["digits"]
    source = "MetaTrader 5"
    if row["filled"]:
        source += f", result from {row['filled']}"
    if row["guessed"]:
        source += f", forecast from {row['guessed']}"
    importance = "medium" if row["importance"] == "moderate" else row["importance"]
    return Event(
        id=f"v{row['id']}",
        at=row["event_time"],
        whole_day=row["time_mode"] == "date" and row["event_time"].time() == time(),
        tentative=row["time_mode"] == "tentative",
        kind={"indicator": "release", "event": "event", "holiday": "holiday"}[row["type"]],
        currency=row["currency"],
        countries=[row["country"]],
        title=row["name"],
        importance=importance,
        actual=show(row["actual"], *shape),
        forecast=show(row["forecast"], *shape),
        previous=show(row["previous"], *shape),
        surprise=_surprise(row),
        effect=_effect(row),
        source=source,
    )


def _factory(row: asyncpg.Record) -> Event:
    return Event(
        id=f"f{row['id']}",
        at=row["event_time"],
        kind="event" if row["forecast"] is None and row["previous"] is None else "release",
        currency=row["currency"],
        title=row["title"],
        importance=row["impact"],
        forecast=row["forecast"],
        previous=row["previous"],
        source="Forex Factory, which gives no results",
    )


HOURS = {"bmo": ", before the market opens", "amc": ", after the market closes"}


def _earnings(row: asyncpg.Record) -> Event:
    figures = row["figures"]

    def dollars(value: float | None) -> str | None:
        return None if value is None else f"${value:,.2f}".replace("$-", "-$")

    actual, estimate = figures.get("epsActual"), figures.get("epsEstimate")
    both = actual is not None and estimate is not None
    company = row["name"].removesuffix(" CFD")  # as brokers call them
    return Event(
        id=f"e{row['instrument_id']}-{figures['year']}-{figures['quarter']}",
        at=datetime.combine(date.fromisoformat(figures["date"]), time(), UTC),
        whole_day=True,
        kind="earnings",
        currency="USD",
        title=f"{company} earnings{HOURS.get(figures.get('hour') or '', '')}",
        importance="high",
        actual=dollars(actual),
        forecast=dollars(estimate),
        surprise=f"{actual - estimate:+.2f}" if both else None,
        source="Finnhub. The figure is the profit per share",
        symbols=[row["symbol"]],
    )


def _market_day(row: asyncpg.Record) -> Event:
    early = row["closes"] is not None
    at = datetime.combine(row["day"], row["closes"] or time(), NEW_YORK if early else UTC)
    title = f"US stock market closes early, at {row['closes']:%H:%M} in New York" if early else ""
    return Event(
        id=f"m{row['day']}",
        at=at.astimezone(UTC),
        whole_day=not early,
        kind="market",
        currency="USD",
        countries=["US"],
        title=f"{title or 'US stock market is closed'} ({row['name']})",
        source="Finnhub",
    )


def _once(rows: list[asyncpg.Record]) -> list[asyncpg.Record]:
    """Without second entries: MetaTrader has the Swiss rate decisions again half an hour later."""
    first: dict[int, datetime] = {}
    kept = []
    for row in sorted(rows, key=lambda r: r["event_time"]):
        before = first.setdefault(row["event_id"], row["event_time"])
        again = timedelta(0) < row["event_time"] - before < AGAIN
        if row["type"] != "indicator" or row["period"] or not again:
            first[row["event_id"]] = row["event_time"]
            kept.append(row)
    return kept


def _join_holidays(events: list[Event]) -> list[Event]:
    """One line for a holiday that several countries have."""
    joined: dict[tuple[Any, ...], Event] = {}
    for event in events:
        key = (event.at, event.currency, event.title) if event.kind == "holiday" else (event.id,)
        if key in joined:
            joined[key].countries += event.countries
        else:
            joined[key] = event
    return list(joined.values())


async def between(
    db: asyncpg.Pool,
    start: datetime,
    end: datetime,
    important: list[str] | None = None,
    medium: bool = False,
) -> list[Event]:
    """Everything in the calendar between two times, the earliest first.

    With currencies, only their events of high importance and their holidays, and with `medium`
    those of medium importance too.
    """
    # MetaTrader calls medium "moderate".
    theirs = ["high", "moderate"] if medium else ["high"]
    others = ["high", "medium"] if medium else ["high"]
    values = await db.fetch(
        f"{VALUES} WHERE v.event_time >= $1 AND v.event_time < $2 AND v.gone_at IS NULL"
        " AND ($3::text[] IS NULL OR (e.currency = ANY($3)"
        "  AND (e.importance = ANY($4::text[]) OR e.type = 'holiday')))",
        start,
        end,
        important,
        theirs,
    )
    # Its names are different, so an event counts as the same when currency and minute are.
    factory = await db.fetch(
        "SELECT x.* FROM econ_events x WHERE source = 'forexfactory' AND event_time >= $1"
        " AND event_time < $2 AND impact <> 'holiday' AND gone_at IS NULL AND NOT EXISTS ("
        "  SELECT FROM calendar_values v JOIN calendar_events e ON e.id = v.event_id"
        "  WHERE v.event_time = x.event_time AND e.currency = x.currency AND v.gone_at IS NULL)"
        " AND ($3::text[] IS NULL OR (currency = ANY($3) AND impact = ANY($4::text[])))",
        start,
        end,
        important,
        others,
    )
    # A date can move, so the newest copy that has a quarter counts.
    earnings = await db.fetch(
        "SELECT * FROM (SELECT DISTINCT ON (i.id, n->>'year', n->>'quarter') i.id AS instrument_id,"
        "   i.symbol, i.name, n AS figures FROM company_figures c"
        "  JOIN instruments i ON i.id = c.instrument_id"
        "  CROSS JOIN jsonb_array_elements(c.figures->'next_earnings') n"
        "  WHERE i.in_watchlist ORDER BY i.id, n->>'year', n->>'quarter', c.day DESC) q"
        " WHERE (figures->>'date')::date >= $1 AND (figures->>'date')::date < $2",
        start.date(),
        end.date(),
    )
    days = await db.fetch(
        "SELECT * FROM market_days WHERE day >= $1 AND day < $2", start.date(), end.date()
    )
    events = [_release(r) for r in _once(values)] + [_factory(r) for r in factory]
    events += [_earnings(r) for r in earnings] + [_market_day(r) for r in days]
    order = {"high": 0, "medium": 1, "low": 2, "none": 3}
    return sorted(
        _join_holidays(events),
        key=lambda e: (e.at, not e.whole_day, e.currency, order[e.importance], e.title),
    )


async def details(db: asyncpg.Pool, event_id: str) -> Details | None:
    kind, number = event_id[:1], event_id[1:]
    if kind == "f" and number.isdigit():
        row = await db.fetchrow("SELECT * FROM econ_events WHERE id = $1", int(number))
        if row is None:
            return None
        event = _factory(row)
        return Details(event=event, note=await note(db, event.currency, event.title))
    if kind != "v" or not number.isdigit():
        return None
    row = await db.fetchrow(f"{VALUES} WHERE v.id = $1", int(number))
    if row is None:
        return None
    event = _release(row)
    rows = await db.fetch(
        f"{VALUES} WHERE v.event_id = $1 AND v.event_time <= $2 AND v.gone_at IS NULL"
        " AND coalesce(v.actual, f.actual) IS NOT NULL ORDER BY v.event_time DESC LIMIT $3",
        row["event_id"],
        max(row["event_time"], datetime.now(UTC)),
        LAST,
    )
    past = [
        Past(
            at=r["event_time"],
            actual=r["actual"],
            forecast=r["forecast"],
            text=show(r["actual"], r["unit"], r["multiplier"], r["digits"]) or "",
            forecast_text=show(r["forecast"], r["unit"], r["multiplier"], r["digits"]),
        )
        for r in reversed(rows)
    ]
    return Details(
        event=event,
        period=row["period"],
        past=past,
        reactions=[] if event.whole_day else await reactions(db, past),
        note=await note(db, event.currency, event.title),
        url=row["source_url"] or None,
    )


def start_of_candle(at: datetime) -> datetime:
    return at - (at - datetime.min.replace(tzinfo=UTC)) % CANDLE


async def reactions(db: asyncpg.Pool, past: list[Past]) -> list[Reaction]:
    """How far the prices of the watchlist moved in the hour after each release."""
    starts = [start_of_candle(p.at) for p in past]
    around = {s + timedelta(days=d) for s in starts for d in (-2, -1, 1, 2)} - set(starts)
    ends = REACTION - CANDLE  # the last candle of the hour starts then
    wanted = {*starts, *around}
    # Both candles in one read. A join of the table with itself takes seconds with all the history.
    rows = await db.fetch(
        "SELECT i.symbol, c.ts, c.bid_open, c.bid_close FROM instruments i"
        " JOIN candles c ON c.instrument_id = i.id AND c.timeframe = '15m' AND c.ts = ANY($1)"
        " WHERE i.in_watchlist ORDER BY i.sort_order",
        list(wanted | {t + ends for t in wanted}),
    )
    candles: dict[str, dict[datetime, tuple[float, float]]] = {}
    for symbol, ts, opened, closed in rows:
        candles.setdefault(symbol, {})[ts] = (opened, closed)
    moves = {
        symbol: {
            t: (by_time[t + ends][1] / by_time[t][0] - 1) * 100
            for t in wanted
            if t in by_time and t + ends in by_time and by_time[t][0] > 0
        }
        for symbol, by_time in candles.items()
    }
    found = []
    for symbol, by_time in moves.items():
        after = [(p, by_time[s]) for p, s in zip(past, starts, strict=True) if s in by_time]
        if len(after) < FEWEST:
            continue
        others = [abs(by_time[t]) for t in around if t in by_time]
        judged = [(p, m) for p, m in after if p.forecast is not None]
        found.append(
            Reaction(
                symbol=symbol,
                typical=median(abs(m) for _, m in after),
                usual=median(others) if len(others) >= FEWEST else None,
                higher=_average([m for p, m in judged if p.actual > (p.forecast or 0)]),
                lower=_average([m for p, m in judged if p.actual < (p.forecast or 0)]),
            )
        )
    return found


def _average(moves: list[float]) -> Moves | None:
    if len(moves) < FEWEST:
        return None
    return Moves(count=len(moves), average=sum(moves) / len(moves), up=sum(m > 0 for m in moves))


async def note(db: asyncpg.Pool, currency: str, name: str) -> Note | None:
    row = await db.fetchrow(
        "SELECT urdu, english, model FROM calendar_notes WHERE currency = $1 AND name = $2",
        currency,
        name,
    )
    return Note(**row) if row else None


JOB = "Texts about calendar events"
PATIENCE = 20.0  # seconds: somebody looks at the screen
INSTRUCTIONS = """\
You explain economic calendar events to a trader who reads Urdu and is still learning.
For the event given, write the same explanation twice, 3 or 4 short sentences each:
- "urdu": in simple everyday Urdu, in the Urdu alphabet (اردو رسم الخط). Never write Roman Urdu.
  Only names, tickers and words such as Fed, CPI and GDP stay in English letters.
- "english": in simple English.
First say what is measured or what happens, and who publishes it: by its name, not its website.
Then explain step by step how a
figure above the forecast usually changes interest rates and that currency, and so gold and share
prices, and that a figure below it usually does the opposite. Stocks of oil or gas are different:
they move the price of oil or gas, and hardly the currency. If it is a speech, an auction or a
meeting, explain what traders look for in it. If it rarely moves prices, say so.
Do not give numbers of past or coming releases: you may not know them. Say that prices can also
react differently, because nobody knows the future. Never tell the reader to buy or sell."""

SCHEMA = {
    "type": "object",
    "properties": {"urdu": {"type": "string"}, "english": {"type": "string"}},
    "required": ["urdu", "english"],
}


async def write_note(client: httpx.AsyncClient, key: str, event: Event, about: str) -> Note:
    """Ask the free models for this job, one after the other."""
    question = {
        "event": event.title,
        "country": event.countries or None,
        "currency": event.currency,
        "website_of_publisher": re.sub(r"^https?://", "", about).strip("/") or None,
    }
    body = {
        "system_instruction": INSTRUCTIONS,
        "input": json.dumps(question, ensure_ascii=False),
        "response_format": {"type": "text", "mime_type": "application/json", "schema": SCHEMA},
        "store": False,
    }
    problem: Exception = Unreadable("Google gave no explanation. Please try again.")
    for model in PLAN.models("events"):
        thinking = {"generation_config": {"thinking_level": model.thinking}}
        try:
            answer = await ask_google(
                client, key, model, JOB, Rank.CLICK, body | thinking, longest=PATIENCE
            )
            written = Note.model_validate_json(text_of(answer))
            if not URDU.search(written.urdu) or FOREIGN.search(written.urdu):
                raise Unreadable("The explanation was not in Urdu. Please try again.")
        except ValidationError:
            continue
        except Exception as exc:
            problem = exc
        else:
            written.model = model.id
            return written
    raise problem


async def save_note(db: asyncpg.Pool, event: Event, written: Note) -> None:
    await db.execute(
        "INSERT INTO calendar_notes VALUES ($1, $2, $3, $4, $5, now())"
        " ON CONFLICT (currency, name) DO UPDATE SET urdu = $3, english = $4, model = $5,"
        " written_at = now()",
        event.currency,
        event.title,
        written.urdu,
        written.english,
        written.model,
    )
