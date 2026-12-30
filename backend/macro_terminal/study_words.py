"""What the models see, in words: fixed sentences in English and Urdu, without any AI.

They tell what moved the model. That is not the same as what moves the market.
"""

import math
from collections.abc import Callable

from pydantic import BaseModel

from . import study_goods
from .study_facts import FAR, SHARE_FACTS
from .study_home import (
    AMERICAN,
    BANKS,
    CALENDARS,
    COUNTRIES,
    HOMES,
    INDEX_FACTS,
    OTHERS,
    SOURCES,
    Home,
)


class Words(BaseModel):
    english: str
    urdu: str


class Fact(BaseModel):
    name: str
    group: str
    label: Words
    value: Words | None  # None: it was not known


def _same(text: str) -> Words:
    return Words(english=text, urdu=text)


def _usual(v: float) -> Words:
    return Words(english=f"{v:+.1f} usual moves", urdu=f"{v:+.1f} عام moves")


def _times(v: float) -> Words:
    return Words(english=f"{math.exp(v):.1f} times as usual", urdu=f"عام سے {math.exp(v):.1f} گنا")


def _per_day(v: float) -> Words:
    return Words(english=f"{math.exp(v):.1%} a day", urdu=f"روزانہ {math.exp(v):.1%}")


def _percent(v: float) -> Words:
    return _same(f"{v:.0%}")


def _change(v: float) -> Words:
    return _same(f"{math.exp(v) - 1:+.0%}")


def _points(v: float) -> Words:
    return Words(english=f"{v:+.2f} points", urdu=f"{v:+.2f} points")


def _number(v: float) -> Words:
    return _same(f"{v:.1f}")


def _signed(v: float) -> Words:
    return _same(f"{v:+.1f}")


def _level(v: float) -> Words:
    return _same(f"{math.exp(v):.1f}")


def _days(most: float) -> Callable[[float], Words]:
    def show(v: float) -> Words:
        if v >= most:
            return Words(english=f"{most:.0f} days or more", urdu=f"{most:.0f} دن یا زیادہ")
        return Words(english=f"{v:.0f} day{'' if v == 1 else 's'}", urdu=f"{v:.0f} دن")

    return show


def _weekday(v: float) -> Words:
    names = ("Monday پیر", "Tuesday منگل", "Wednesday بدھ", "Thursday جمعرات", "Friday جمعہ",
             "Saturday ہفتہ", "Sunday اتوار")  # fmt: skip
    english, urdu = names[int(v)].split()
    return Words(english=english, urdu=urdu)


def _yes(v: float) -> Words:
    return Words(english="yes", urdu="ہاں") if v else Words(english="no", urdu="نہیں")


