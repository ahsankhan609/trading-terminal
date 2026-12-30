"""What a model sees of an instrument at the end of a day, for the past and for now.

Every fact of a day uses only prices up to the close of that day, so it stays the same whenever it
is calculated. Moves are measured with dividends, and most of them in units of the instrument's
usual day, so that a calm and a wild share can be compared.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

import asyncpg
import numpy as np

HORIZONS = (1, 2, 3)  # trading days ahead
MIN_HISTORY = 61  # days, or there is no usual day to compare with
BENCHMARK = ("index", "USTEC")  # what the shares are compared with
# Decisions of the Fed between its planned meetings: nobody could know that they were coming.
SURPRISES = {date(2008, 1, 22), date(2008, 10, 8), date(2020, 3, 3), date(2020, 3, 15)}
EVENTS = {
    "fed": "Fed Interest Rate Decision",
    "jobs": "Nonfarm Payrolls",
    "inflation": "CPI m/m",
}
FAR = 15.0  # an event is not counted further away than this many days
EARLY = np.timedelta64(15, "D")  # before the first date of a calendar, nothing is known

GROUPS = {  # of the shares. Those of the indices are in study_home.py
    "trend": (
        "move_1 move_5 move_20 move_60 move_250 above_20 above_50 above_200 place_250 below_high"
    ),
    "day": "gap in_day place_in_day best_20",
    "calm": "size size_5 size_20 range_5 since_shock",
    "volume": "volume_1 volume_5",
    "strength": "against_5 against_20 against_60 beta together",
    "market": (
        "index_1 index_5 index_20 index_above_200 index_size breadth chips_5 fear fear_5 fear_more"
    ),
    "rates": "yield_1 yield_5 yield_20 curve bonds_5 credit_5 dollar_5 gold_5 oil_5",
    "dates": "weekday month_turn to_fed to_jobs to_inflation",
}
SIZES = (
    *GROUPS["calm"].split(),
    "volume_1",
    "volume_5",
    "index_size",
    "fear",
    "fear_5",
    "to_fed",
    "to_jobs",
    "to_inflation",
)  # what tells how far a price may move, whatever the direction


@dataclass(frozen=True)
class FactSet:
    """What the models of one kind of instrument see, in this order."""

    groups: dict[str, str]
    sizes: tuple[str, ...]

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(name for names in self.groups.values() for name in names.split())

    @property
    def group_of(self) -> dict[str, str]:
        return {name: group for group, names in self.groups.items() for name in names.split()}


SHARE_FACTS = FactSet(GROUPS, SIZES)
NAMES = SHARE_FACTS.names


@dataclass
class Series:
    """Daily prices, oldest first."""

    symbol: str
    kind: str
    day: np.ndarray  # datetime64[D]
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    volume: np.ndarray
    dividend: np.ndarray
    member: np.ndarray | None = None  # for shares: was it in the index on that day?

    def until(self, day: np.datetime64) -> Series:
        """As it was at the end of `day`."""
        n = int(np.searchsorted(self.day, day, side="right"))
        cut = [getattr(self, k)[:n] for k in ("day", "open", "high", "low", "close")]
        rest = [
            self.volume[:n],
            self.dividend[:n],
            None if self.member is None else self.member[:n],
        ]
        return Series(self.symbol, self.kind, *cut, *rest)


@dataclass
class Table:
    """One row for each instrument and day."""

    symbol: np.ndarray  # position in `symbols`
    symbols: list[str]
    day: np.ndarray
    facts: np.ndarray  # float32, a column for each name in `seen`
    moves: np.ndarray  # what came next, for each of HORIZONS, as a logarithm. NaN: not known yet
    others: np.ndarray  # the same of the benchmark
    sizes: np.ndarray  # how much it moved in those days, as a logarithm
    seen: FactSet = SHARE_FACTS


# ---------------------------------------------------------------------- arithmetic
def _windows(values: np.ndarray, n: int) -> np.ndarray:
    return np.lib.stride_tricks.sliding_window_view(values, n)


def rolling(values: np.ndarray, n: int, how) -> np.ndarray:
    """`how` over the last n values. NaN where there are fewer."""
    result = np.full(len(values), np.nan)
    if len(values) >= n:
        result[n - 1 :] = how(_windows(values, n), axis=1)
    return result


def ago(values: np.ndarray, n: int) -> np.ndarray:
    result = np.full(len(values), np.nan)
    if len(values) > n:
        result[n:] = values[:-n]
    return result


def returns(s: Series) -> np.ndarray:
    result = np.full(len(s.close), np.nan)
    with np.errstate(divide="ignore", invalid="ignore"):  # oil was below zero in April 2020
        result[1:] = np.log((s.close[1:] + s.dividend[1:]) / s.close[:-1])
    result[~np.isfinite(result)] = np.nan
    return result


def _path(moves: np.ndarray) -> np.ndarray:
    return np.cumsum(np.nan_to_num(moves))


def _since(happened: np.ndarray, most: float) -> np.ndarray:
    where = np.where(happened, np.arange(len(happened)), -1)
    last = np.maximum.accumulate(where) if len(where) else where
    return np.where(last < 0, most, np.minimum(np.arange(len(happened)) - last, most))


# ---------------------------------------------------------------------- the facts
@np.errstate(divide="ignore", invalid="ignore")
def own_facts(s: Series) -> dict[str, np.ndarray]:
    """What the prices of the instrument itself say."""
    move, before = returns(s), ago(s.close, 1)
    path = _path(move)
    std = {n: rolling(move, n, np.std) for n in (5, 20, 60, 250)}
    usual = np.maximum(std[60], 1e-5)
    span = np.log(s.high / s.low)
    volume = np.where(s.volume > 0, s.volume.astype(float), np.nan)
    volume_20 = rolling(volume, 20, np.mean)
    high, low = rolling(path, 250, np.max), rolling(path, 250, np.min)

    def far(n: int) -> np.ndarray:
        return (path - ago(path, n)) / (usual * np.sqrt(n))

    def above(n: int) -> np.ndarray:
        return (path - rolling(path, n, np.mean)) / (usual * np.sqrt(n))

    loud = volume / ago(volume_20, 1)
    shock = (np.abs(move) > 3 * ago(usual, 1)) & ((loud > 2) | np.isnan(loud))
    return {
        "move_1": move / usual,
        "move_5": far(5),
        "move_20": far(20),
        "move_60": far(60),
        "move_250": (ago(path, 20) - ago(path, 250)) / (usual * np.sqrt(230)),
        "above_20": above(20),
        "above_50": above(50),
        "above_200": above(200),
        "place_250": (path - low) / np.maximum(high - low, 1e-6),
        "below_high": (path - high) / usual,
        "gap": np.log((s.open + s.dividend) / before) / usual,
        "in_day": np.log(s.close / s.open) / usual,
        "place_in_day": (s.close - s.low) / np.maximum(s.high - s.low, s.close * 1e-6),
        "best_20": rolling(move, 20, np.max) / usual,
        "size": np.log(usual),
        "size_5": np.log(np.maximum(std[5], 1e-5) / usual),
        "size_20": np.log(np.maximum(std[20], 1e-5) / np.maximum(std[250], 1e-5)),
        "range_5": np.log(
            np.maximum(rolling(span, 5, np.mean), 1e-5)
            / np.maximum(rolling(span, 60, np.mean), 1e-5)
        ),
        "since_shock": _since(shock, 90.0),
        "volume_1": np.log(volume / volume_20),
        "volume_5": np.log(rolling(volume, 5, np.mean) / rolling(volume, 60, np.mean)),
    }


def against(s: Series, other: Series) -> dict[str, np.ndarray]:
    """Stronger or weaker than the market. Both have to trade on the same days, or nearly."""
    mine = returns(s)
    theirs = _path(returns(other))[_at(other.day, s.day)]
    theirs = np.diff(theirs, prepend=np.nan)
    usual = np.maximum(rolling(mine, 60, np.std), 1e-5)
    mean_a, mean_b = rolling(mine, 60, np.mean), rolling(theirs, 60, np.mean)
    both = rolling(mine * theirs, 60, np.mean) - mean_a * mean_b
    var = np.maximum(rolling(theirs * theirs, 60, np.mean) - mean_b**2, 1e-10)
    ahead = _path(mine) - _path(theirs)
    facts = {f"against_{n}": (ahead - ago(ahead, n)) / (usual * np.sqrt(n)) for n in (5, 20, 60)}
    return facts | {"beta": both / var, "together": both / (usual * np.sqrt(var))}


def _at(days: np.ndarray, wanted: np.ndarray, *, before: bool = False) -> np.ndarray:
    """The last row up to each wanted day, or `before` it. The first one if there is none."""
    side = "left" if before else "right"
    return np.maximum(np.searchsorted(days, wanted, side=side) - 1, 0)


def breadth(shares: list[Series], days: np.ndarray) -> np.ndarray:
    """How many members are above their average of 50 days."""
    above, counted = np.zeros(len(days)), np.zeros(len(days))
    for s in shares:
        path = _path(returns(s))
        mean = rolling(path, 50, np.mean)
        use = s.member & ~np.isnan(mean) & np.isin(s.day, days)
        at = np.searchsorted(days, s.day[use])
        above[at] += path[use] > mean[use]
        counted[at] += 1
    return np.where(counted >= 10, above / np.maximum(counted, 1), np.nan)


class Market:
    """What all shares have in common."""

    def __init__(self, series: dict[tuple[str, str], Series], events: dict[str, np.ndarray]):
        self.series = series
        self.events = {name: events[name] for name in EVENTS}
        self.index = series["index", "USTEC"]
        shares = [s for (kind, _), s in series.items() if kind == "share"]
        index = own_facts(self.index)
        self._new_york = {
            "index_1": index["move_1"],
            "index_5": index["move_5"],
            "index_20": index["move_20"],
            "index_above_200": index["above_200"],
            "index_size": index["size"],
            "breadth": breadth(shares, self.index.day),
        }

        self._own: dict[str, dict[str, np.ndarray]] = {}  # of the factors, once for all shares

    def _factor(self, symbol: str) -> Series:
        return self.series["factor", symbol]

    def _move(self, symbol: str, n: int) -> np.ndarray:
        if symbol not in self._own:
            self._own[symbol] = own_facts(self._factor(symbol))
        return self._own[symbol][f"move_{n}"]

    def facts(self, days: np.ndarray) -> dict[str, np.ndarray]:
        at = _at(self.index.day, days)
        facts = {name: values[at] for name, values in self._new_york.items()}

        def value(symbol: str, how, *, before: bool = False) -> np.ndarray:
            s = self._factor(symbol)
            return how(s)[_at(s.day, days, before=before)]

        def change(n: int):
            return lambda s: s.close - ago(s.close, n)

        def move(n: int):
            return lambda s: self._move(s.symbol, n)

        facts["chips_5"] = value("SEMIS", move(5)) - facts["index_5"]
        facts["fear"] = value("VIX", lambda s: np.log(s.close))
        facts["fear_5"] = value("VIX", lambda s: np.log(s.close / ago(s.close, 5)))
        # Fear against how much the market really moves.
        facts["fear_more"] = facts["fear"] - np.log(100 * np.sqrt(252)) - facts["index_size"]
        for n in (1, 5, 20):
            facts[f"yield_{n}"] = value("US10Y", change(n))
        facts["curve"] = value("US10Y", lambda s: s.close) - value("US3M", lambda s: s.close)
        facts["bonds_5"] = value("BONDS", move(5))
        facts["credit_5"] = value("CREDIT", move(5))
        # These trade on after the shares close, so only their day before is known for sure.
        for name, symbol in (("dollar", "DXY"), ("gold", "GOLD"), ("oil", "WTI")):
            facts[f"{name}_5"] = value(symbol, move(5), before=True)

        facts["weekday"] = ((days.astype("datetime64[D]").astype(int) + 3) % 7).astype(float)
        of_month = (days - days.astype("datetime64[M]").astype("datetime64[D]")).astype(int) + 1
        facts["month_turn"] = ((of_month <= 3) | (of_month >= 28)).astype(float)
        for name, dates in self.events.items():
            following = np.searchsorted(dates, days, side="right")
            known = following < len(dates)
            away = np.full(len(days), FAR)
            away[known] = (dates[following[known]] - days[known]).astype(int)
            facts[f"to_{name}"] = np.minimum(away, FAR)
        return facts


def until(dates: np.ndarray | None, days: np.ndarray) -> np.ndarray:
    """Days until the next of these dates."""
    if dates is None or not len(dates):
        return np.full(len(days), np.nan)
    following = np.searchsorted(dates, days, side="right")
    known = following < len(dates)
    away = np.full(len(days), FAR)
    away[known] = (dates[following[known]] - days[known]).astype(int)
    return np.where(days < dates[0] - EARLY, np.nan, np.minimum(away, FAR))


def facts_of(s: Series, market: Market) -> np.ndarray:
    """A row for each day of a share, a column for each of NAMES."""
    return as_table(own_facts(s) | market.facts(s.day) | against(s, market.index), NAMES)


def as_table(facts: dict[str, np.ndarray], names: tuple[str, ...]) -> np.ndarray:
    table = np.column_stack([facts[name] for name in names]).astype(np.float32)
    table[~np.isfinite(table)] = np.nan
    return table


def prices_of(s: Series) -> tuple[np.ndarray, ...]:
    return s.open, s.high, s.low, s.close, s.volume, s.dividend


# ---------------------------------------------------------------------- what came next
def _next(path: np.ndarray, n: int) -> np.ndarray:
    result = np.full(len(path), np.nan)
    if len(path) > n:
        result[:-n] = path[n:] - path[:-n]
    return result


@np.errstate(divide="ignore", invalid="ignore")
def outcomes(s: Series, benchmark: Series | None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The moves of the next days, those of the benchmark, and how lively the days were."""
    path = _path(returns(s))
    other = np.full(len(s.day), np.nan)
    if benchmark is not None:
        other = _path(returns(benchmark))[_at(benchmark.day, s.day)]
    moves = np.column_stack([_next(path, n) for n in HORIZONS])
    others = np.column_stack([_next(other, n) for n in HORIZONS])
    before = ago(s.close, 1)
    gap = np.log((s.open + s.dividend) / before)
    span = np.log(s.high / s.low)
    lively = np.nan_to_num(gap) ** 2 + span**2 / (4 * np.log(2))
    total = np.cumsum(lively)
    sizes = np.column_stack([_next(total, n) / n for n in HORIZONS])
    return moves, others, 0.5 * np.log(np.maximum(sizes, 1e-8))


