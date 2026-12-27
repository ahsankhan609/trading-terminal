"""Tests the models on past years, walking forward: each year is predicted by models that learned
only from the years before it.

Between learning and testing there is a gap, because the results of the last days that were learned
from reach into the next year.
"""

from dataclasses import dataclass
from math import erfc, sqrt

import numpy as np

from .study_facts import HORIZONS, Table
from .study_models import BOTH, LOGISTIC, TREES, USUAL, Answer, Logistic, Trees, told_by_logistic

FIRST_LOGISTIC = 2010  # learned from the years since 2007
FIRST_TEST = 2013  # the trees with Logistic need years that Logistic predicted without seeing them
GAP = np.timedelta64(7, "D")
RIVALS = (USUAL, LOGISTIC, BOTH, TREES)


@dataclass
class Target:
    """What is predicted: up or down, or better or worse than the Nasdaq 100."""

    ahead: int  # trading days
    against: bool

    def of(self, table: Table) -> np.ndarray:
        column = HORIZONS.index(self.ahead)
        move = table.moves[:, column]
        return move - table.others[:, column] if self.against else move


def targets(kind: str) -> list[Target]:
    against = (False, True) if kind == "share" else (False,)
    return [Target(n, a) for a in against for n in HORIZONS]


def of_year(table: Table, year: int) -> tuple[np.ndarray, np.ndarray]:
    """The rows to learn from, and those of the year."""
    start = np.datetime64(f"{year}-01-01")
    return table.day < start - GAP, (table.day >= start) & (
        table.day < np.datetime64(f"{year + 1}-01-01")
    )


def logistic_years(table: Table, target: Target, last: int) -> dict[str, np.ndarray]:
    """What Logistic said each year, and why. NaN before its first year."""
    move, column = target.of(table), HORIZONS.index(target.ahead)
    n = len(table.day)
    found = {k: np.full(n, np.nan, np.float32) for k in ("chance", "low", "high", "usual")}
    told = why = None
    for year in range(FIRST_LOGISTIC, last + 1):
        before, now = of_year(table, year)
        before = before & ~np.isnan(move)
        if not now.any():
            continue
        facts = table.facts[before]
        model = Logistic(facts, table.seen)
        up = move[before] > 0
        answer = model.chance(model.learn(facts, up), table.facts[now])
        sizes = model.learn_size(
            facts, table.sizes[before, column], move[before], table.day[before]
        )
        answer.size, answer.low, answer.high = model.range(sizes, table.facts[now])
        rows = told_by_logistic(answer, table.seen)
        if told is None:
            told = np.full((n, rows.shape[1]), np.nan, np.float32)
            why = np.full(table.facts.shape, np.nan, np.float32)
        told[now], why[now] = rows, answer.why
        found["chance"][now], found["usual"][now] = answer.chance, up.mean()
        found["low"][now], found["high"][now] = answer.low, answer.high
    return found | {"told": told, "why": why}


def trees_year(
    table: Table, target: Target, year: int, told: np.ndarray, *, threads: int = 2, why=False
) -> dict[str, Answer]:
    """What both kinds of trees say of the rows of the year. Both learn from the same rows, so
    that only what Logistic said makes a difference."""
    move, column = target.of(table), HORIZONS.index(target.ahead)
    before, now = of_year(table, year)
    before = before & ~np.isnan(move) & ~np.isnan(told[:, 0])
    trees, results = Trees(threads), {}
    for name in (TREES, BOTH):
        facts = table.facts if name == TREES else np.column_stack([table.facts, told])
        model = trees.learn(facts[before], move[before] > 0)
        answer = trees.chance(model, facts[now], why=why)
        sizes = trees.learn_size(
            facts[before], table.sizes[before, column], move[before], table.day[before]
        )
        answer.size, answer.low, answer.high = trees.range(sizes, facts[now])
        results[name] = answer
    return results


# ---------------------------------------------------------------------- judging
def lead(day: np.ndarray, difference: np.ndarray, lag: int = 5) -> tuple[float, float]:
    """The mean lead per day, and how likely chance alone gives one as large, in either direction.

    The results of one day belong together, because shares move together, so days are counted and
    not rows. Days near each other also share results (Newey and West's correction).
    """
    days, place = np.unique(day, return_inverse=True)
    daily = np.bincount(place, difference) / np.bincount(place)
    mean, n = daily.mean(), len(days)
    rest = daily - mean
    variance = rest @ rest / n
    for k in range(1, min(lag, n - 1) + 1):
        variance += 2 * (1 - k / (lag + 1)) * (rest[k:] @ rest[:-k]) / n
    if variance <= 0:
        return float(mean), 1.0
    return float(mean), _two_sided(mean / np.sqrt(variance / n))


def _two_sided(z: float) -> float:
    return erfc(abs(z) / sqrt(2))


def judge(day, move, chance, usual) -> dict[str, float]:
    """How often it was right, and how good the chances were, against the usual direction."""
    up = move > 0
    right, plain = (chance > 0.5) == up, (usual > 0.5) == up
    error, plain_error = (chance - up) ** 2, (usual - up) ** 2
    more, luck = lead(day, right.astype(float) - plain)
    better, luck_error = lead(day, plain_error - error)
    return {
        "rows": len(day),
        "right": float(right.mean()),
        "usual_right": float(plain.mean()),
        "more_right": more,
        "luck": luck,
        "skill": float(1 - error.mean() / plain_error.mean()),
        "better": better,
        "luck_skill": luck_error,
        "said_up": float((chance > 0.5).mean()),
    }