FACTS: dict[str, tuple[str, str, Callable[[float], Words]]] = {
    "move_1": ("Move of the last day", "آخری دن کی move", _usual),
    "move_5": ("Move of the last 5 days", "آخری 5 دنوں کی move", _usual),
    "move_20": ("Move of the last 20 days", "آخری 20 دنوں کی move", _usual),
    "move_60": ("Move of the last 60 days", "آخری 60 دنوں کی move", _usual),
    "move_250": (
        "Move of the last year, without the last month",
        "پچھلے سال کی move، آخری مہینے کے بغیر",
        _usual,
    ),
    "above_20": ("Distance to its 20-day average", "20 دن کی average سے فاصلہ", _usual),
    "above_50": ("Distance to its 50-day average", "50 دن کی average سے فاصلہ", _usual),
    "above_200": ("Distance to its 200-day average", "200 دن کی average سے فاصلہ", _usual),
    "place_250": (
        "Place between the low (0%) and high (100%) of the year",
        "سال کے low (0%) اور high (100%) کے درمیان جگہ",
        _percent,
    ),
    "below_high": ("Distance to the high of the year", "سال کے high سے فاصلہ", _usual),
    "gap": ("Gap at the last opening", "آخری opening پر gap", _usual),
    "in_day": ("Move from the opening to the close", "opening سے close تک کی move", _usual),
    "place_in_day": (
        "Close between the low (0%) and high (100%) of the day",
        "دن کے low (0%) اور high (100%) کے درمیان close",
        _percent,
    ),
    "best_20": ("Best day of the last 20", "آخری 20 دنوں کا سب سے اچھا دن", _usual),
    "size": ("How much it usually moves", "عام طور پر کتنا move کرتا ہے", _per_day),
    "size_5": ("Moves of the last 5 days", "آخری 5 دنوں کی moves کا سائز", _times),
    "size_20": (
        "Moves of the last 20 days, against the year",
        "آخری 20 دنوں کی moves، پورے سال کے مقابلے میں",
        _times,
    ),
    "range_5": ("Daily range of the last 5 days", "آخری 5 دنوں کی daily range", _times),
    "since_shock": ("Since the last shock", "آخری بڑے جھٹکے کو", _days(90.0)),
    "volume_1": ("Volume of the last day", "آخری دن کا volume", _times),
    "volume_5": ("Volume of the last 5 days", "آخری 5 دنوں کا volume", _times),
    "against_5": ("Against the market in 5 days", "5 دنوں میں market کے مقابلے میں", _usual),
    "against_20": ("Against the market in 20 days", "20 دنوں میں market کے مقابلے میں", _usual),
    "against_60": ("Against the market in 60 days", "60 دنوں میں market کے مقابلے میں", _usual),
    "beta": (
        "How far it goes when the market moves 1%",
        "market 1% چلے تو یہ کتنا چلتا ہے",
        lambda v: _same(f"{v:.1f}%"),
    ),
    "together": (
        "How much it moves together with the market (1 is always)",
        "market کے ساتھ کتنا چلتا ہے (1 کا مطلب ہمیشہ)",
        _number,
    ),
    "index_1": ("Nasdaq 100: the last day", "Nasdaq 100: آخری دن", _usual),
    "index_5": ("Nasdaq 100: the last 5 days", "Nasdaq 100: آخری 5 دن", _usual),
    "index_20": ("Nasdaq 100: the last 20 days", "Nasdaq 100: آخری 20 دن", _usual),
    "index_above_200": (
        "Nasdaq 100: distance to its 200-day average",
        "Nasdaq 100: 200 دن کی average سے فاصلہ",
        _usual,
    ),
    "index_size": (
        "Nasdaq 100: how much it usually moves",
        "Nasdaq 100: عام طور پر کتنا move کرتا ہے",
        _per_day,
    ),
    "breadth": (
        "Shares of the Nasdaq 100 above their 50-day average",
        "Nasdaq 100 کے کتنے shares اپنی 50 دن کی average سے اوپر ہیں",
        _percent,
    ),
    "chips_5": (
        "Chip shares against the Nasdaq 100 in 5 days",
        "5 دنوں میں chip shares، Nasdaq 100 کے مقابلے میں",
        _usual,
    ),
    "fear": ("Fear in the market (VIX)", "market میں خوف (VIX)", _level),
    "fear_5": ("Change of the VIX in 5 days", "5 دنوں میں VIX کی تبدیلی", _change),
    "fear_more": (
        "Fear (VIX) against the real moves",
        "خوف (VIX)، اصل moves کے مقابلے میں",
        _times,
    ),
    "yield_1": ("US 10-year yield: the last day", "US 10-year yield: آخری دن", _points),
    "yield_5": ("US 10-year yield: the last 5 days", "US 10-year yield: آخری 5 دن", _points),
    "yield_20": ("US 10-year yield: the last 20 days", "US 10-year yield: آخری 20 دن", _points),
    "curve": (
        "US 10-year yield less the 3-month yield",
        "US 10-year yield منفی 3-month yield",
        _points,
    ),
    "bonds_5": ("US bonds in 5 days", "5 دنوں میں US bonds", _usual),
    "credit_5": (
        "Bonds of risky companies in 5 days",
        "5 دنوں میں risky companies کے bonds",
        _usual,
    ),
    "dollar_5": ("The dollar in 5 days", "5 دنوں میں dollar", _usual),
    "gold_5": ("Gold in 5 days", "5 دنوں میں gold", _usual),
    "oil_5": ("Oil in 5 days", "5 دنوں میں oil", _usual),
    "weekday": ("Day of the week", "ہفتے کا دن", _weekday),
    "month_turn": ("End or start of the month", "مہینے کا آخر یا شروع", _yes),
    "to_fed": ("Until the next Fed decision", "Fed کے اگلے فیصلے تک", _days(FAR)),
    "to_jobs": ("Until the next US jobs report", "US jobs کی اگلی report تک", _days(FAR)),
    "to_inflation": (
        "Until the next US inflation (CPI)",
        "US inflation (CPI) کی اگلی report تک",
        _days(FAR),
    ),
}

