"""The facts, the models and the walk through the years, with invented prices."""

import numpy as np
import pytest

from macro_terminal import study_backtest as backtest
from macro_terminal import study_facts as facts
from macro_terminal.study_facts import NAMES, Series
from macro_terminal.study_models import INSIDE, Logistic, Trees, told_by_logistic

DAYS = np.arange("2007-01-01", "2016-01-01", dtype="datetime64[D]")
DAYS = DAYS[np.is_busday(DAYS)]


def series(symbol, kind, seed, *, days=DAYS, member=None):
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(rng.normal(0.0002, 0.01, len(days))))
    start = close * np.exp(rng.normal(0, 0.004, len(days)))
    high = np.maximum(start, close) * np.exp(np.abs(rng.normal(0, 0.003, len(days))))
    low = np.minimum(start, close) * np.exp(-np.abs(rng.normal(0, 0.003, len(days))))
    volume = rng.integers(1000, 5000, len(days)).astype(float)
    if kind == "share" and member is None:
        member = np.ones(len(days), dtype=bool)
    return Series(symbol, kind, days, start, high, low, close, volume, np.zeros(len(days)), member)


@pytest.fixture(scope="module")
def world():
    names = [("index", s) for s in ("USTEC", "US500", "DE40")]
    names += [("share", f"S{i:02}") for i in range(12)]
    factors = ("VIX", "DXY", "US10Y", "US3M", "GOLD", "WTI", "SEMIS", "CREDIT", "BONDS")
    names += [("factor", s) for s in factors]
    found = {(k, s): series(s, k, i) for i, (k, s) in enumerate(names)}
    events = {name: DAYS[10 + i :: 21] for i, name in enumerate(facts.EVENTS)}
    return found, events


@pytest.mark.parametrize("kind", ["share", "index"])
def test_a_past_day_looks_the_same_then_and_now(world, kind):
    prices, events = world
    everything = facts.table(prices, events, kind)
    for day in (DAYS[300], DAYS[1234]):
        then = facts.table({k: s.until(day) for k, s in prices.items()}, events, kind)
        now, last = everything.day == day, then.day == day
        assert now.sum() == last.sum() > 0
        np.testing.assert_array_equal(everything.facts[now], then.facts[last])
        assert np.isnan(then.moves[last]).all(), "what comes next is not known yet"


def column(table, name):
    return table.facts[:, NAMES.index(name)]


def test_europe_does_not_see_new_york_of_the_same_day(world):
    prices, events = world
    before = facts.table(prices, events, "index")
    day = DAYS[500]
    changed = dict(prices)
    for key in (("index", "USTEC"), ("index", "US500"), ("factor", "VIX"), ("factor", "US10Y")):
        s = prices[key]
        close = np.where(s.day == day, s.close * 1.05, s.close)
        changed[key] = Series(*(s.symbol, s.kind, s.day, s.open, s.high, s.low, close), s.volume,
                              s.dividend)  # fmt: skip
    after = facts.table(changed, events, "index")
    same_day = before.day == day
    german = same_day & (before.symbol == before.symbols.index("DE40"))
    american = same_day & (before.symbol == before.symbols.index("US500"))
    np.testing.assert_array_equal(before.facts[german], after.facts[german])
    assert column(before, "index_1")[american] != column(after, "index_1")[american]


def test_a_payout_and_a_split_are_no_moves():
    s = series("S", "share", 1, days=DAYS[:100])
    plain = facts.returns(s)
    s.close[50:] -= 30
    s.dividend[50] = 30
    assert facts.returns(s)[50] == pytest.approx(plain[50])
    halves = Series(*("S", "share", s.day), *(p / 2 for p in (s.open, s.high, s.low, s.close)),
                    s.volume * 2, s.dividend / 2, s.member)  # fmt: skip
    for name, values in facts.own_facts(halves).items():
        np.testing.assert_allclose(values, facts.own_facts(s)[name], atol=1e-9, err_msg=name)


def test_only_days_of_membership_are_used(world):
    prices, events = world
    member = (DAYS >= DAYS[700]) & (DAYS < DAYS[900])
    prices = prices | {("share", "S00"): series("S00", "share", 3, member=member)}
    table = facts.table(prices, events, "share")
    days = table.day[table.symbol == table.symbols.index("S00")]
    assert (days[0], days[-1]) == (DAYS[700], DAYS[899])


def test_days_to_an_event(world):
    prices, events = world
    table = facts.table(prices, events | {"fed": DAYS[[400, 420]]}, "index")
    away = {d: f for d, f in zip(table.day, column(table, "to_fed"), strict=True)}
    assert away[DAYS[399]] == (DAYS[400] - DAYS[399]).astype(int)
    assert away[DAYS[400]] == facts.FAR, "the one of today is over"
    assert away[DAYS[1000]] == facts.FAR, "there is none"


