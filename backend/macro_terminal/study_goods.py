"""What the models see of gold, silver, oil and natural gas.

IC Markets has no prices before March 2023, which is too short to learn from. So the models learn
from the older history, and are then asked about the prices of IC Markets, each source in series of
its own. Of the older history, gold and silver are spot prices of MetaQuotes, whose day ends at
17:00 in New York, as that of IC Markets does. Oil and gas are futures from Yahoo, whose day ends
with the settlement at 14:30. Everything else counts only from the moment that it was known at that
hour.
"""

import warnings
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta
from typing import NamedTuple
from zoneinfo import ZoneInfo

import asyncpg
import numpy as np

from . import study_facts
from .study_facts import FactSet, Series, Table, ago, own_facts, returns, rolling
from .study_markets import GOODS as MARKET

SPOT, FUTURES = "spot", "futures"  # one price, or one contract after another
NEW_YORK = ZoneInfo("America/New_York")
BEGINNING = date(2006, 1, 1)
ENOUGH = 300  # days of prices. Some facts look back 250
SAME = 1e-6  # as a part of the price
TOO_OLD = 10  # days. A daily number is not used longer than this, and a weekly one twice as long
SEASONS = 5  # earlier years that show what is usual in this week


class Good(NamedTuple):
    group: str
    name: str
    broker: str  # its name at IC Markets
    source: str  # of the older history, in `instruments`
    futures: str  # its code in the reports of the CFTC
    stocks: str | None = None  # the weekly report of the EIA
    report: str | None = None


OIL, GAS = "EIA Crude Oil Stocks Change", "EIA Natural Gas Storage Change"  # weekly
GOODS = {
    "GOLD": Good("metals", "Gold", "XAUUSD", "GOLD.MQ", "088691"),
    "SILVER": Good("metals", "Silver", "XAGUSD", "SILVER.MQ", "084691"),
    "WTI": Good("energy", "WTI crude oil", "XTIUSD", "WTI.YAHOO", "067651", OIL),
    "BRENT": Good("energy", "Brent crude oil", "XBRUSD", "BRENT.YAHOO", "06765T", OIL),
    "XNGUSD": Good("energy", "Natural gas", "XNGUSD", "XNGUSD.YAHOO", "023651", GAS),
}
FACTORS = (  # what must have been read before a prediction
    *(("factor", s) for s in ("VIX", "CREDIT", "DXY", "US10Y", "US3M")),
    *(("index", "US500"), ("home", "HG=F")),
)
CLOSES = {"metals": time(17), "energy": time(14, 30)}  # in New York
# When the CFTC or its traders were weeks late, so the usual day of release does not hold.
LATE_REPORTS = (
    (date(2013, 10, 4), date(2013, 11, 15)),
    (date(2018, 12, 28), date(2019, 3, 15)),
    (date(2023, 2, 3), date(2023, 3, 31)),
    (date(2025, 10, 3), date(2026, 1, 31)),
)
RELEASED = np.timedelta64(6, "D")  # after the day of the report, usually after three

_SHARED = {
    "trend": study_facts.GROUPS["trend"],
    "day": study_facts.GROUPS["day"],
    "calm": study_facts.GROUPS["calm"],
    "market": "shares_5 fear fear_5 copper_5 credit_5",
    "rates": "dollar_1 dollar_5 dollar_20 yield_1 yield_5 yield_20 curve",
    "funds": "funds funds_4 funds_place",
    "dates": "weekday month_turn to_fed to_jobs to_inflation",
}
_OWN = {
    "metals": "real_5 real_20 inflation_5 inflation_20 ratio_20 ratio_place own_fear own_fear_5",
    "energy": (
        "stocks_1 stocks_8 to_stocks spread spread_5 other_5 summer spring own_fear own_fear_5"
    ),
}
_TECHNICAL = {
    "metals": "adx atr rsi above_100 averages vwap",
    "energy": "adx atr rsi above_100 averages",
}
_SIZES = (
    *study_facts.GROUPS["calm"].split(),
    *("fear", "fear_5", "own_fear", "own_fear_5", "to_fed", "to_jobs", "to_inflation"),
)