GROUPS = {
    "trend": Words(english="Trend", urdu="Trend"),
    "day": Words(english="The last day", urdu="آخری دن"),
    "calm": Words(english="Calm or wild", urdu="پرسکون یا تیز"),
    "volume": Words(english="Volume", urdu="Volume"),
    "strength": Words(english="Against the market", urdu="market کے مقابلے میں"),
    "market": Words(english="The whole market", urdu="پوری market"),
    "rates": Words(english="Yields, dollar, gold and oil", urdu="Yields، dollar، gold اور oil"),
    "dates": Words(english="Dates", urdu="تاریخیں"),
}
HOME_GROUPS = GROUPS | {
    "strength": Words(english="Against its market", urdu="اپنی market کے مقابلے میں"),
    "market": Words(english="The market at home", urdu="اپنے ملک کی market"),
    "rates": Words(
        english="Yields, currency, gold, oil and copper",
        urdu="Yields، currency، gold، oil اور copper",
    ),
    "dates": Words(english="Dates at home", urdu="اپنے ملک کی تاریخیں"),
    "america": Words(english="America", urdu="امریکہ"),
}
NO_SOURCE = Words(english="no free source", urdu="کوئی مفت source نہیں")


def _named(symbol: str | None, instead: str) -> str:
    if symbol is None:
        return instead
    return SOURCES[symbol].name if symbol in SOURCES else OTHERS[symbol]


type Line = tuple[str, str, Callable[[float], Words], bool]  # and whether there is a source


