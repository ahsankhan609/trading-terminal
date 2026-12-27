"""What the models see of an index: its home market, yields, currency and dates, and a little of
America, which moves all of them.

Where a country has no free source, the nearest region stands in under its real name, or the fact
is missing. America never takes its place. The choice was made before the first test.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import NamedTuple

import asyncpg
import numpy as np

from . import study_facts
from .study_facts import (
    FAR,
    GROUPS,
    SHARE_FACTS,
    SURPRISES,
    FactSet,
    Series,
    Table,
    against,
    ago,
    as_table,
    breadth,
    own_facts,
    prices_of,
)
from .study_markets import AMERICA, FRANKFURT, HONG_KONG, MARKETS, Market, market_of

INDEX_FACTS = FactSet(
    {
        **{k: GROUPS[k] for k in ("trend", "day", "calm", "volume", "strength")},
        "market": (
            "home_1 home_5 home_20 home_above_200 home_size breadth banks_5 special_5 wide_5"
            " fear fear_5 fear_more"
        ),
        "rates": (
            "yield_1 yield_5 yield_20 curve spread_5 bonds_5 credit_5 currency_1 currency_5"
            " gold_5 oil_5 copper_5"
        ),
        "dates": "weekday month_turn to_bank to_jobs to_inflation",
        "america": "us_1 us_5 us_fear us_fear_5 us_yield_5 to_fed",
    },
    sizes=(
        *GROUPS["calm"].split(),
        *("volume_1", "volume_5", "home_size", "fear", "fear_5"),
        *("to_bank", "to_jobs", "to_inflation", "us_fear", "us_fear_5", "to_fed"),
    ),
)
FACTS = {"share": SHARE_FACTS, "index": INDEX_FACTS}
AMERICAN = ("US500", "USTEC", "US30", "US2000")  # at home in America

TOO_OLD = 10  # days. A number is not used longer than this
COPIED = 0.1  # of the last 250 days: then the opening prices of this index say nothing
EARLY = np.timedelta64(15, "D")  # before the first date of a calendar, nothing is known


# ---------------------------------------------------------------------- where it comes from
class Source(NamedTuple):
    name: str  # as the user reads it
    market: Market | None  # None: at the end of a day, only its day before is known for sure
    origin: str = "yahoo"
    code: str = ""  # at the origin, if it is not the same


LONDON, TOKYO, SYDNEY = MARKETS["UK100"], MARKETS["JP225"], MARKETS["AUS200"]
SOURCES = {
    # Markets
    "^STOXX": Source("European shares (STOXX 600)", FRANKFURT),
    "^N300": Source("Japanese shares (Nikkei 300)", TOKYO),
    "000001.SS": Source("Chinese shares (Shanghai)", HONG_KONG),
    "EEM": Source("Emerging markets", AMERICA),
    # Banks, and the branch that matters most in a country
    "EXV1.DE": Source("European banks", FRANKFURT),
    "EXH1.DE": Source("European oil and gas companies", FRANKFURT),
    "EXV6.DE": Source("European miners", FRANKFURT),
    "EXH7.DE": Source("European makers of household goods", FRANKFURT),
    "EXV5.DE": Source("European car makers", FRANKFURT),
    "EXH4.DE": Source("European industry", FRANKFURT),
    "EXV3.DE": Source("European technology", FRANKFURT),
    "EXV4.DE": Source("European health companies", FRANKFURT),
    "EXH5.DE": Source("European insurers", FRANKFURT),
    "EXH3.DE": Source("European food companies", FRANKFURT),
    "EXH9.DE": Source("European utilities", FRANKFURT),
    "1615.T": Source("Japanese banks", TOKYO),
    "^HSNF": Source("Hong Kong's banks and insurers", HONG_KONG),
    "3033.HK": Source("Hong Kong's technology shares", HONG_KONG),
    "^AXFJ": Source("Australian banks and insurers", SYDNEY),
    "^AXMJ": Source("Australian miners", SYDNEY),
    "XFN.TO": Source("Canadian banks and insurers", AMERICA),
    "XEG.TO": Source("Canadian oil and gas companies", AMERICA),
    "GDX": Source("Gold miners", AMERICA),
    "XLF": Source("US banks and insurers", AMERICA),
    # Smaller companies
    "^FTMC": Source("Mid-size British companies (FTSE 250)", LONDON),
    "^AMX": Source("Mid-size Dutch companies", FRANKFURT),
    "^AXSO": Source("Small Australian companies", SYDNEY),
    "^SPCDNX": Source("Small Canadian companies", AMERICA),
    # Fear
    "V2TX": Source("VSTOXX, Europe", None, "stoxx", "h_v2tx"),
    "V1X": Source("VDAX, Germany", None, "stoxx", "h_v1x"),
    "^AXVI": Source("VIX of Australia", SYDNEY),
    "^VXN": Source("VXN, Nasdaq 100", AMERICA),
    "^VXD": Source("VXD, Dow Jones", AMERICA),
    # Yields
    "GB10Y": Source("UK 10-year yield", None, "riksbank", "GBGVB10Y"),
    "GB5Y": Source("5-year yield", None, "riksbank", "GBGVB5Y"),
    "DE10Y": Source("German 10-year yield", None, "riksbank", "DEGVB10Y"),
    "DE5Y": Source("5-year yield", None, "riksbank", "DEGVB5Y"),
    "FR10Y": Source("French 10-year yield", None, "riksbank", "FRGVB10Y"),
    "FR5Y": Source("5-year yield", None, "riksbank", "FRGVB5Y"),
    "NL10Y": Source("Dutch 10-year yield", None, "riksbank", "NLGVB10Y"),
    "NL5Y": Source("5-year yield", None, "riksbank", "NLGVB5Y"),
    "SE10Y": Source("Swedish 10-year yield", None, "riksbank", "SEGVB10YC"),
    "SE5Y": Source("5-year yield", None, "riksbank", "SEGVB5YC"),
    "NO10Y": Source("Norwegian 10-year yield", None, "riksbank", "NOGVB10Y"),
    "JP10Y": Source("Japanese 10-year yield", None, "riksbank", "JPGVB10Y"),
    "JP5Y": Source("5-year yield", None, "riksbank", "JPGVB5Y"),
    "EU10Y": Source("Euro area 10-year yield", None, "ecb", "B.U2.EUR.4F.G_N_C.SV_C_YM.SR_10Y"),
    "EUAAA10Y": Source(
        "that of its safest countries", None, "ecb", "B.U2.EUR.4F.G_N_A.SV_C_YM.SR_10Y"
    ),
    "CA10Y": Source("Canadian 10-year yield", None, "bank_of_canada", "BD.CDN.10YR.DQ.YLD"),
    "CA5Y": Source("5-year yield", None, "bank_of_canada", "BD.CDN.5YR.DQ.YLD"),
    # Bonds
    "IBGL.L": Source("Bonds of euro governments", LONDON),
    "IGLT.L": Source("British government bonds", LONDON),
    "IITB.MI": Source("Italian government bonds", FRANKFURT),
    "CSBGC0.SW": Source("Swiss government bonds", FRANKFURT),
    "2510.T": Source("Japanese bonds", TOKYO),
    "IAF.AX": Source("Australian bonds", SYDNEY),
    "XGB.TO": Source("Canadian government bonds", AMERICA),
    "IHYG.L": Source("Bonds of risky European companies", LONDON),
    "SLXX.L": Source("Bonds of British companies", LONDON),
    "CRED.AX": Source("Bonds of Australian companies", SYDNEY),
    "XCB.TO": Source("Bonds of Canadian companies", AMERICA),
    # Currencies, which trade on after every close, and copper
    "GBPUSD=X": Source("The pound", None),
    "EURUSD=X": Source("The euro", None),
    "JPY=X": Source("The yen", None),
    "AUDUSD=X": Source("The Australian dollar", None),
    "CAD=X": Source("The Canadian dollar", None),
    "CHF=X": Source("The Swiss franc", None),
    "SEK=X": Source("The Swedish krona", None),
    "NOK=X": Source("The Norwegian krone", None),
    "ZAR=X": Source("The South African rand", None),
    "CNY=X": Source("The Chinese yuan", None),
    "HG=F": Source("Copper", None),
}
# These are there already, among the indices and what moves the shares.
OTHERS = {
    "US500": "S&P 500",
    "USTEC": "Nasdaq 100",
    "US2000": "Small US companies (Russell 2000)",
    "DE40": "Large German companies (DAX)",
    "MidDE50": "Mid-size German companies (MDAX)",
    "HK50": "Hang Seng",
    "CHINAH": "Hang Seng China",
    "JP225": "Nikkei 225",
    "VIX": "VIX",
    "SEMIS": "Chip shares",
    "US10Y": "US 10-year yield",
    "US3M": "3-month yield",
    "BONDS": "US government bonds",
    "CREDIT": "Bonds of risky US companies",
    "DXY": "The dollar",
}
FACTORS = {"US10Y": AMERICA, "US3M": AMERICA, "VIX": AMERICA, "SEMIS": AMERICA, "BONDS": AMERICA,
           "CREDIT": AMERICA, "DXY": None, "GOLD": None, "WTI": None}  # fmt: skip
WORLD = ("GOLD", "WTI", "HG=F", "US500", "VIX", "US10Y")  # seen by every index
BRANCHES = tuple(s for s in SOURCES if s.endswith(".DE"))  # of the STOXX 600


@dataclass(frozen=True)
class Home:
    region: str
    banks: str | None = None
    special: str | None = None  # the branch that matters most
    wide: str | None = None  # the smaller companies at home, or the larger ones
    fear: str | None = None
    ten: str | None = None
    short: str | None = None
    spread: tuple[str, str] | None = None  # its yield, and that of the safest neighbour
    bonds: str | None = None
    credit: str | None = None
    currency: str = ""
    per_dollar: bool = False  # the price is that of a dollar, so it falls when the currency rises
    calendar: str | None = None

    @property
    def sources(self) -> set[str]:
        fields = (self.region, self.banks, self.special, self.wide, self.fear, self.ten, self.short)
        fields += (self.bonds, self.credit, self.currency, *(self.spread or ()))
        return {s for s in fields if s} | (set(BRANCHES) if self.region == "^STOXX" else set())


def _europe(**own) -> Home:
    usual = {
        "region": "^STOXX",
        "banks": "EXV1.DE",
        "fear": "V2TX",
        "ten": "EU10Y",
        "bonds": "IBGL.L",
        "credit": "IHYG.L",
        "currency": "EURUSD=X",
        "calendar": "EU",
    }
    return Home(**usual | own)


def _germany(**own) -> Home:
    return _europe(fear="V1X", ten="DE10Y", short="DE5Y", calendar="DE", **own)


def _america(fear: str, wide: str = "US2000") -> Home:
    return Home(
        region="USTEC",
        banks="XLF",
        special="SEMIS",
        wide=wide,
        fear=fear,
        ten="US10Y",
        short="US3M",
        bonds="BONDS",
        credit="CREDIT",
        currency="DXY",
        calendar="US",
    )


def _hong_kong(wide: str) -> Home:
    """Its dollar is tied to that of the US, and so are its yields."""
    return Home("000001.SS", "^HSNF", "3033.HK", wide, ten="US10Y", currency="CNY=X",
                per_dollar=True, calendar="CN")  # fmt: skip


_SAFE = ("EU10Y", "EUAAA10Y")
HOMES = {
    "US500": _america("VIX"),
    "USTEC": _america("^VXN"),
    "US30": _america("^VXD"),
    "US2000": _america("VIX", wide="US500"),
    "DE40": _germany(special="EXV5.DE", wide="MidDE50"),
    "MidDE50": _germany(special="EXH4.DE", wide="DE40"),
    "TecDE30": _germany(special="EXV3.DE", wide="MidDE50"),
    "F40": _europe(special="EXH7.DE", ten="FR10Y", short="FR5Y", spread=("FR10Y", "DE10Y"),
                   calendar="FR"),
    "ES35": _europe(special="EXH9.DE", spread=_SAFE, calendar="ES"),
    "IT40": _europe(special="EXH1.DE", spread=_SAFE, bonds="IITB.MI", calendar="IT"),
    "NETH25": _europe(special="EXV3.DE", wide="^AMX", ten="NL10Y", short="NL5Y",
                      spread=("NL10Y", "DE10Y")),
    "UK100": _europe(special="EXH1.DE", wide="^FTMC", ten="GB10Y", short="GB5Y", bonds="IGLT.L",
                     credit="SLXX.L", currency="GBPUSD=X", calendar="GB"),
    "SWI20": _europe(special="EXV4.DE", ten="DE10Y", short="DE5Y", bonds="CSBGC0.SW",
                     currency="CHF=X", per_dollar=True, calendar="CH"),
    "SE30": _europe(special="EXH4.DE", ten="SE10Y", short="SE5Y", currency="SEK=X",
                    per_dollar=True),
    "NOR25": _europe(special="EXH1.DE", ten="NO10Y", currency="NOK=X", per_dollar=True),
    "SA40": Home("EEM", special="GDX", currency="ZAR=X", per_dollar=True),
    "JP225": Home("^N300", "1615.T", ten="JP10Y", short="JP5Y", bonds="2510.T", currency="JPY=X",
                  per_dollar=True, calendar="JP"),
    "HK50": _hong_kong("CHINAH"),
    "CHINAH": _hong_kong("HK50"),
    "AUS200": Home("JP225", "^AXFJ", "^AXMJ", "^AXSO", "^AXVI", bonds="IAF.AX", credit="CRED.AX",
                   currency="AUDUSD=X", calendar="AU"),
    "CA60": Home("US500", "XFN.TO", "XEG.TO", "^SPCDNX", "VIX", "CA10Y", "CA5Y", bonds="XGB.TO",
                 credit="XCB.TO", currency="CAD=X", per_dollar=True, calendar="CA"),
}  # fmt: skip


# ---------------------------------------------------------------------- dates
class Calendar(NamedTuple):
    bank: str  # whose decisions count
    prices: str
    jobs: str | None


CALENDARS = {
    "US": Calendar("US", "CPI m/m", "Nonfarm Payrolls"),
    "GB": Calendar("GB", "CPI y/y", "Unemployment Rate"),
    "EU": Calendar("EU", "CPI y/y", "Unemployment Rate"),
    "DE": Calendar("EU", "CPI m/m", "Unemployment Rate"),
    "FR": Calendar("EU", "CPI m/m", "Unemployment Rate"),
    "ES": Calendar("EU", "CPI m/m", "Unemployment Rate"),
    "IT": Calendar("EU", "CPI m/m", "Unemployment Rate"),
    "CH": Calendar("CH", "CPI y/y", "Unemployment Rate"),
    "JP": Calendar("JP", "CPI y/y", "Unemployment Rate"),
    "AU": Calendar("AU", "CPI q/q", "Employment Change"),
    "CA": Calendar("CA", "CPI y/y", "Employment Change"),
    "CN": Calendar("US", "CPI y/y", None),
}
BANKS = {
    "US": ("Fed", "Fed Interest Rate Decision"),
    "GB": ("Bank of England", "BoE Interest Rate Decision"),
    "EU": ("ECB", "ECB Interest Rate Decision"),
    "CH": ("Swiss National Bank", "SNB Interest Rate Decision"),
    "JP": ("Bank of Japan", "BoJ Interest Rate Decision"),
    "AU": ("Reserve Bank of Australia", "RBA Interest Rate Decision"),
    "CA": ("Bank of Canada", "BoC Interest Rate Decision"),
}
COUNTRIES = {"US": "US", "GB": "UK", "EU": "euro area", "DE": "German", "FR": "French",
             "ES": "Spanish", "IT": "Italian", "CH": "Swiss", "JP": "Japanese",
             "AU": "Australian", "CA": "Canadian", "CN": "Chinese"}  # fmt: skip
ZONES = {
    "US": "America/New_York",
    "CA": "America/New_York",
    "GB": "Europe/London",
    "CH": "Europe/Zurich",
    "JP": "Asia/Tokyo",
    "AU": "Australia/Sydney",
    "CN": "Asia/Hong_Kong",
}
EURO_ZONE = "Europe/Berlin"  # of all others
# Decisions between the planned meetings: nobody could know that they were coming.
UNPLANNED = {
    "US": SURPRISES,
    "GB": {date(2008, 10, 8), date(2020, 3, 11), date(2020, 3, 19)},
    "EU": {date(2008, 10, 8)},
    "CH": {date(2008, 10, 8), date(2008, 11, 6), date(2008, 11, 20), date(2015, 1, 15)},
    "JP": {date(2009, 12, 1), date(2010, 5, 10), date(2010, 8, 30), date(2011, 3, 14),
           date(2020, 3, 16), date(2020, 5, 22)},
    "AU": {date(2020, 3, 19)},
    "CA": {date(2008, 10, 8), date(2020, 3, 13), date(2020, 3, 27)},
}  # fmt: skip


def _dates() -> dict[str, tuple[str, str]]:
    """The country and the title of all that the indices look at, under our own name."""
    found = {f"{c} bank": (c, title) for c, (_, title) in BANKS.items()}
    for c, calendar in CALENDARS.items():
        found[f"{c} prices"] = (c, calendar.prices)
        if calendar.jobs:
            found[f"{c} jobs"] = (c, calendar.jobs)
    return found


async def load(
    db: asyncpg.Pool | asyncpg.Connection, since: date | None = None
) -> tuple[dict[tuple[str, str], Series], dict[str, np.ndarray]]:
    """Everything that the models of both kinds look at."""
    series, events = await study_facts.load(db, since)
    for name, (country, title) in _dates().items():
        found = await db.fetch(
            "SELECT DISTINCT (v.event_time AT TIME ZONE $3)::date FROM calendar_values v"
            " JOIN calendar_events e ON e.id = v.event_id"
            " WHERE e.country = $1 AND e.name = $2 AND v.gone_at IS NULL ORDER BY 1",
            *(country, title, ZONES.get(country, EURO_ZONE)),
        )
        surprises = UNPLANNED.get(country, set()) if name.endswith(" bank") else set()
        events[name] = np.array([r[0] for r in found if r[0] not in surprises], "datetime64[D]")
    return series, events


# ---------------------------------------------------------------------- which day is known
def _place(symbol: str) -> tuple[tuple[str, str], Market | None]:
    """Where its prices are kept, and when its day is over."""
    if symbol in SOURCES:
        return ("home", symbol), SOURCES[symbol].market
    if symbol in FACTORS:
        return ("factor", symbol), FACTORS[symbol]
    return ("index", symbol), market_of("index", symbol)


def clock(kind: str, symbol: str) -> Market:
    """The market whose close decides when there are new prices of it."""
    if kind == "home":
        return SOURCES[symbol].market or AMERICA
    return market_of(kind, symbol)


def needed(symbol: str) -> list[tuple[str, str]]:
    """What must have been read before this index is predicted. The numbers of central banks come
    when they come, and are not waited for."""
    found = HOMES[symbol].sources | set(WORLD)
    if symbol in AMERICAN:
        found.add("USTEC")
    return sorted(_place(s)[0] for s in found if s not in SOURCES or SOURCES[s].origin == "yahoo")


def _over(market: Market | None, own: Market) -> bool:
    """Whether its day is over when that of `own` is, in winter and in summer."""
    days = (date(2025, 1, 8), date(2025, 7, 9))
    return market is not None and all(market.closing(d) <= own.closing(d) for d in days)


NOTHING = np.array([], float)


class World:
    """What the indices have in common."""

    def __init__(self, series: dict[tuple[str, str], Series], events: dict[str, np.ndarray]):
        self.series, self.events = series, events
        self._own: dict[str, dict[str, np.ndarray]] = {}
        shares = [s for (kind, _), s in series.items() if kind == "share"]
        self.nasdaq_breadth = breadth(shares, series["index", "USTEC"].day)
        self.europe_breadth = self._branches()

    def of(self, symbol: str) -> Series:
        """Without any day, if there are no prices of it."""
        place, _ = _place(symbol)
        empty = np.array([], "datetime64[D]")
        return self.series.get(place) or Series(symbol, place[0], empty, *[NOTHING] * 6)

    def facts_of(self, symbol: str) -> dict[str, np.ndarray]:
        if symbol not in self._own:
            self._own[symbol] = own_facts(self.of(symbol))
        return self._own[symbol]

    def _branches(self) -> np.ndarray:
        """How many branches of the STOXX 600 are above their average of 50 days."""
        days = self.of("^STOXX").day
        above, counted = np.zeros(len(days)), np.zeros(len(days))
        for symbol in BRANCHES:
            own = self.of(symbol).day
            if not len(own):
                continue
            at = np.searchsorted(own, days, side="right") - 1
            value = np.where(at < 0, np.nan, self.facts_of(symbol)["above_50"][np.maximum(at, 0)])
            above += np.where(np.isnan(value), 0, value > 0)
            counted += ~np.isnan(value)
        return np.where(counted >= 5, above / np.maximum(counted, 1), np.nan)


@np.errstate(divide="ignore", invalid="ignore")
def facts_of(s: Series, world: World) -> np.ndarray:
    """A row for each day of the index, a column for each name in INDEX_FACTS."""
    home, days, own_market = HOMES[s.symbol], s.day, market_of("index", s.symbol)
    american = s.symbol in AMERICAN
    own = own_facts(s)
    facts = dict.fromkeys(INDEX_FACTS.names, np.full(len(days), np.nan)) | own
    for name in ("gap", "in_day"):
        facts[name] = np.where(_copied(s), np.nan, own[name])

    def known(symbol: str, values: np.ndarray) -> np.ndarray:
        """The last value that everybody knew at the end of each day."""
        of = world.of(symbol).day
        if not len(of):
            return np.full(len(days), np.nan)
        side = "right" if _over(_place(symbol)[1], own_market) else "left"
        at = np.searchsorted(of, days, side=side) - 1
        old = (days - of[np.maximum(at, 0)]).astype(int) > TOO_OLD
        return np.where((at < 0) | old, np.nan, values[np.maximum(at, 0)])

    def move(symbol: str | None, n: int) -> np.ndarray | float:
        return known(symbol, world.facts_of(symbol)[f"move_{n}"]) if symbol else np.nan

    def level(symbol: str | None, how: Callable = lambda c: c) -> np.ndarray | float:
        return known(symbol, how(world.of(symbol).close)) if symbol else np.nan

    def change(n: int, how: Callable = lambda c: c) -> Callable:
        return lambda c: how(c) - ago(how(c), n)

    region = home.region
    for n in (1, 5, 20):
        facts[f"home_{n}"] = move(region, n)
    facts["home_above_200"] = known(region, world.facts_of(region)["above_200"])
    facts["home_size"] = known(region, world.facts_of(region)["size"])
    if american:
        facts["breadth"] = known("USTEC", world.nasdaq_breadth)
    elif region == "^STOXX":
        facts["breadth"] = known(region, world.europe_breadth)
    facts["banks_5"] = move(home.banks, 5) - facts["home_5"]
    facts["special_5"] = move(home.special, 5) - facts["home_5"]
    facts["wide_5"] = move(home.wide, 5) - own["move_5"]
    facts["fear"], facts["fear_5"] = level(home.fear, np.log), level(home.fear, change(5, np.log))
    # Fear against how much the market really moves.
    usual = facts["home_size"] if american else own["size"]
    facts["fear_more"] = facts["fear"] - np.log(100 * np.sqrt(252)) - usual

    for n in (1, 5, 20):
        facts[f"yield_{n}"] = level(home.ten, change(n))
    facts["curve"] = level(home.ten) - level(home.short)
    if home.spread:
        ours, safest = home.spread
        facts["spread_5"] = level(ours, change(5)) - level(safest, change(5))
    facts["bonds_5"], facts["credit_5"] = move(home.bonds, 5), move(home.credit, 5)
    for n in (1, 5):
        facts[f"currency_{n}"] = move(home.currency, n) * (-1 if home.per_dollar else 1)
    for name, symbol in (("gold", "GOLD"), ("oil", "WTI"), ("copper", "HG=F")):
        facts[f"{name}_5"] = move(symbol, 5)

    facts["weekday"] = ((days.astype("datetime64[D]").astype(int) + 3) % 7).astype(float)
    of_month = (days - days.astype("datetime64[M]").astype("datetime64[D]")).astype(int) + 1
    facts["month_turn"] = ((of_month <= 3) | (of_month >= 28)).astype(float)
    if home.calendar:
        bank = CALENDARS[home.calendar].bank
        facts["to_bank"] = _until(world.events.get(f"{bank} bank"), days)
        facts["to_inflation"] = _until(world.events.get(f"{home.calendar} prices"), days)
        facts["to_jobs"] = _until(world.events.get(f"{home.calendar} jobs"), days)
    if not american:
        for n in (1, 5):
            facts[f"us_{n}"] = move("US500", n)
        facts["us_fear"] = level("VIX", np.log)
        facts["us_fear_5"] = level("VIX", change(5, np.log))
        facts["us_yield_5"] = level("US10Y", change(5))
        facts["to_fed"] = _until(world.events.get("US bank"), days)

    other = "US500" if american else region
    if s.symbol != other and len(rival := world.of(other).day):
        # If its day is not over yet, compare with its day before.
        later = 0 if _over(_place(other)[1], own_market) else 1
        moved = rival + np.timedelta64(later, "D")
        facts |= against(s, Series(other, "index", moved, *prices_of(world.of(other))))
    rows = {name: np.broadcast_to(facts[name], len(days)) for name in INDEX_FACTS.names}
    return as_table(rows, INDEX_FACTS.names)


def _copied(s: Series) -> np.ndarray:
    """Yahoo repeats the last close as the opening price of some indices, on some or all days."""
    same = np.cumsum(s.open == ago(s.close, 1)).astype(float)
    n = np.arange(1, len(same) + 1)
    return (same - np.where(n > 250, ago(same, 250), 0)) / np.minimum(n, 250) > COPIED


def _until(dates: np.ndarray | None, days: np.ndarray) -> np.ndarray:
    """Days until the next of these dates."""
    if dates is None or not len(dates):
        return np.full(len(days), np.nan)
    following = np.searchsorted(dates, days, side="right")
    known = following < len(dates)
    away = np.full(len(days), FAR)
    away[known] = (dates[following[known]] - days[known]).astype(int)
    return np.where(days < dates[0] - EARLY, np.nan, np.minimum(away, FAR))


def table(series: dict[tuple[str, str], Series], events: dict[str, np.ndarray], kind: str) -> Table:
    """All rows of one kind, with what its models see."""
    if kind == "share":
        market = study_facts.Market(series, events)
        return study_facts.table(
            series, kind, lambda s: study_facts.facts_of(s, market), SHARE_FACTS
        )
    world = World(series, events)
    return study_facts.table(series, kind, lambda s: facts_of(s, world), INDEX_FACTS)
