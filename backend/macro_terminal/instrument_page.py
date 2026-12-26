"""The card and the small page of an instrument, also of one that is not in the watchlist.

What is not in the watchlist is asked from MetaTrader 5 and Finnhub, and not stored.
"""

import asyncio
import time
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from typing import Any, NamedTuple

import asyncpg
import httpx
from pydantic import BaseModel

from . import agenda, charts, credentials
from .candles import Candle
from .credentials import PROVIDERS
from .events import Event, between
from .figures import AHEAD, URL
from .news_tags import Known
from .prices import Look, Offered, Prices

YEAR = timedelta(days=365)
SMALL_CHART = "15m"
CARD_DAYS = 7  # of news, for the sentiment on the card
PAGE_DAYS = 30
COMING = timedelta(days=21)
MOST_COMING = 6
KEEP_FIGURES = 6 * 3600.0  # seconds
MOST_KEPT = 50
MILLION = 1_000_000


class NextEarnings(BaseModel):
    day: date
    when: str  # "before the market opens", or nothing
    estimate: float | None  # earnings per share


class Card(BaseModel):
    symbol: str  # our name, or the broker's when it is not in the watchlist
    offered_as: str | None  # the broker's name, with which it can be added
    name: str
    asset_class: str
    price_decimals: int
    watched: bool
    price: float | None
    ask: float | None
    points: float | None  # since yesterday's close
    percent: float | None
    time: datetime | None
    open: float | None
    high: float | None
    low: float | None
    volume: float | None  # of today: how often the price changed
    year_low: float | None
    year_high: float | None
    today: list[charts.Bar]
    mood: float | None  # the average of our ratings of the last days
    news: int  # that were rated in these days
    next_earnings: NextEarnings | None


class MoodDay(BaseModel):
    day: date
    mood: float | None
    news: int


class Page(BaseModel):
    days: list[charts.Bar]  # daily candles
    moods: list[MoodDay]  # one for each day, the oldest first
    coming: list[Event]


class CompanyFigures(BaseModel):
    company: str
    industry: str
    currency: str
    market_value: float | None
    pe: float | None
    forward_pe: float | None
    earnings_per_share: float | None
    gross_margin: float | None
    net_margin: float | None
    sales_growth: float | None  # of the last 12 months, in percent
    dividend: float | None
    beta: float | None
    buy: int
    hold: int
    sell: int
    analysts_of: date | None
    last_actual: float | None
    last_estimate: float | None
    last_quarter: str
    next_earnings: NextEarnings | None
    taken_at: datetime


class Unknown(Exception):
    """There is no such instrument."""


class _About(NamedTuple):
    known: Known
    decimals: int
    watched: bool
    offer: Offered | None


async def _find(db: asyncpg.Pool, prices: Prices, symbol: str, *, watched: bool) -> _About:
    if watched:
        row = await db.fetchrow(
            "SELECT id, symbol, name, asset_class, price_decimals FROM instruments"
            " WHERE symbol = $1 AND in_watchlist",
            symbol,
        )
        if row is None:
            raise Unknown
        known = Known(row["id"], row["symbol"], row["name"], row["asset_class"])
        return _About(known, row["price_decimals"], True, None)
    offer = next((o for o in prices.offered if o.symbol == symbol), None)
    if offer is None:
        raise Unknown
    known = Known(0, offer.symbol, offer.name, offer.asset_class)
    return _About(known, offer.price_decimals, False, offer)


def _bars(candles: Iterable[Candle]) -> list[charts.Bar]:
    return [
        charts.Bar(int(c.ts.timestamp()), c.open, c.high, c.low, c.close, c.volume) for c in candles
    ]


async def _stored(
    db: asyncpg.Pool, known: Known, timeframe: charts.Timeframe, limit: int
) -> list[charts.Bar]:
    row = await db.fetchrow(
        "SELECT id, symbol, asset_class FROM instruments WHERE id = $1", known.id
    )
    return (await charts.page(db, row, timeframe, None, limit)).bars