def test_what_came_next(world):
    prices, events = world
    table = facts.table(prices, events, "index")
    s = prices["index", "DE40"]
    row = np.flatnonzero((table.symbol == table.symbols.index("DE40")) & (table.day == DAYS[800]))
    assert table.moves[row][0] == pytest.approx(np.log(s.close[[801, 802, 803]] / s.close[800]))


# ---------------------------------------------------------------------- the models
@pytest.fixture
def lesson():
    """Rows in which one fact decides, and one tells how far it goes."""
    rng = np.random.default_rng(5)
    x = rng.normal(0, 1, (6000, len(NAMES))).astype(np.float32)
    x[::7, NAMES.index("gap")] = np.nan
    size = -4 + 0.5 * x[:, NAMES.index("size")]
    move = np.exp(size) * (0.8 * x[:, NAMES.index("move_5")] + rng.normal(0, 1, len(x)))
    day = DAYS[np.arange(len(x)) // 3]
    return x, size, move, day


def test_both_kinds_learn_the_reason_and_the_range(lesson):
    x, size, move, day = lesson
    old, new = slice(0, 4500), slice(4500, None)
    logistic, trees = Logistic(x[old]), Trees()
    for model in (logistic, trees):
        learned = model.learn(x[old], move[old] > 0)
        more = {"why": True} if model is trees else {}
        answer = model.chance(learned, x[new], **more)
        assert ((answer.chance > 0.5) == (move[new] > 0)).mean() > 0.68
        assert NAMES[np.abs(answer.why).mean(axis=0).argmax()] == "move_5"
        _, low, high = model.range(model.learn_size(x[old], size[old], move[old], day[old]), x[new])
        inside = ((move[new] > low) & (move[new] < high)).mean()
        assert inside == pytest.approx(INSIDE[1] - INSIDE[0], abs=0.05)
        assert np.corrcoef(high - low, np.exp(size[new]))[0, 1] > 0.8


def test_the_reasons_add_up(lesson):
    x, _, move, _ = lesson
    trees = Trees()
    model = trees.learn(x, move > 0)
    explained = trees.chance(model, x[:50], why=True)
    np.testing.assert_allclose(explained.chance, trees.chance(model, x[:50]).chance, atol=1e-6)
    logistic = Logistic(x)
    answer = logistic.chance(logistic.learn(x, move > 0), x[:50])
    answer.size = np.zeros(50)
    told = told_by_logistic(answer)
    np.testing.assert_allclose(told[:, 2:].sum(axis=1), answer.why.sum(axis=1), rtol=1e-4)


def test_no_year_learns_from_itself(world, monkeypatch):
    """Changing what happens from a year on must not change the predictions before it."""
    prices, events = world
    monkeypatch.setattr(backtest, "FIRST_LOGISTIC", 2012)
    table = facts.table(prices, events, "index")
    goal = backtest.Target(3, against=False)
    first = backtest.logistic_years(table, goal, 2015)
    trees = backtest.trees_year(table, goal, 2014, first["told"])
    later = table.day >= np.datetime64("2014-01-01")
    table.moves[later] *= -1
    second = backtest.logistic_years(table, goal, 2015)
    now = table.day < np.datetime64("2015-01-01")
    np.testing.assert_array_equal(first["chance"][now], second["chance"][now])
    again = backtest.trees_year(table, goal, 2014, second["told"])
    for name, answer in trees.items():
        for part in ("chance", "low", "high"):
            np.testing.assert_array_equal(getattr(answer, part), getattr(again[name], part))
    end = table.day >= np.datetime64("2015-01-01")
    assert (first["chance"][end] != second["chance"][end]).any(), "2015 has learned from 2014"


# ---------------------------------------------------------------------- judging
def test_luck_is_counted_in_days_and_not_in_rows():
    rng = np.random.default_rng(3)
    day = np.repeat(DAYS[:250], 100)
    shared = np.repeat(rng.normal(0, 1, 250), 100)
    mean, luck = backtest.lead(day, shared)
    assert luck > 0.05, "250 days of chance"
    assert mean == pytest.approx(shared.mean())
    assert backtest.lead(day, shared + 0.5)[1] < 0.001


def test_judging_against_the_usual_direction():
    day = np.repeat(DAYS[:200], 2)
    move = np.tile([0.01, -0.01], 200)
    usual = np.full(400, 0.53)
    perfect = backtest.judge(day, move, np.where(move > 0, 0.9, 0.1), usual)
    assert (perfect["right"], perfect["usual_right"]) == (1.0, 0.5)
    assert perfect["skill"] > 0.9
    same = backtest.judge(day, move, usual, usual)
    assert (same["more_right"], same["skill"], same["luck"]) == (0.0, 0.0, 1.0)