def _home_facts(home: Home) -> dict[str, Line]:
    """The facts that differ from country to country, with the names of what is looked at."""
    market = _named(home.region, "")
    banks, branch = _named(home.banks, "Banks"), _named(home.special, "The main branch")
    wide = _named(home.wide, "Smaller companies")
    fear = f" ({_named(home.fear, '')})" if home.fear else ""
    ten, short = _named(home.ten, "10-year yield"), _named(home.short, "short yield")
    ours, safest = home.spread or (None, None)
    ours, safest = _named(ours, "Its yield"), _named(safest, "that of a safer country")
    bonds, credit = _named(home.bonds, "Government bonds"), _named(home.credit, "Company bonds")
    money = _named(home.currency, "Its currency")
    calendar = CALENDARS[home.calendar] if home.calendar else None
    bank = BANKS[calendar.bank][0] if calendar else "central bank"
    country = f"{COUNTRIES[home.calendar]} " if home.calendar else ""
    rival = "S&P 500" if home.region == "USTEC" else market  # it is the wider market of America
    whole = home.region in ("^STOXX", "USTEC")
    who = "Shares of the Nasdaq 100" if home.region == "USTEC" else "Branches of Europe"
    urdu_who = "Nasdaq 100 کے کتنے shares" if home.region == "USTEC" else "Europe کی کتنی branches"
    if not whole:
        who, urdu_who = "Shares", "کتنے shares"
    found: dict[str, Line] = {}

    def add(name: str, english: str, urdu: str, show: Callable, there: object = True) -> None:
        found[name] = (english, urdu, show, bool(there))

    for n in (5, 20, 60):
        add(f"against_{n}", f"Against {rival} in {n} days",
            f"{n} دنوں میں {rival} کے مقابلے میں", _usual)  # fmt: skip
    for n, english, urdu in ((1, "the last day", "آخری دن"), (5, "the last 5 days", "آخری 5 دن"),
                             (20, "the last 20 days", "آخری 20 دن")):  # fmt: skip
        add(f"home_{n}", f"{market}: {english}", f"{market}: {urdu}", _usual)
        add(f"yield_{n}", f"{ten}: {english}", f"{ten}: {urdu}", _points, home.ten)
        if n < 20:
            add(f"currency_{n}", f"{money}: {english}", f"{money}: {urdu}", _usual)
            add(f"us_{n}", f"S&P 500: {english}", f"S&P 500: {urdu}", _usual)
    add("home_above_200", f"{market}: distance to its 200-day average",
        f"{market}: 200 دن کی average سے فاصلہ", _usual)  # fmt: skip
    add("home_size", f"{market}: how much it usually moves",
        f"{market}: عام طور پر کتنا move کرتا ہے", _per_day)  # fmt: skip
    add("breadth", f"{who} above their 50-day average",
        f"{urdu_who} اپنی 50 دن کی average سے اوپر ہیں", _percent, whole)  # fmt: skip
    for name, what, there in (("banks_5", banks, home.banks), ("special_5", branch, home.special)):
        add(name, f"{what} against {market} in 5 days",
            f"5 دنوں میں {what}، {market} کے مقابلے میں", _usual, there)  # fmt: skip
    add("wide_5", f"{wide} against this index in 5 days",
        f"5 دنوں میں {wide}، اس index کے مقابلے میں", _usual, home.wide)  # fmt: skip
    add("fear", f"Fear in the market{fear}", f"market میں خوف{fear}", _level, home.fear)
    add("fear_5", f"Change of the fear in 5 days{fear}", f"5 دنوں میں خوف کی تبدیلی{fear}",
        _change, home.fear)  # fmt: skip
    add("fear_more", f"Fear against the real moves{fear}",
        f"خوف، اصل moves کے مقابلے میں{fear}", _times, home.fear)  # fmt: skip
    add("curve", f"{ten} less the {short}", f"{ten} منفی {short}", _points, home.short)
    add("spread_5", f"{ours} less {safest}: change in 5 days",
        f"{ours} منفی {safest}: 5 دنوں کی تبدیلی", _points, home.spread)  # fmt: skip
    add("bonds_5", f"{bonds} in 5 days", f"5 دنوں میں {bonds}", _usual, home.bonds)
    add("credit_5", f"{credit} in 5 days", f"5 دنوں میں {credit}", _usual, home.credit)
    add("copper_5", "Copper in 5 days", "5 دنوں میں copper", _usual)
    add("to_bank", f"Until the next decision of the {bank}", f"{bank} کے اگلے فیصلے تک",
        _days(FAR), calendar)  # fmt: skip
    add("to_jobs", f"Until the next {country}jobs report", f"{country}jobs کی اگلی report تک",
        _days(FAR), calendar and calendar.jobs)  # fmt: skip
    add("to_inflation", f"Until the next {country}inflation (CPI)",
        f"{country}inflation (CPI) کی اگلی report تک", _days(FAR), calendar)  # fmt: skip
    add("us_fear", "Fear in America (VIX)", "امریکہ میں خوف (VIX)", _level)
    add("us_fear_5", "Change of the VIX in 5 days", "5 دنوں میں VIX کی تبدیلی", _change)
    add("us_yield_5", "US 10-year yield: the last 5 days", "US 10-year yield: آخری 5 دن", _points)
    return found