def table(
    series: dict[tuple[str, str], Series],
    kind: str,
    facts: Callable[[Series], np.ndarray],
    seen: FactSet,
    benchmark: Series | None,
) -> Table:
    """All rows of the shares, on the days that they were members, or of another kind."""
    symbols, parts = [], []
    for (of, symbol), s in sorted(series.items()):
        if of != kind or len(s.day) < MIN_HISTORY:
            continue
        use = np.arange(len(s.day)) >= MIN_HISTORY - 1
        if s.member is not None:
            use &= s.member
        if not use.any():
            continue
        moves, others, sizes = outcomes(s, benchmark)
        found = (facts(s), moves, others, sizes)
        place = np.full(int(use.sum()), len(symbols), np.int32)
        symbols.append(symbol)
        parts.append((place, s.day[use], *(a[use] for a in found)))
    joined = [np.concatenate(columns) for columns in zip(*parts, strict=True)]
    order = np.lexsort((joined[0], joined[1]))  # by day
    place, day, *rest = (a[order] for a in joined)
    return Table(place, symbols, day, *rest, seen)


# ---------------------------------------------------------------------- from the database
async def load(
    db: asyncpg.Pool | asyncpg.Connection, since: date | None = None
) -> tuple[dict[tuple[str, str], Series], dict[str, np.ndarray]]:
    """All prices to learn from, or those of the last years, and the days of the big events."""
    rows = await db.fetch(
        "SELECT id, kind, symbol FROM study_series s WHERE problem IS NULL"
        " AND EXISTS (SELECT FROM study_prices WHERE series_id = s.id AND source <> 'icmarkets')"
    )
    spells = await db.fetch("SELECT series_id, joined, gone FROM index_members")
    series = {}
    for row in rows:
        found = await db.fetch(
            "SELECT day, open, high, low, close, volume, dividend FROM study_prices"
            " WHERE series_id = $1 AND source <> 'icmarkets' AND day >= $2 ORDER BY day",
            row["id"],
            since or date(1990, 1, 1),
        )
        if not found:
            continue
        day = np.array([r[0] for r in found], dtype="datetime64[D]")
        numbers = np.array([[r[i] or 0 for i in range(1, 7)] for r in found], dtype=float).T
        member = None
        if row["kind"] == "share":
            member = np.zeros(len(day), dtype=bool)
            for spell in spells:
                if spell["series_id"] == row["id"]:
                    joined, gone = spell["joined"], spell["gone"]
                    member |= (day >= np.datetime64(max(joined, date(1990, 1, 1)))) & (
                        day < np.datetime64(gone or date(2100, 1, 1))
                    )
        series[row["kind"], row["symbol"]] = Series(
            row["symbol"], row["kind"], day, *numbers, member
        )
    events = {}
    for name, title in EVENTS.items():
        found = await db.fetch(
            "SELECT DISTINCT (v.event_time AT TIME ZONE 'America/New_York')::date"
            " FROM calendar_values v JOIN calendar_events e ON e.id = v.event_id"
            " WHERE e.currency = 'USD' AND e.name = $1 AND v.gone_at IS NULL ORDER BY 1",
            title,
        )
        events[name] = np.array(
            [r[0] for r in found if r[0] not in SURPRISES], dtype="datetime64[D]"
        )
    return series, events