async def card(db: asyncpg.Pool, prices: Prices, symbol: str, *, watched: bool) -> Card:
    about = await _find(db, prices, symbol, watched=watched)
    look = await _look(db, prices, about)
    days, day = look.days, look.days[-1] if look.days else None
    # Without a price of today, such as on a Sunday, it shows the last day that had one.
    last_year = [d for d in days if d.time > time.time() - YEAR.total_seconds()]
    points = None
    if look.price is not None and look.percent is not None:
        points = round(look.price - look.price / (1 + look.percent / 100), about.decimals)
    [mood] = await _moods(db, about, CARD_DAYS, whole=True)
    earnings = None
    if about.watched and about.known.us_ticker and (row := await _saved_figures(db, about.known)):
        earnings = _next_earnings(row["figures"])
    return Card(
        symbol=about.known.symbol,
        offered_as=about.offer.symbol if about.offer else None,
        name=about.known.name,
        asset_class=about.known.asset_class,
        price_decimals=about.decimals,
        watched=about.watched,
        price=look.price,
        ask=look.ask,
        points=points,
        percent=look.percent,
        time=look.time,
        open=day and day.open,
        high=day and day.high,
        low=day and day.low,
        volume=day and day.volume,
        year_low=min((d.low for d in last_year), default=None),
        year_high=max((d.high for d in last_year), default=None),
        today=[b for b in look.minutes if day is None or b.time >= day.time],
        mood=mood.mood,
        news=mood.news,
        next_earnings=earnings,
    )


class _Seen(NamedTuple):
    price: float | None
    ask: float | None
    percent: float | None
    time: datetime | None
    days: list[charts.Bar]
    minutes: list[charts.Bar]


async def _look(db: asyncpg.Pool, prices: Prices, about: _About) -> _Seen:
    if not about.watched:
        look: Look = await prices.look(about.known.symbol)
        return _Seen(
            look.bid, look.ask, look.change_pct, look.time, _bars(look.days), _bars(look.minutes)
        )
    days = await _stored(db, about.known, "1d", 270)
    minutes = await _stored(db, about.known, SMALL_CHART, 100)
    quote = next((q for q in prices.snapshot().quotes if q.symbol == about.known.symbol), None)
    if quote is None:
        price = days[-1].close if days else None
        return _Seen(price, None, None, None, days, minutes)
    return _Seen(quote.bid, quote.ask, quote.change_pct, quote.time, days, minutes)


async def page(db: asyncpg.Pool, prices: Prices, symbol: str, *, watched: bool) -> Page:
    about = await _find(db, prices, symbol, watched=watched)
    instrument = agenda.Instrument(symbol=about.known.symbol, asset_class=about.known.asset_class)
    now = datetime.now(UTC)
    events = await between(db, now, now + COMING, sorted(instrument.currencies))
    coming = [e for e in events if agenda.moves(instrument, e) and not e.actual]
    return Page(
        days=(await _look(db, prices, about)).days,
        moods=await _moods(db, about, PAGE_DAYS),
        coming=[group[0] for group in agenda.moments(coming)[:MOST_COMING]],
    )


async def _moods(
    db: asyncpg.Pool, about: _About, days: int, *, whole: bool = False
) -> list[MoodDay]:
    """The average rating of each day. `whole` makes one of all days."""
    if about.watched:
        source = (
            "SELECT n.published_at AS at, t.sentiment AS mood FROM news_instruments t"
            " JOIN news n ON n.id = t.news_id WHERE t.instrument_id = $1::int AND t.direct"
        )
        value: Any = about.known.id
    else:  # there is only the rating of the news itself
        source = (
            "SELECT n.published_at AS at, n.sentiment AS mood FROM news_links l"
            " JOIN news_symbols s USING (symbol) JOIN news n ON n.id = l.news_id"
            " WHERE $1::text = ANY(s.same) AND n.rated_at IS NOT NULL"
        )
        value = about.known.symbol
    today = datetime.now(UTC).date()
    first = today - timedelta(days=days - 1)
    rows = await db.fetch(
        "SELECT (at AT TIME ZONE 'UTC')::date AS day, avg(mood) AS mood, count(*)::int AS news"  # noqa: S608
        f" FROM ({source}) x WHERE mood IS NOT NULL AND at >= $2 GROUP BY 1",
        value,
        datetime.combine(first, datetime.min.time(), UTC),
    )
    if whole:
        news = sum(r["news"] for r in rows)
        mood = sum(r["mood"] * r["news"] for r in rows) / news if news else None
        return [MoodDay(day=today, mood=mood, news=news)]
    found = {r["day"]: r for r in rows}
    listed = [first + timedelta(days=n) for n in range(days)]
    return [
        MoodDay(day=d, mood=found[d]["mood"], news=found[d]["news"])
        if d in found
        else MoodDay(day=d, mood=None, news=0)
        for d in listed
    ]