GOODS_GROUPS = {k: v for k, v in GROUPS.items() if k not in ("volume", "strength")} | {
    "market": Words(
        english="Shares, fear, copper and credit", urdu="Shares، خوف، copper اور credit"
    ),
    "rates": Words(english="Dollar and yields", urdu="Dollar اور yields"),
    "funds": Words(english="What the large funds hold", urdu="بڑے funds کے پاس کیا ہے"),
    "technical": Words(english="Technical indicators", urdu="Technical indicators"),
}
METALS = Words(english="Real yields and inflation", urdu="Real yields اور inflation")
ENERGY = Words(english="Stocks, seasons and oil against oil", urdu="ذخیرے، موسم اور oil کا فرق")


def _share(v: float) -> Words:
    return _same(f"{v:+.0%}")


def _goods_facts(symbol: str) -> dict[str, Line]:
    """The facts that only gold, silver, oil and gas have."""
    good = study_goods.GOODS[symbol]
    metals, gas = good.group == "metals", symbol == "XNGUSD"
    fear = "of gold (GVZ)" if metals else "of oil (OVX)"
    urdu_fear = "gold کا خوف (GVZ)" if metals else "oil کا خوف (OVX)"
    stocks, urdu_stocks = ("Gas", "gas") if gas else ("Oil", "oil")
    other = "WTI" if symbol != "WTI" else "Brent"
    found: dict[str, Line] = {}

    def add(name: str, english: str, urdu: str, show: Callable, there: object = True) -> None:
        found[name] = (english, urdu, show, bool(there))

    add("shares_5", "S&P 500 in 5 days", "5 دنوں میں S&P 500", _usual)
    add("copper_5", "Copper in 5 days", "5 دنوں میں copper", _usual)
    add("dollar_1", "The dollar: the last day", "Dollar: آخری دن", _usual)
    add("dollar_20", "The dollar in 20 days", "20 دنوں میں dollar", _usual)
    add("funds", "Bets of the funds on a rise less those on a fall, of all contracts",
        "Funds کی rise پر شرطیں منفی fall پر شرطیں، سارے contracts میں سے", _share)  # fmt: skip
    add("funds_4", "Change of these bets in 4 weeks", "4 ہفتوں میں ان شرطوں کی تبدیلی", _share)
    add("funds_place", "These bets between the low (0%) and high (100%) of 3 years",
        "3 سال کے low (0%) اور high (100%) کے درمیان یہ شرطیں", _percent)  # fmt: skip
    add("own_fear", f"Fear in the options {fear}", f"Options میں {urdu_fear}", _level)
    add("own_fear_5", f"Change of the fear {fear} in 5 days", f"5 دنوں میں {urdu_fear}: تبدیلی",
        _change)  # fmt: skip
    if metals:
        for n in (5, 20):
            add(f"real_{n}", f"US yield after inflation (10 years): the last {n} days",
                f"Inflation کے بعد US yield (10 سال): آخری {n} دن", _points)  # fmt: skip
            add(f"inflation_{n}", f"Inflation that the bond market expects: the last {n} days",
                f"Bond market کی متوقع inflation: آخری {n} دن", _points)  # fmt: skip
        add("ratio_20", "Gold against silver in 20 days", "20 دنوں میں gold، silver کے مقابلے میں",
            _usual)  # fmt: skip
        add("ratio_place", "Gold against silver, between the low (0%) and high (100%) of the year",
            "Gold بمقابلہ silver، سال کے low (0%) اور high (100%) کے درمیان", _percent)  # fmt: skip
        add("vwap", "Close against the average price of the day (VWAP)",
            "دن کی average price (VWAP) کے مقابلے میں close", _usual)  # fmt: skip
    else:
        add("stocks_1", f"{stocks} in US storage: the last week, against the season",
            f"US میں {urdu_stocks} کا ذخیرہ: آخری ہفتہ، موسم کے مقابلے میں", _usual)  # fmt: skip
        add("stocks_8", f"{stocks} in US storage: 8 weeks, against the season",
            f"US میں {urdu_stocks} کا ذخیرہ: 8 ہفتے، موسم کے مقابلے میں", _usual)  # fmt: skip
        add("to_stocks", "Until the next storage report", "ذخیرے کی اگلی report تک", _days(FAR))
        add("spread", "Brent against WTI", "Brent، WTI کے مقابلے میں", _change, not gas)
        add("spread_5", "Brent against WTI: change in 5 days",
            "Brent، WTI کے مقابلے میں: 5 دنوں کی تبدیلی", _change, not gas)  # fmt: skip
        add("other_5", f"{other} in 5 days", f"5 دنوں میں {other}", _usual)
        add("summer", "Season: winter (−1) to summer (+1)", "موسم: سردی (−1) سے گرمی (+1)", _signed)
        add("spring", "Season: autumn (−1) to spring (+1)", "موسم: خزاں (−1) سے بہار (+1)", _signed)
    add("adx", "Strength of the trend (ADX 14)", "Trend کی طاقت (ADX 14)", _number)
    add("atr", "Daily range with gaps (ATR 14), against a usual move",
        "Gaps سمیت daily range (ATR 14)، عام move کے مقابلے میں", _times)  # fmt: skip
    add("rsi", "RSI 14", "RSI 14", _number)
    add("above_100", "Distance to its 100-day average (SMA)", "100 دن کی average (SMA) سے فاصلہ",
        _usual)  # fmt: skip
    add("averages", "50-day average (EMA) against that of 200 days",
        "50 دن کی average (EMA)، 200 دن والی کے مقابلے میں", _usual)  # fmt: skip
    return found


