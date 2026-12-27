"""The facts, the models and the walk through the years, with invented prices."""

import numpy as np
import pytest

from macro_terminal import study_backtest as backtest
from macro_terminal import study_facts as facts
from macro_terminal import study_home as home
from macro_terminal.study import INDICES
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
    names = [("index", s) for s in ("USTEC", "US500", "DE40", "UK100", "JP225")]
    names += [("share", f"S{i:02}") for i in range(12)]
    factors = ("VIX", "DXY", "US10Y", "US3M", "GOLD", "WTI", "SEMIS", "CREDIT", "BONDS")
    names += [("factor", s) for s in factors]
    names += [("home", s) for s in home.SOURCES if s != "IGLT.L"]  # one that is missing
    found = {(k, s): series(s, k, i) for i, (k, s) in enumerate(names)}
    dates = [*facts.EVENTS, *home._dates()]
    events = {name: DAYS[10 + i :: 21] for i, name in enumerate(dates)}
    return found, events


@pytest.mark.parametrize("kind", ["share", "index"])
def test_a_past_day_looks_the_same_then_and_now(world, kind):
    prices, events = world
    everything = home.table(prices, events, kind)
    for day in (DAYS[300], DAYS[1234]):
        then = home.table({k: s.until(day) for k, s in prices.items()}, events, kind)
        now, last = everything.day == day, then.day == day
        assert now.sum() == last.sum() > 0
        np.testing.assert_array_equal(everything.facts[now], then.facts[last])
        assert np.isnan(then.moves[last]).all(), "what comes next is not known yet"


def column(table, name):
    return table.facts[:, table.seen.names.index(name)]


def on(table, symbol, day, name):
    row = (table.symbol == table.symbols.index(symbol)) & (table.day == day)
    return column(table, name)[row].item()


def with_a_jump(prices, key, day):
    """The same prices, but one close is another."""
    s = prices[key]
    close = np.where(s.day == day, s.close * 1.05, s.close)
    rest = (s.volume, s.dividend, s.member)
    return prices | {key: Series(s.symbol, s.kind, s.day, s.open, s.high, s.low, close, *rest)}


@pytest.mark.parametrize(
    ("source", "changes", "stays"),
    [
        (("index", "US500"), "USTEC", "DE40"),  # New York is still open when Europe has closed
        (("factor", "VIX"), "US500", "UK100"),
        (("home", "^STOXX"), "UK100", None),  # both close at the same moment
        (("home", "^N300"), "JP225", None),
        (("home", "GB10Y"), None, "UK100"),  # published on the next day
        (("home", "GBPUSD=X"), None, "UK100"),  # trades on after the close
        (("home", "V1X"), None, "DE40"),
    ],
)
def test_only_what_was_known_at_the_close_is_seen(world, source, changes, stays):
    prices, events = world
    day, following = DAYS[500], DAYS[501]
    before = home.table(prices, events, "index")
    after = home.table(with_a_jump(prices, source, day), events, "index")

    def same(symbol, day):
        rows = (before.symbol == before.symbols.index(symbol)) & (before.day == day)
        return np.array_equal(before.facts[rows], after.facts[rows], equal_nan=True)

    if changes:
        assert not same(changes, day)
    if stays:
        assert same(stays, day) and not same(stays, following)


def test_every_index_has_facts_of_its_own_country(world):
    prices, events = world
    before = home.table(prices, events, "index")
    after = home.table(with_a_jump(prices, ("home", "GB10Y"), DAYS[500]), events, "index")
    changed = (np.nan_to_num(before.facts) != np.nan_to_num(after.facts)).any(axis=1)
    assert {before.symbols[i] for i in before.symbol[changed]} == {"UK100"}
    day = DAYS[600]
    assert np.isnan(on(before, "UK100", day, "bonds_5")), "there are no prices of it"
    assert not np.isnan(on(before, "DE40", day, "bonds_5"))
    assert np.isnan(on(before, "USTEC", day, "us_1")), "America is its home"
    assert on(before, "UK100", day, "to_bank") != on(before, "JP225", day, "to_bank")


def test_a_currency_that_is_the_price_of_a_dollar_is_turned_round(world):
    prices, events = world
    table = home.table(with_a_jump(prices, ("home", "JPY=X"), DAYS[500]), events, "index")
    assert on(table, "JP225", DAYS[501], "currency_1") < -2, "a dearer dollar is a weaker yen"
    table = home.table(with_a_jump(prices, ("home", "GBPUSD=X"), DAYS[500]), events, "index")
    assert on(table, "UK100", DAYS[501], "currency_1") > 2


def test_opening_prices_that_repeat_the_last_close_are_not_used(world):
    prices, events = world
    s = prices["index", "UK100"]
    start = s.open.copy()
    start[400:] = s.close[399:-1]
    copied = Series("UK100", "index", s.day, start, s.high, s.low, s.close, s.volume, s.dividend)
    table = home.table(prices | {("index", "UK100"): copied}, events, "index")
    assert not np.isnan(on(table, "UK100", DAYS[399], "gap"))
    assert np.isnan(on(table, "UK100", DAYS[450], "gap"))
    assert np.isnan(on(table, "UK100", DAYS[450], "in_day"))


def test_an_old_number_is_not_used(world):
    prices, events = world
    s = prices["home", "GB10Y"]
    stopped = s.until(DAYS[500])
    table = home.table(prices | {("home", "GB10Y"): stopped}, events, "index")
    assert not np.isnan(on(table, "UK100", DAYS[504], "yield_1"))
    assert np.isnan(on(table, "UK100", DAYS[515], "yield_1"))


def test_all_sources_are_used_and_known():
    used = set().union(*(h.sources for h in home.HOMES.values())) | set(home.WORLD)
    assert set(home.SOURCES) <= used, "nothing is read for nobody"
    assert used <= set(home.SOURCES) | set(home.OTHERS) | set(home.FACTORS)
    assert set(home.HOMES) == {symbol for symbol, *_ in INDICES}
    for symbol in home.HOMES:
        for kind, name in home.needed(symbol):
            assert home.clock(kind, name)
            assert kind != "home" or home.SOURCES[name].origin == "yahoo"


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
    table = home.table(prices, events, "share")
    days = table.day[table.symbol == table.symbols.index("S00")]
    assert (days[0], days[-1]) == (DAYS[700], DAYS[899])


def test_days_to_an_event(world):
    prices, events = world
    table = home.table(prices, events | {"fed": DAYS[[400, 420]]}, "share")
    away = {d: f for d, f in zip(table.day, column(table, "to_fed"), strict=True)}
    assert away[DAYS[399]] == (DAYS[400] - DAYS[399]).astype(int)
    assert away[DAYS[400]] == facts.FAR, "the one of today is over"
    assert away[DAYS[1000]] == facts.FAR, "there is none"


def test_what_came_next(world):
    prices, events = world
    table = home.table(prices, events, "index")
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
    table = home.table(prices, events, "index")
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
