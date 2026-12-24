"""The formulas, against values worked out in another way."""

import math
import statistics
from datetime import UTC, datetime

import pytest

from macro_terminal.charts import Bar
from macro_terminal.indicators import INDICATORS, calculate, read_inputs, warm_up

START = int(datetime(2026, 7, 6, 21, tzinfo=UTC).timestamp())  # midnight on the broker's clock
CLOSES = [100 + 5 * math.sin(i / 3) + i * 0.1 for i in range(400)]


def bars(closes=CLOSES, step=60, volume=10.0):
    return [
        Bar(START + i * step, c - 0.5, c + 1 + i % 3, c - 1 - i % 2, c, volume)
        for i, c in enumerate(closes)
    ]


def run(id, data=None, count=None, **given):
    data = bars() if data is None else data
    inputs = read_inputs(INDICATORS[id], {k: str(v) for k, v in given.items()})
    return calculate(INDICATORS[id], data, inputs, count or len(data))


def test_every_indicator_gives_every_line_for_every_candle():
    for id, indicator in INDICATORS.items():
        for size in (0, 1, 30, 400):
            series = run(id, bars(CLOSES[:size]))
            assert list(series.lines) == [line.id for line in indicator.lines]
            assert {len(v) for v in series.lines.values()} == {size}
        assert all(v[-30] is not None for v in series.lines.values())


def test_averages():
    sma = run("sma", length=5).lines["sma"]
    assert sma[:4] == [None] * 4
    assert sma[10] == pytest.approx(statistics.mean(CLOSES[6:11]))
    ema = run("ema", length=3).lines["ema"]
    assert ema[2] == pytest.approx(statistics.mean(CLOSES[:3]))
    assert ema[3] == pytest.approx(CLOSES[3] * 0.5 + ema[2] * 0.5)


def test_bollinger():
    lines = run("bollinger", length=10, width=1.5).lines
    spread = 1.5 * statistics.pstdev(CLOSES[41:51])
    assert lines["upper"][50] - lines["middle"][50] == pytest.approx(spread)
    assert lines["middle"][50] - lines["lower"][50] == pytest.approx(spread)


def test_rsi_of_wilders_own_example():
    """The well-known 14-day example, from StockCharts."""
    closes = [44.3389, 44.0902, 44.1497, 43.6124, 44.3278, 44.8264, 45.0955, 45.4245, 45.8433,
              46.0826, 45.8931, 46.0328, 45.6140, 46.2820, 46.2820, 46.0028, 46.0328]  # fmt: skip
    rsi = run("rsi", bars(closes)).lines["rsi"]
    assert rsi[13] is None
    assert rsi[14:] == pytest.approx([70.53, 66.32, 66.55], abs=0.02)
    assert run("rsi", bars([5.0] * 30)).lines["rsi"][-1] == 50
    assert run("rsi", bars([float(i) for i in range(30)])).lines["rsi"][-1] == 100


def test_atr_counts_the_jump_between_candles():
    data = [Bar(0, 10, 11, 9, 10, 1), Bar(60, 20, 21, 19, 20, 1), Bar(120, 20, 22, 20, 21, 1)]
    assert run("atr", data, length=2).lines["atr"] == [None, 6.5, 4.25]


def test_macd():
    lines = run("macd").lines
    fast, slow = (run("ema", length=n).lines["ema"][-1] for n in (12, 26))
    assert lines["macd"][-1] == pytest.approx(fast - slow)
    assert lines["histogram"][-1] == pytest.approx(lines["macd"][-1] - lines["signal"][-1])
    assert lines["macd"].index(next(v for v in lines["macd"] if v is not None)) == 25
    assert lines["signal"].index(next(v for v in lines["signal"] if v is not None)) == 33


def test_vwap_starts_again_every_trading_day():
    data = [
        Bar(START - 3600, 1, 1, 1, 1, 100),
        Bar(START, 10, 10, 10, 10, 1),
        Bar(START + 3600, 20, 20, 20, 20, 3),
    ]
    assert run("vwap", data).lines["vwap"] == [1, 10, 17.5]
    assert run("vwap", bars(volume=None)).lines["vwap"][-1] is None


def test_ichimoku_is_moved_forwards_and_backwards():
    series = run("ichimoku")
    data = bars()
    high, low = max(b.high for b in data[-26:]), min(b.low for b in data[-26:])
    assert series.lines["base"][-1] == pytest.approx((high + low) / 2)
    assert series.lines["lagging"][100] == CLOSES[125]
    assert series.lines["lagging"][-25:] == [None] * 25
    assert len(series.after["span_a"]) == len(series.after["span_b"]) == 25
    now = (series.lines["conversion"][-1] + series.lines["base"][-1]) / 2
    assert series.after["span_a"][-1] == pytest.approx(now)


def test_a_page_has_the_same_values_as_the_whole_series():
    """The candles before a page are enough to warm up on."""
    data = bars(CLOSES, step=1800)
    for id, indicator in INDICATORS.items():
        inputs = read_inputs(indicator, {})
        before = warm_up(indicator, "30m", inputs)
        assert before + 50 <= len(data)
        whole = run(id, data)
        page = calculate(indicator, data[-50 - before :], inputs, 50)
        for line, values in page.lines.items():
            for a, b in zip(values, whole.lines[line][-50:], strict=True):
                assert (a is None) == (b is None)
                assert a is None or a == pytest.approx(b, rel=1e-4, abs=1e-3), id


def test_wrong_inputs_are_explained():
    for value in ("0", "501", "2.5", "nan", "x"):
        with pytest.raises(ValueError, match="Length must be"):
            read_inputs(INDICATORS["sma"], {"length": value})
    assert read_inputs(INDICATORS["bollinger"], {"width": "2.5"}) == {"length": 20, "width": 2.5}