class Seen:
    """What the models saw of one instrument, and how to say it.

    `names` are those of its version. The first models of the indices, which had no facts of the
    home country, are explained with the words of the shares.
    """

    def __init__(self, names: list[str], numbers: list[float], symbol: str) -> None:
        self._numbers = dict(zip(names, numbers, strict=False))  # the facts come first
        self._at_home = HOMES[symbol] if "to_bank" in names else None
        self._american = symbol in AMERICAN
        self._facts: dict[str, Line] = {n: (*f, True) for n, f in FACTS.items()}
        self.groups = GROUPS
        if self._at_home:
            self._facts |= _home_facts(self._at_home)
            self.groups = HOME_GROUPS
            if self._american:  # it is its own home
                self.groups = {k: v for k, v in HOME_GROUPS.items() if k != "america"}
        self._good = study_goods.GOODS[symbol].group if "funds_4" in names else None
        if self._good:
            self._facts |= _goods_facts(symbol)
            self.groups = GOODS_GROUPS | {"own": METALS if self._good == "metals" else ENERGY}
        self._all_groups = HOME_GROUPS if self._at_home else self.groups

    def label(self, name: str) -> Words:
        """Also of what LightGBM + Logistic took over from Logistic."""
        if name in self._facts:
            english, urdu, *_ = self._facts[name]
            return Words(english=english, urdu=urdu)
        of = name.removeprefix("said_")
        if of == "odds":
            return Words(
                english="What Logistic says: its chance", urdu="Logistic کا کہنا: اس کا chance"
            )
        if of == "size":
            return Words(
                english="What Logistic says: how far it may move",
                urdu="Logistic کا کہنا: کتنی دور جا سکتا ہے",
            )
        group = self._all_groups[of]
        return Words(
            english=f"What Logistic says about: {group.english}",
            urdu=f"Logistic کا کہنا، اس بارے میں: {group.urdu}",
        )

    def value(self, name: str) -> Words | None:
        if name not in self._numbers:
            return None
        *_, show, there = self._facts[name]
        if not there:
            return NO_SOURCE
        number = self._numbers[name]
        return None if math.isnan(number) else show(number)

    def facts(self) -> list[Fact]:
        if self._good:
            group_of = study_goods.FACTS[self._good].group_of
        else:
            group_of = (INDEX_FACTS if self._at_home else SHARE_FACTS).group_of
        return [
            Fact(name=n, group=group_of[n], label=self.label(n), value=self.value(n))
            for n in self._numbers
            if group_of[n] in self.groups
            and not (n == "spread_5" and self._at_home and not self._at_home.spread)
        ]