def _fact_set(group: str) -> FactSet:
    groups = _SHARED | {"own": _OWN[group], "technical": _TECHNICAL[group]}
    sizes = _SIZES + (("to_stocks", "summer", "spring") if group == "energy" else ())
    return FactSet(groups, (*sizes, "adx", "atr"))


FACTS = {group: _fact_set(group) for group in CLOSES}


# ---------------------------------------------------------------------- when a contract ends
def _nth(year: int, month: int, weekday: int, n: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def _good_friday(year: int) -> date:
    """Two days before Easter (the rule of Meeus, Jones and Butcher)."""
    a, (b, c) = year % 19, divmod(year, 100)
    e = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    f = (32 + 2 * (b % 4) + 2 * (c // 4) - e - c % 4) % 7
    month, day = divmod(e + f - 7 * ((a + 11 * e + 22 * f) // 451) + 114, 31)
    return date(year, month, day + 1) - timedelta(days=2)


def _observed(day: date) -> date:
    return day + timedelta(days={5: -1, 6: 1}.get(day.weekday(), 0))


def _holidays(year: int) -> list[date]:
    found = [_observed(date(year, m, d)) for m, d in ((1, 1), (7, 4), (12, 25))]
    found += [_nth(year, 1, 0, 3), _nth(year, 2, 0, 3), _nth(year, 9, 0, 1), _nth(year, 11, 3, 4)]
    memorial = _nth(year, 6, 0, 1) - timedelta(days=7)
    juneteenth = [_observed(date(year, 6, 19))] if year >= 2022 else []
    return [*found, _good_friday(year), memorial, *juneteenth]


def _business_day(day: date, step: int, roll: str = "backward") -> np.datetime64:
    closed = [h for y in (day.year - 1, day.year, day.year + 1) for h in _holidays(y)]
    return np.busday_offset(np.datetime64(day), step, roll=roll, holidays=closed)


def last_day(symbol: str, year: int, month: int) -> np.datetime64:
    """The last day of the futures that end in, or just before, this month."""
    first = date(year, month, 1)
    if symbol == "WTI":
        return _business_day(date(year, month, 25), -3)
    if symbol == "XNGUSD":
        return _business_day(first, -3, "forward")
    if first >= date(2016, 2, 1):  # Brent
        return _business_day(first, -1, "forward")
    return _business_day(first - timedelta(days=15), 0)


def _contract(symbol: str, days: np.ndarray) -> np.ndarray:
    """A number for the contract of each day. It changes on the day after the last one."""
    first, last = (d.astype(object).year for d in (days[0], days[-1]))
    ends = sorted(last_day(symbol, y, m) for y in range(first, last + 2) for m in range(1, 13))
    return np.searchsorted(np.array(ends), days, side="left")


def one_path(s: Series) -> tuple[Series, np.ndarray]:
    """Futures as one series without the jumps between contracts, and the days whose move is
    not known.

    On its first day, a contract is compared with its own opening price. A contract that fell to
    zero, as that of oil in April 2020, is left out from there: such a move has no logarithm.
    """
    if s.kind != FUTURES or not len(s.day):
        return s, np.zeros(len(s.day), bool)
    contract = _contract(s.symbol, s.day)
    keep, lost = np.ones(len(s.day), bool), set()
    for at in np.flatnonzero((s.close <= 0) | (s.low <= 0) | (s.open <= 0)):
        keep[(contract == contract[at]) & (np.arange(len(keep)) >= at)] = False
        lost.add(contract[at])
    cut = [getattr(s, k)[keep] for k in ("open", "high", "low", "close", "volume", "dividend")]
    day, contract, (start, *_, close, _, _) = s.day[keep], contract[keep], cut
    if not len(day):
        return Series(s.symbol, s.kind, day, *cut), np.zeros(0, bool)
    new = np.r_[False, np.diff(contract) > 0]
    factor = np.ones(len(day))
    where = np.flatnonzero(new)
    factor[where] = close[where - 1] / start[where]
    factor = np.cumprod(factor)
    before = np.r_[contract[0], contract[:-1]]
    gone = np.array(sorted(lost), int)  # was any of them between this contract and the last one?
    passed = np.searchsorted(gone, contract) > np.searchsorted(gone, before)
    return Series(s.symbol, s.kind, day, *(p * factor for p in cut[:4]), *cut[4:]), new & passed


# ---------------------------------------------------------------------- technical indicators
def _smooth(values: np.ndarray, share: float, first: int) -> np.ndarray:
    """An exponential average. NaN for the first days, which know too little."""
    result = np.empty(len(values))
    last = values[0] if len(values) else 0.0
    for i, value in enumerate(values):
        last += share * (value - last)
        result[i] = last
    result[:first] = np.nan
    return result


@np.errstate(divide="ignore", invalid="ignore")
def technical_facts(s: Series) -> dict[str, np.ndarray]:
    """Of prices without dividends. All are the same whatever the size of the price."""
    n = 14
    usual = np.maximum(rolling(returns(s), 60, np.std), 1e-5)
    before = np.r_[s.close[:1], s.close[:-1]]
    change = s.close - before
    up, down = (_smooth(np.maximum(side, 0), 1 / n, n) for side in (change, -change))
    higher = s.high - np.r_[s.high[:1], s.high[:-1]]
    lower = np.r_[s.low[:1], s.low[:-1]] - s.low
    true_range = _smooth(np.maximum(s.high, before) - np.minimum(s.low, before), 1 / n, 0)
    plus = _smooth(np.where((higher > lower) & (higher > 0), higher, 0), 1 / n, 0) / true_range
    minus = _smooth(np.where((lower > higher) & (lower > 0), lower, 0), 1 / n, 0) / true_range
    direction = np.nan_to_num(np.abs(plus - minus) / (plus + minus))
    path = np.log(s.close)
    fast, slow = (_smooth(path, 2 / (k + 1), k) for k in (50, 200))
    atr = np.log(true_range / s.close / usual)
    atr[:n] = np.nan
    return {
        "adx": 100 * _smooth(direction, 1 / n, 2 * n),
        "atr": atr,
        "rsi": 100 * up / (up + down),
        "above_100": (path - rolling(path, 100, np.mean)) / (usual * 10),
        "averages": (fast - slow) / (usual * 10),
    }


# ---------------------------------------------------------------------- what is known when
@dataclass
class Release:
    """Numbers with the first day at whose close they were known."""

    known: np.ndarray  # datetime64[D], rising
    value: np.ndarray


@dataclass
class World:
    goods: dict[str, Series]
    vwap: dict[str, Release]
    factors: dict[tuple[str, str], Series]  # as study_home.load gives them
    fred: dict[str, Release]
    funds: dict[str, Release]  # net position of the funds, as a share of all open contracts
    stocks: dict[str, Release]  # change of the week in the stocks
    events: dict[str, np.ndarray]
    read_at: dict[str, datetime] = field(default_factory=dict)  # the newest price of the broker


def _last(release: Release, days: np.ndarray, values: np.ndarray, *, old: int) -> np.ndarray:
    if not len(release.known):
        return np.full(len(days), np.nan)
    at = np.searchsorted(release.known, days, side="right") - 1
    late = (days - release.known[np.maximum(at, 0)]).astype(int) > old
    return np.where((at < 0) | late, np.nan, values[np.maximum(at, 0)])


def against_season(release: Release) -> np.ndarray:
    """Each week's change less the average change in the same week of up to five earlier years."""
    result = np.full(len(release.value), np.nan)
    for i, day in enumerate(release.known):
        before = []
        for back in range(1, SEASONS + 1):
            same = day - np.timedelta64(364 * back, "D")
            near = np.abs((release.known[:i] - same).astype(int)) <= 10
            if near.any():
                before.append(release.value[:i][near].mean())
        if before:
            result[i] = release.value[i] - np.mean(before)
    return result


def _in_units(values: np.ndarray, n: int = 52) -> np.ndarray:
    """In units of what is usual in the year before."""
    with warnings.catch_warnings():  # the first windows have no numbers at all
        warnings.simplefilter("ignore", RuntimeWarning)
        return values / np.maximum(rolling(values, n, np.nanstd), 1e-9)


@np.errstate(divide="ignore", invalid="ignore")
def facts_of(symbol: str, world: World, seen: FactSet) -> np.ndarray:
    """A row for each day, a column for each fact in `seen`."""
    good, s = GOODS[symbol], one_path(world.goods[symbol])[0]
    days, metals = s.day, good.group == "metals"
    facts = own_facts(s) | technical_facts(s)
    usual = np.exp(facts["size"])

    def factor(kind: str, name: str, how: Callable[[Series], np.ndarray], *, late: bool = False):
        """The markets for shares and bonds are over at 17:00, but not at 14:30."""
        f = world.factors.get((kind, name))
        if f is None or not len(f.day):
            return np.full(len(days), np.nan)
        lag = np.timedelta64(1 if late or not metals else 0, "D")
        return _last(Release(f.day + lag, f.close), days, how(f), old=TOO_OLD)

    def move(n: int) -> Callable[[Series], np.ndarray]:
        return lambda f: own_facts(f)[f"move_{n}"]

    def change(n: int, how: Callable = lambda c: c) -> Callable[[Series], np.ndarray]:
        return lambda f: how(f.close) - ago(how(f.close), n)

    facts["shares_5"] = factor("index", "US500", move(5))
    facts["fear"] = factor("factor", "VIX", lambda f: np.log(f.close))
    facts["fear_5"] = factor("factor", "VIX", change(5, np.log))
    facts["credit_5"] = factor("factor", "CREDIT", move(5))
    # The dollar and copper trade on after both closes.
    facts["copper_5"] = factor("home", "HG=F", move(5), late=True)
    for n in (1, 5, 20):
        facts[f"dollar_{n}"] = factor("factor", "DXY", move(n), late=True)
        facts[f"yield_{n}"] = factor("factor", "US10Y", change(n))
    ten, short = (factor("factor", name, lambda f: f.close) for name in ("US10Y", "US3M"))
    facts["curve"] = ten - short

    def fred(code: str, n: int = 0, how: Callable = lambda v: v) -> np.ndarray:
        r = world.fred.get(code)
        if r is None:
            return np.full(len(days), np.nan)
        values = how(r.value)
        return _last(r, days, values - ago(values, n) if n else values, old=TOO_OLD)

    fear = "GVZCLS" if metals else "OVXCLS"
    facts["own_fear"], facts["own_fear_5"] = fred(fear, 0, np.log), fred(fear, 5, np.log)

    funds = world.funds.get(good.futures, Release(days[:0], np.zeros(0)))
    low, high = rolling(funds.value, 156, np.min), rolling(funds.value, 156, np.max)
    facts["funds"] = _last(funds, days, funds.value, old=2 * TOO_OLD)
    facts["funds_4"] = _last(funds, days, funds.value - ago(funds.value, 4), old=2 * TOO_OLD)
    facts["funds_place"] = _last(
        funds, days, (funds.value - low) / np.maximum(high - low, 1e-9), old=2 * TOO_OLD
    )

    facts["weekday"] = ((days.astype(int) + 3) % 7).astype(float)
    of_month = (days - days.astype("datetime64[M]").astype("datetime64[D]")).astype(int) + 1
    facts["month_turn"] = ((of_month <= 3) | (of_month >= 28)).astype(float)
    for name in study_facts.EVENTS:
        facts[f"to_{name}"] = study_facts.until(world.events.get(name), days)

    def path_of(other: str) -> np.ndarray:
        """The price of another good at the same hour of the same day."""
        o = one_path(world.goods[other])[0]
        return _last(Release(o.day, o.close), days, np.log(o.close), old=TOO_OLD)

    if metals:
        for name, code in (("real", "DFII10"), ("inflation", "T10YIE")):
            facts[f"{name}_5"], facts[f"{name}_20"] = fred(code, 5), fred(code, 20)
        ratio = path_of("GOLD") - path_of("SILVER")
        facts["ratio_20"] = (ratio - ago(ratio, 20)) / (usual * np.sqrt(20))
        low, high = rolling(ratio, 250, np.min), rolling(ratio, 250, np.max)
        facts["ratio_place"] = (ratio - low) / np.maximum(high - low, 1e-6)
        average = world.vwap.get(symbol, Release(days[:0], np.zeros(0)))
        same = _last(average, days, average.value, old=0)
        facts["vwap"] = np.log(s.close / same) / usual
    else:
        stocks = world.stocks.get(good.stocks, Release(days[:0], np.zeros(0)))
        surprise = against_season(stocks)
        facts["stocks_1"] = _last(stocks, days, _in_units(surprise), old=TOO_OLD)
        eight = rolling(surprise, 8, np.sum)
        facts["stocks_8"] = _last(stocks, days, _in_units(eight), old=TOO_OLD)
        facts["to_stocks"] = study_facts.until(world.events.get(good.stocks), days)
        other = "BRENT" if symbol == "WTI" else "WTI"
        facts["other_5"] = _at_same_day(own_facts(one_path(world.goods[other])[0])["move_5"],
                                        one_path(world.goods[other])[0].day, days)  # fmt: skip
        if symbol == "XNGUSD":
            facts["spread"] = facts["spread_5"] = np.full(len(days), np.nan)
        else:
            facts |= _spread(world, days)
        angle = 2 * np.pi * (days - days.astype("datetime64[Y]")).astype(int) / 365.25
        facts["summer"], facts["spring"] = -np.cos(angle), np.sin(angle)
    return study_facts.as_table(facts, seen.names)


def _at_same_day(values: np.ndarray, of: np.ndarray, days: np.ndarray) -> np.ndarray:
    return _last(Release(of, values), days, values, old=TOO_OLD)


def _spread(world: World, days: np.ndarray) -> dict[str, np.ndarray]:
    """Brent against WTI, as they were traded, so without joining the contracts."""
    prices = []
    for name in ("BRENT", "WTI"):
        s = world.goods[name]
        close = np.where(s.close > 0, s.close, np.nan)
        prices.append(_at_same_day(np.log(close), s.day, days))
    spread = prices[0] - prices[1]
    return {"spread": spread, "spread_5": spread - ago(spread, 5)}


# ---------------------------------------------------------------------- all rows
def table(world: World, group: str) -> Table:
    """The rows of a group."""
    seen = FACTS[group]
    series, broken = {}, {}
    for symbol, good in GOODS.items():
        if good.group == group and symbol in world.goods:
            s, broken[symbol] = one_path(world.goods[symbol])
            series[group, symbol] = replace(s, kind=group)
    own = study_facts.table(
        series, group, lambda s: facts_of(s.symbol, world, seen), seen, benchmark=None
    )
    for place, symbol in enumerate(own.symbols):
        days = series[group, symbol].day
        lost = days[broken[symbol]]
        for day in lost:
            at = int(np.searchsorted(days, day))
            for column, ahead in enumerate(study_facts.HORIZONS):
                before = days[max(0, at - ahead) : at]
                rows = (own.symbol == place) & np.isin(own.day, before)
                own.moves[rows, column] = own.sizes[rows, column] = np.nan
    return own


@dataclass
class Past:
    """Both sources for the tests of the past: the models learn from the older history only, and
    where IC Markets has prices, its days are what they are asked about."""

    table: Table  # the rows of both, with what came
    school: Table  # the same, without the results of IC Markets
    older: np.ndarray  # the rows of the older history
    counts: np.ndarray  # the rows that are predicted, each day of an instrument once


def lesson(older: Table, broker: Table) -> Table:
    """What the models learn from: the older history, and from the first day on which the facts of
    IC Markets are known, its days instead. So no day counts twice. The facts and results of a row
    always come from one source."""
    place = np.array([older.symbols.index(s) for s in broker.symbols], np.int32)
    first = np.full(len(older.symbols), np.datetime64("9999-01-01"), "datetime64[D]")
    for n, at in enumerate(place):
        if (own := broker.day[broker.symbol == n]).size:
            first[at] = own.min()
    keep = older.day < first[older.symbol]
    symbol = np.r_[older.symbol[keep], place[broker.symbol]]
    day = np.r_[older.day[keep], broker.day]
    order = np.lexsort((symbol, day))
    parts = [
        np.concatenate([getattr(older, k)[keep], getattr(broker, k)])[order]
        for k in ("facts", "moves", "others", "sizes")
    ]
    return Table(symbol[order], older.symbols, day[order], *parts, seen=older.seen)


def both(older: Table, broker: Table, since: np.datetime64) -> Past:
    """From the day `since` on, the prices of IC Markets are asked about."""
    place = np.array([older.symbols.index(s) for s in broker.symbols], np.int32)
    first = np.r_[np.ones(len(older.day), bool), np.zeros(len(broker.day), bool)]
    symbol, day = np.r_[older.symbol, place[broker.symbol]], np.r_[older.day, broker.day]
    order = np.lexsort((symbol, day))
    parts = [
        np.concatenate([getattr(older, k), getattr(broker, k)])[order]
        for k in ("facts", "moves", "others", "sizes")
    ]
    first, day = first[order], day[order]
    facts, moves, others, sizes = parts
    whole = Table(symbol[order], older.symbols, day, facts, moves, others, sizes, older.seen)
    learned = [np.where(first[:, None], values, np.nan) for values in (moves, others, sizes)]
    school = replace(whole, moves=learned[0], others=learned[1], sizes=learned[2])
    return Past(whole, school, first, first == (day < since))


# ---------------------------------------------------------------------- from the database
def _days(rows: list, column: int = 0) -> np.ndarray:
    return np.array([r[column] for r in rows], dtype="datetime64[D]")


def _numbers(rows: list, column: int) -> np.ndarray:
    return np.array([np.nan if r[column] is None else r[column] for r in rows], dtype=float)


def _first_close(moment: datetime, closes: time) -> date:
    """The day at whose close something that came at `moment` was known."""
    there = moment.astimezone(NEW_YORK)
    return there.date() + timedelta(days=int(there.time() >= closes))


async def there(db: asyncpg.Pool | asyncpg.Connection, group: str) -> bool:
    """Whether they are listed, and both the older history and enough of the broker's are loaded."""
    own = [s for s, good in GOODS.items() if good.group == group]
    listed = await db.fetchval(
        "SELECT count(*) FROM study_series WHERE kind = $1 AND symbol = ANY($2)", group, own
    )
    if listed < len(own):
        return False  # the study of the prices lists them when it runs
    names = [n for s, good in GOODS.items() if good.group == group for n in (s, good.source)]
    return await db.fetchval(
        "SELECT count(*) = cardinality($1::text[]) FROM instruments i WHERE symbol = ANY($1)"
        " AND (SELECT count(*) FROM candles WHERE instrument_id = i.id AND timeframe = '1d') > $2",
        *(names, ENOUGH),
    )


async def load(
    db: asyncpg.Pool | asyncpg.Connection,
    factors: dict[tuple[str, str], Series],
    events: dict[str, np.ndarray],
    *,
    broker: bool = False,
) -> World:
    """With the older history, or with the finished days of IC Markets."""
    goods, vwap, funds, stocks, fred, read_at = {}, {}, {}, {}, {}, {}
    events = dict(events)
    for symbol, good in GOODS.items():
        source = symbol if broker else good.source
        spot = broker or good.group == "metals"
        # All begin their day at midnight, but the brokers at that of their server, which is
        # 17:00 of the day before in New York.
        shift = "7 hours" if spot else "0 hours"
        rows = await db.fetch(
            "SELECT ((c.ts AT TIME ZONE 'America/New_York') + $2::text::interval)::date AS day,"
            " bid_open, bid_high, bid_low, bid_close, coalesce(volume, 0) FROM candles c"
            " JOIN instruments i ON i.id = c.instrument_id"
            " WHERE i.symbol = $1 AND timeframe = '1d' AND c.ts >= $3 ORDER BY c.ts",
            *(source, shift, datetime.combine(BEGINNING, time(), NEW_YORK)),
        )
        if broker and rows:
            read_at[symbol], finished = await _last_day(db, source)
            rows = rows if finished else rows[:-1]
        if not rows:
            continue
        numbers = [_numbers(rows, i) for i in range(1, 6)]
        kind = SPOT if spot else FUTURES
        goods[symbol] = Series(symbol, kind, _days(rows), *numbers, np.zeros(len(rows)))
        if good.group == "metals":
            vwap[symbol] = await _vwap(db, source)
        funds[good.futures] = await _funds(db, good.futures)
        if good.stocks and good.stocks not in stocks:
            found = await db.fetch(
                "SELECT v.event_time, v.actual FROM calendar_values v"
                " JOIN calendar_events e ON e.id = v.event_id WHERE e.name = $1"
                " AND e.country = 'US' AND v.gone_at IS NULL ORDER BY v.event_time",
                good.stocks,
            )
            events[good.stocks] = np.unique(
                np.array([r[0].astimezone(NEW_YORK).date() for r in found], "datetime64[D]")
            )
            told = [r for r in found if r[1] is not None]
            known = [_first_close(r[0], CLOSES["energy"]) for r in told]
            stocks[good.stocks] = Release(np.array(known, "datetime64[D]"), _numbers(told, 1))
    for code in ("DFII10", "T10YIE", "GVZCLS", "OVXCLS"):
        rows = await db.fetch(
            "SELECT DISTINCT ON (o.obs_date) o.obs_date, o.value FROM macro_observations o"
            " JOIN macro_series s ON s.id = o.series_id WHERE s.provider = 'fred' AND s.code = $1"
            " AND o.value IS NOT NULL AND o.obs_date >= $2 ORDER BY o.obs_date, o.released_on",
            *(code, BEGINNING),
        )
        # Published on the next working day.
        fred[code] = Release(_days(rows) + np.timedelta64(1, "D"), _numbers(rows, 1))
    return World(goods, vwap, factors, fred, funds, stocks, events, read_at)


async def _last_day(db: asyncpg.Pool | asyncpg.Connection, symbol: str) -> tuple[datetime, bool]:
    """When the newest price came, and whether the newest daily candle is final: it ends at the
    same price as the last quarter of an hour, which is that before 17:00. Before some holidays the
    market closes earlier. Then both have to be asked for again after the day was over."""
    row = await db.fetchrow(
        "SELECT d.ts, d.bid_close, q.ts AS quarter, q.bid_close AS price,"
        " (SELECT CASE WHEN count(asked_at) = 2 THEN min(asked_at) END FROM history"
        "  WHERE instrument_id = i.id AND timeframe IN ('15m', '1d')) AS asked FROM instruments i"
        " JOIN LATERAL (SELECT ts, bid_close FROM candles WHERE instrument_id = i.id"
        "  AND timeframe = '1d' ORDER BY ts DESC LIMIT 1) d ON true"
        " LEFT JOIN LATERAL (SELECT ts, bid_close FROM candles WHERE instrument_id = i.id"
        "  AND timeframe = '15m' AND ts >= d.ts ORDER BY ts DESC LIMIT 1) q ON true"
        " WHERE i.symbol = $1",
        symbol,
    )
    if row["quarter"] is None:
        return row["ts"], False
    end = row["quarter"] + timedelta(minutes=15)
    day = _trading_day(row["ts"])
    over = end >= datetime.combine(day, time(17), NEW_YORK)
    over = over or (row["asked"] is not None and row["asked"] >= MARKET.ready(day))
    same = abs(row["price"] / row["bid_close"] - 1) < SAME
    return end, over and same and end <= datetime.now(UTC)


def _trading_day(moment: datetime) -> date:
    return (moment.astimezone(NEW_YORK) + timedelta(hours=7)).date()


async def _vwap(db: asyncpg.Pool | asyncpg.Connection, source: str) -> Release:
    """The average price of each day, weighted by how often it changed: spot has no volume."""
    rows = await db.fetch(
        "SELECT ((c.ts AT TIME ZONE 'America/New_York') + interval '7 hours')::date AS day,"
        " sum((bid_high + bid_low + bid_close) / 3 * volume) / sum(volume) FROM candles c"
        " JOIN instruments i ON i.id = c.instrument_id"
        " WHERE i.symbol = $1 AND timeframe = '1h' AND volume > 0"
        " GROUP BY 1 HAVING count(*) >= 12 ORDER BY 1",
        source,
    )
    return Release(_days(rows), _numbers(rows, 1))


async def _funds(db: asyncpg.Pool | asyncpg.Connection, code: str) -> Release:
    rows = await db.fetch(
        "SELECT r.report_date, (p.long - p.short) / nullif(r.open_interest, 0)"
        " FROM cot_reports r JOIN cot_positions p USING (code, report_date)"
        " WHERE r.code = $1 AND p.who = 'managed' ORDER BY 1",
        code,
    )
    known, value = _days(rows) + RELEASED, _numbers(rows, 1)
    ok = ~np.isnan(value)
    for start, end in LATE_REPORTS:
        ok &= (known < np.datetime64(start)) | (known > np.datetime64(end))
    return Release(known[ok], value[ok])
