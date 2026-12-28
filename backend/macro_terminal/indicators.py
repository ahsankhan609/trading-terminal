"""Indicators for the charts.

Each one is an `Indicator` in `INDICATORS`: its inputs, its lines, and a function that gets the
candles and the inputs and returns one array for each line, as long as the candles, with NaN where
there is no value yet. The interface draws whatever is described here.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Literal

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, Field

from .candles import ICMARKETS_CLOCK, utc_to_server
from .charts import Bar, Timeframe, step

Values = NDArray[np.float64]
LONG = ("1d", "1w", "1mo", "3mo", "6mo", "12mo")


class Candles:
    def __init__(self, bars: list[Bar]) -> None:
        self.time = np.array([b.time for b in bars], dtype=np.int64)
        table = np.array([b[1:] for b in bars], dtype=np.float64).reshape(len(bars), 5)
        self.open, self.high, self.low, self.close, self.volume = table.T


class Input(BaseModel):
    id: str
    label: str
    default: float
    min: float = 1
    max: float = 500
    whole: bool = True


class Line(BaseModel):
    id: str
    label: str
    style: Literal["line", "histogram"] = "line"
    tone: Literal["up", "down"] | None = None  # the colours of rising and falling candles


class Indicator(BaseModel):
    id: str
    name: str
    description: str
    inputs: list[Input]
    lines: list[Line]
    overlay: bool = False  # drawn over the candles, and not in a pane of its own
    band: tuple[str, str] | None = None  # the space between these two lines is filled
    levels: list[float] = []
    decimals: int | None = None  # as many as the price has, if not given
    intraday: bool = False  # has no meaning in candles of a day or longer
    volume: bool = False  # needs volume
    calculate: Callable[..., dict[str, Values]] = Field(exclude=True)
    warm_up: Callable[..., int] = Field(exclude=True)  # candles needed before the first one shown
    # How many candles each line is moved to the right, or to the left if negative.
    shifts: Callable[..., dict[str, int]] = Field(default=lambda **_: {}, exclude=True)


class Series(BaseModel):
    times: list[int]
    lines: dict[str, list[float | None]]
    after: dict[str, list[float | None]]  # values that belong after the newest candle


# ---------------------------------------------------------------- building blocks
def _windows(values: Values, n: int) -> Values:
    return np.lib.stride_tricks.sliding_window_view(values, n)


def _padded(values: Values, size: int) -> Values:
    return np.concatenate([np.full(size - len(values), np.nan), values])


def _rolling(values: Values, n: int, how: Callable[..., Values]) -> Values:
    if len(values) < n:
        return np.full(len(values), np.nan)
    return _padded(how(_windows(values, n), axis=1), len(values))


def sma(values: Values, n: int) -> Values:
    return _rolling(values, n, np.mean)


def smoothed(values: Values, n: int, weight: float) -> Values:
    """An average in which each new value has this weight. It starts from a plain average."""
    out = np.full(len(values), np.nan)
    first = int(np.argmax(~np.isnan(values))) if len(values) else 0
    if len(values) - first < n:
        return out
    last = float(np.mean(values[first : first + n]))
    out[first + n - 1] = last
    for i in range(first + n, len(values)):
        last += weight * (float(values[i]) - last)
        out[i] = last
    return out


def ema(values: Values, n: int) -> Values:
    return smoothed(values, n, 2 / (n + 1))


def wilder(values: Values, n: int) -> Values:
    return smoothed(values, n, 1 / n)


# ---------------------------------------------------------------- indicators
def _rsi(c: Candles, length: int) -> dict[str, Values]:
    change = np.diff(c.close, prepend=np.nan)
    up = wilder(np.where(np.isnan(change), np.nan, np.maximum(change, 0)), length)
    down = wilder(np.where(np.isnan(change), np.nan, np.maximum(-change, 0)), length)
    total = up + down
    # Without any movement there is no strength in either direction.
    ratio = np.divide(up, total, out=np.full(len(total), 0.5), where=total > 0)
    return {"rsi": np.where(np.isnan(total), np.nan, 100 * ratio)}


def _atr(c: Candles, length: int) -> dict[str, Values]:
    before = np.concatenate([c.close[:1], c.close[:-1]])
    reach = np.maximum(c.high, before) - np.minimum(c.low, before)
    return {"atr": wilder(reach, length)}


def _macd(c: Candles, fast: int, slow: int, signal: int) -> dict[str, Values]:
    macd = ema(c.close, fast) - ema(c.close, slow)
    average = ema(macd, signal)
    return {"histogram": macd - average, "macd": macd, "signal": average}


def _bollinger(c: Candles, length: int, width: float) -> dict[str, Values]:
    middle, spread = sma(c.close, length), _rolling(c.close, length, np.std) * width
    return {"upper": middle + spread, "middle": middle, "lower": middle - spread}


def _vwap(c: Candles) -> dict[str, Values]:
    price = (c.high + c.low + c.close) / 3
    volume = np.nan_to_num(c.volume)
    # A new average starts with each trading day, which is midnight on the broker's clock.
    days = [utc_to_server(datetime.fromtimestamp(t, UTC), ICMARKETS_CLOCK) // 86400 for t in c.time]
    out = np.full(len(price), np.nan)
    money = traded = 0.0
    for i, day in enumerate(days):
        if i == 0 or day != days[i - 1]:
            money = traded = 0.0
        money += price[i] * volume[i]
        traded += volume[i]
        if traded:
            out[i] = money / traded
    return {"vwap": out}


def _ichimoku(
    c: Candles, conversion: int, base: int, span: int, displacement: int
) -> dict[str, Values]:
    def middle(n: int) -> Values:
        return (_rolling(c.high, n, np.max) + _rolling(c.low, n, np.min)) / 2

    fast, slow = middle(conversion), middle(base)
    return {
        "conversion": fast,
        "base": slow,
        "span_a": (fast + slow) / 2,
        "span_b": middle(span),
        "lagging": c.close.copy(),
    }


def _length(default: int, label: str = "Length") -> Input:
    return Input(id="length", label=label, default=default)


INDICATORS = {
    i.id: i
    for i in (
        Indicator(
            id="sma",
            name="SMA",
            description="Simple moving average",
            inputs=[_length(20)],
            lines=[Line(id="sma", label="SMA")],
            overlay=True,
            calculate=lambda c, length: {"sma": sma(c.close, length)},
            warm_up=lambda length: length,
        ),
        Indicator(
            id="ema",
            name="EMA",
            description="Exponential moving average",
            inputs=[_length(20)],
            lines=[Line(id="ema", label="EMA")],
            overlay=True,
            calculate=lambda c, length: {"ema": ema(c.close, length)},
            warm_up=lambda length: 8 * length,
        ),
        Indicator(
            id="bollinger",
            name="Bollinger Bands",
            description="A moving average with a band of standard deviations around it",
            inputs=[
                _length(20),
                Input(id="width", label="Deviations", default=2, min=0.1, max=10, whole=False),
            ],
            lines=[
                Line(id="upper", label="Upper"),
                Line(id="middle", label="Middle"),
                Line(id="lower", label="Lower"),
            ],
            overlay=True,
            band=("upper", "lower"),
            calculate=_bollinger,
            warm_up=lambda length, width: length,
        ),
        Indicator(
            id="vwap",
            name="VWAP",
            description="Average price of the day, weighted by volume",
            inputs=[],
            lines=[Line(id="vwap", label="VWAP")],
            overlay=True,
            intraday=True,
            volume=True,
            calculate=_vwap,
            warm_up=lambda: 0,
        ),
        Indicator(
            id="ichimoku",
            name="Ichimoku Cloud",
            description="Trend, support and resistance from the middle of past ranges",
            inputs=[
                Input(id="conversion", label="Conversion", default=9),
                Input(id="base", label="Base", default=26),
                Input(id="span", label="Span B", default=52),
                Input(id="displacement", label="Displacement", default=26, max=200),
            ],
            lines=[
                Line(id="conversion", label="Conversion"),
                Line(id="base", label="Base"),
                Line(id="span_a", label="Span A", tone="up"),
                Line(id="span_b", label="Span B", tone="down"),
                Line(id="lagging", label="Lagging"),
            ],
            overlay=True,
            band=("span_a", "span_b"),
            calculate=_ichimoku,
            warm_up=lambda conversion, base, span, displacement: (
                max(conversion, base, span) + displacement
            ),
            shifts=lambda displacement, **_: {
                "span_a": displacement - 1,
                "span_b": displacement - 1,
                "lagging": 1 - displacement,
            },
        ),
        Indicator(
            id="rsi",
            name="RSI",
            description="Relative strength index",
            inputs=[_length(14)],
            lines=[Line(id="rsi", label="RSI")],
            levels=[30, 70],
            decimals=2,
            calculate=_rsi,
            warm_up=lambda length: 15 * length,
        ),
        Indicator(
            id="macd",
            name="MACD",
            description="Distance between two moving averages, and its own average",
            inputs=[
                Input(id="fast", label="Fast", default=12),
                Input(id="slow", label="Slow", default=26),
                Input(id="signal", label="Signal", default=9),
            ],
            lines=[
                Line(id="histogram", label="Histogram", style="histogram"),
                Line(id="macd", label="MACD"),
                Line(id="signal", label="Signal"),
            ],
            levels=[0],
            calculate=_macd,
            warm_up=lambda fast, slow, signal: 8 * (max(fast, slow) + signal),
        ),
        Indicator(
            id="atr",
            name="ATR",
            description="Average true range: how far the price moves in one candle",
            inputs=[_length(14)],
            lines=[Line(id="atr", label="ATR")],
            calculate=_atr,
            warm_up=lambda length: 15 * length,
        ),
    )
}


def read_inputs(indicator: Indicator, given: dict[str, str]) -> dict[str, float]:
    """Raises ValueError with a message for the user."""
    values: dict[str, float] = {}
    for i in indicator.inputs:
        try:
            value = float(given.get(i.id, i.default))
        except ValueError:
            raise ValueError(f"{i.label} must be a number.") from None
        if not i.min <= value <= i.max or (i.whole and value != int(value)):
            kind = "a whole number" if i.whole else "a number"
            raise ValueError(f"{i.label} must be {kind} from {i.min:g} to {i.max:g}.")
        values[i.id] = int(value) if i.whole else value
    return values


def warm_up(indicator: Indicator, timeframe: Timeframe, inputs: dict[str, float]) -> int:
    """How many candles before the first one shown are needed."""
    if indicator.intraday:  # it starts again every day, so the whole first day
        return 0 if timeframe in LONG else timedelta(days=1) // step(timeframe)
    return indicator.warm_up(**inputs)


def calculate(
    indicator: Indicator, bars: list[Bar], inputs: dict[str, float], count: int
) -> Series:
    """The values for the last `count` candles. The ones before them are only for warming up."""
    candles = Candles(bars)
    shifts = indicator.shifts(**inputs)
    size, shown = len(bars), max(0, len(bars) - count)
    lines: dict[str, list[float | None]] = {}
    after: dict[str, list[float | None]] = {}
    for id, values in indicator.calculate(candles, **inputs).items():
        shift = shifts.get(id, 0)
        moved = np.full(size, np.nan)
        if shift >= 0:
            moved[shift:] = values[: max(0, size - shift)]
        else:
            moved[:shift] = values[-shift:]
        lines[id] = _to_list(moved[shown:])
        after[id] = _to_list(values[max(0, size - shift) :]) if shift > 0 else []
    return Series(times=candles.time[shown:].tolist(), lines=lines, after=after)


def _to_list(values: Values) -> list[float | None]:
    return [None if v != v else v for v in values.tolist()]