# ---------------------------------------------------------------- the company
async def _saved_figures(db: asyncpg.Pool, known: Known) -> asyncpg.Record | None:
    return await db.fetchrow(
        "SELECT taken_at, figures FROM company_figures WHERE instrument_id = $1"
        " ORDER BY day DESC LIMIT 1",
        known.id,
    )


_kept: dict[str, tuple[float, CompanyFigures | None]] = {}  # by ticker, for a few hours


async def company(
    db: asyncpg.Pool,
    prices: Prices,
    symbol: str,
    *,
    watched: bool,
    transport: httpx.AsyncBaseTransport | None = None,
) -> CompanyFigures | None:
    """None for what is not a company of an American exchange."""
    about = await _find(db, prices, symbol, watched=watched)
    if (ticker := about.known.us_ticker) is None:
        return None
    if about.watched and (row := await _saved_figures(db, about.known)):
        return _shown(row["figures"], row["taken_at"])
    kept = _kept.get(ticker)
    if kept and kept[0] > time.monotonic():
        return kept[1]
    found = await _ask(ticker, transport)
    if len(_kept) >= MOST_KEPT:
        _kept.clear()
    _kept[ticker] = time.monotonic() + KEEP_FIGURES, found
    return found


async def _ask(ticker: str, transport: httpx.AsyncBaseTransport | None) -> CompanyFigures | None:
    saved = await asyncio.to_thread(credentials.read, PROVIDERS["finnhub"])
    if saved is None:
        return None
    today = datetime.now(UTC).date()
    headers = {"X-Finnhub-Token": saved["api_key"]}
    questions = [
        ("stock/metric", {"metric": "all"}),
        ("stock/profile2", {}),
        ("stock/recommendation", {}),
        ("stock/earnings", {}),
        ("calendar/earnings", {"from": str(today), "to": str(today + AHEAD)}),
    ]
    answers = []
    async with httpx.AsyncClient(
        base_url=URL, headers=headers, timeout=15, transport=transport
    ) as client:
        for path, params in questions:
            response = await client.get(path, params={"symbol": ticker, **params})
            response.raise_for_status()
            answers.append(response.json())
    ratios, profile, analysts, earnings, coming = answers
    if not (ratios or {}).get("metric"):
        return None
    figures = {
        "ratios": ratios["metric"],
        "profile": profile,
        "analysts": (analysts or [])[:1],
        "earnings": earnings,
        "next_earnings": (coming or {}).get("earningsCalendar") or [],
    }
    return _shown(figures, datetime.now(UTC))


WHEN = {"bmo": "before the market opens", "amc": "after the market closes"}


def _next_earnings(figures: dict[str, Any]) -> NextEarnings | None:
    today = str(datetime.now(UTC).date())
    coming = [e for e in figures.get("next_earnings") or [] if (e.get("date") or "") >= today]
    if not coming:
        return None
    first = min(coming, key=lambda e: e["date"])
    return NextEarnings(
        day=first["date"], when=WHEN.get(first.get("hour"), ""), estimate=first.get("epsEstimate")
    )


def _shown(figures: dict[str, Any], taken_at: datetime) -> CompanyFigures:
    ratios, profile = figures.get("ratios") or {}, figures.get("profile") or {}
    analysts = (figures.get("analysts") or [{}])[0]
    last = (figures.get("earnings") or [{}])[0]
    value = profile.get("marketCapitalization") or ratios.get("marketCapitalization")
    quarter = f"Q{last['quarter']} {last['year']}" if last.get("quarter") else ""
    return CompanyFigures(
        company=profile.get("name") or "",
        industry=profile.get("finnhubIndustry") or "",
        currency=profile.get("currency") or "USD",
        market_value=value * MILLION if value else None,
        pe=ratios.get("peTTM"),
        forward_pe=ratios.get("forwardPE"),
        earnings_per_share=ratios.get("epsTTM"),
        gross_margin=ratios.get("grossMarginTTM"),
        net_margin=ratios.get("netProfitMarginTTM"),
        sales_growth=ratios.get("revenueGrowthTTMYoy"),
        dividend=ratios.get("currentDividendYieldTTM"),
        beta=ratios.get("beta"),
        buy=(analysts.get("buy") or 0) + (analysts.get("strongBuy") or 0),
        hold=analysts.get("hold") or 0,
        sell=(analysts.get("sell") or 0) + (analysts.get("strongSell") or 0),
        analysts_of=analysts.get("period"),
        last_actual=last.get("actual"),
        last_estimate=last.get("estimate"),
        last_quarter=quarter,
        next_earnings=_next_earnings(figures),
        taken_at=taken_at,
    )
