"""The three models together: learn from all years, be kept as bytes, and predict one day."""

import json
import zlib
from collections.abc import Callable
from dataclasses import dataclass

import lightgbm
import numpy as np

from . import study_goods, study_home
from .study_backtest import Target, logistic_years, targets
from .study_facts import HORIZONS, FactSet, Table
from .study_models import BOTH, LOGISTIC, TREES, Answer, Logistic, Scale, Trees, told_by_logistic

KINDS = {
    "share": "Nasdaq 100 shares",
    "index": "stock indices",
    "metals": "metals",
    "energy": "oil and gas prices",
}
FACTS = study_home.FACTS | study_goods.FACTS
METHODS = {1: LOGISTIC, 2: BOTH, 3: TREES}  # as in the table study_predictions
REASONS = 5  # kept of each prediction


def columns(seen: FactSet) -> list[str]:
    """The facts, and what LightGBM + Logistic also sees: what Logistic said, in this order."""
    return [*seen.names, "said_odds", "said_size", *(f"said_{group}" for group in seen.groups)]


@dataclass
class Learned:
    """What the models of one target know."""

    seen: FactSet
    usual: float
    logistic: Logistic
    weights: np.ndarray
    sizes: tuple[np.ndarray, np.ndarray]
    trees: dict[str, tuple[lightgbm.Booster, tuple[lightgbm.Booster, np.ndarray]]]


def learn(table: Table, target: Target, trees: Trees) -> Learned:
    """From every row whose result is known."""
    move, column = target.of(table), HORIZONS.index(target.ahead)
    known = ~np.isnan(move)
    facts, up, size = table.facts[known], move[known] > 0, table.sizes[known, column]
    logistic = Logistic(facts, table.seen)
    weights = logistic.learn(facts, up)
    sizes = logistic.learn_size(facts, size, move[known], table.day[known])
    # The trees must learn from what Logistic says of days that it has not seen.
    last = int(str(table.day.max())[:4])
    told = logistic_years(table, target, last)["told"]
    rows = known & ~np.isnan(told[:, 0])
    found = {}
    for name in (BOTH, TREES):
        seen = np.column_stack([table.facts, told]) if name == BOTH else table.facts
        found[name] = (
            trees.learn(seen[rows], move[rows] > 0),
            trees.learn_size(seen[rows], table.sizes[rows, column], move[rows], table.day[rows]),
        )
    return Learned(table.seen, float(up.mean()), logistic, weights, sizes, found)


def answers(learned: Learned, facts: np.ndarray, trees: Trees) -> dict[str, Answer]:
    """What each model says, with its reasons."""
    first = learned.logistic.chance(learned.weights, facts)
    first.size, first.low, first.high = learned.logistic.range(learned.sizes, facts)
    told = told_by_logistic(first, learned.seen)
    result = {LOGISTIC: first}
    for name, (chance, sizes) in learned.trees.items():
        seen = np.column_stack([facts, told]) if name == BOTH else facts
        answer = trees.chance(chance, seen, why=True)
        answer.size, answer.low, answer.high = trees.range(sizes, seen)
        result[name] = answer
    return result


def strongest(why: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The columns that added or took most of each row, and how much, the strongest first."""
    order = np.argsort(-np.abs(why), axis=1, kind="stable")[:, :REASONS]
    return order, np.take_along_axis(why, order, axis=1)


# ---------------------------------------------------------------------- as bytes
def pack(learned: list[Learned]) -> bytes:
    """JSON, because a pickle could run a program when it is opened."""
    parts = [
        {
            "usual": m.usual,
            "scale": {k: v.tolist() for k, v in vars(m.logistic.scale).items()},
            "weights": m.weights.tolist(),
            "sizes": [part.tolist() for part in m.sizes],
            "trees": {
                name: [chance.model_to_string(), size.model_to_string(), spread.tolist()]
                for name, (chance, (size, spread)) in m.trees.items()
            },
        }
        for m in learned
    ]
    return zlib.compress(
        json.dumps({"facts": columns(learned[0].seen), "targets": parts}).encode(), 9
    )


def unpack(saved: bytes) -> list[Learned]:
    content = json.loads(zlib.decompress(saved))
    seen = next((s for s in FACTS.values() if columns(s) == content["facts"]), None)
    if seen is None:
        raise ValueError("These models know other facts than this version of the app.")
    result = []
    for part in content["targets"]:
        logistic = Logistic.__new__(Logistic)
        logistic.scale = Scale.__new__(Scale)
        vars(logistic.scale).update({k: np.array(v) for k, v in part["scale"].items()})
        logistic.columns = Logistic.columns_of(seen)
        trees = {
            name: (
                lightgbm.Booster(model_str=chance),
                (lightgbm.Booster(model_str=size), np.array(spread)),
            )
            for name, (chance, size, spread) in part["trees"].items()
        }
        weights, spread = (np.array(p) for p in part["sizes"])
        result.append(
            Learned(
                seen, part["usual"], logistic, np.array(part["weights"]), (weights, spread), trees
            )
        )
    return result


def learn_all(
    table: Table, kind: str, trees: Trees, tell: Callable[[int, int], None]
) -> list[Learned]:
    goals = targets(kind)
    result = []
    for n, target in enumerate(goals):
        tell(n, len(goals))
        result.append(learn(table, target, trees))
    return result
