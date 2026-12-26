"""What the models see, in words: fixed sentences in English and Urdu, without any AI.

They tell what moved the model. That is not the same as what moves the market.
"""

import math
from collections.abc import Callable

from pydantic import BaseModel

from .study_facts import FAR, GROUP_OF, NAMES
from .study_learn import COLUMNS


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


def label(name: str) -> Words:
    """Also of what LightGBM + Logistic took over from Logistic."""
    if name in FACTS:
        english, urdu, _ = FACTS[name]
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
    group = GROUPS[of]
    return Words(
        english=f"What Logistic says about: {group.english}",
        urdu=f"Logistic کا کہنا، اس بارے میں: {group.urdu}",
    )


def value(name: str, seen: list[float]) -> Words | None:
    if name not in FACTS:
        return None
    number = seen[NAMES.index(name)]
    return None if math.isnan(number) else FACTS[name][2](number)


def facts(seen: list[float]) -> list[Fact]:
    return [Fact(name=n, group=GROUP_OF[n], label=label(n), value=value(n, seen)) for n in NAMES]


def all_labels() -> list[Words]:
    return [label(name) for name in COLUMNS]
