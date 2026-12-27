"""The three models that compete, and the simple rule that they have to beat.

Logistic            a logistic regression on the facts, and a regression for the size of the moves.
LightGBM            many small decision trees on the same facts.
LightGBM + Logistic the same trees, which also see what Logistic predicted, and why.
Usual direction     always the direction that was more frequent in the years before.

The settings were chosen before the first test and are not tuned to its results.
"""

from dataclasses import dataclass

import lightgbm
import numpy as np

from .study_facts import SHARE_FACTS, FactSet

LOGISTIC, BOTH, TREES, USUAL = "Logistic", "LightGBM + Logistic", "LightGBM", "Usual direction"

SHRINK = 0.01  # holds the weights of Logistic small, because the facts are noisy
INSIDE = (0.1, 0.9)  # the range should hold 8 of 10 results
KEPT_BACK = 0.1  # of the days, the newest, to measure how wide the range has to be
TREE_SETTINGS = {
    "learning_rate": 0.03,
    "num_leaves": 15,
    "max_bin": 63,
    "feature_fraction": 0.5,
    "bagging_fraction": 0.5,
    "bagging_freq": 1,
    "lambda_l2": 10.0,
    "seed": 7,
    "deterministic": True,
    "force_col_wise": True,
    "verbose": -1,
}
ROUNDS = 300
LEAF = 0.005  # of all rows, at least so many in each leaf


class Scale:
    """Brings the facts to one size. What is missing counts as usual."""

    def __init__(self, facts: np.ndarray):
        self.low, self.high = np.nanpercentile(facts, [1, 99], axis=0)
        cut = np.clip(facts, self.low, self.high)
        self.mean = np.nan_to_num(np.nanmean(cut, axis=0))
        self.std = np.maximum(np.nan_to_num(np.nanstd(cut, axis=0)), 1e-6)

    def __call__(self, facts: np.ndarray) -> np.ndarray:
        scaled = (np.clip(facts, self.low, self.high) - self.mean) / self.std
        return np.nan_to_num(scaled).astype(np.float64)


def _logit(p: np.ndarray) -> np.ndarray:
    return np.log(p / (1 - p))


def _chance(odds: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-odds))


def _with_one(x: np.ndarray) -> np.ndarray:
    return np.column_stack([np.ones(len(x)), x])


def _fit_logistic(x: np.ndarray, up: np.ndarray) -> np.ndarray:
    """Newton's method. The first weight is that of the constant."""
    x = _with_one(x)
    weights = np.zeros(x.shape[1])
    weights[0] = _logit(np.clip(up.mean(), 0.01, 0.99))
    hold = np.full(x.shape[1], SHRINK * len(x))
    hold[0] = 0.0
    for _ in range(25):
        p = _chance(x @ weights)
        slope = x.T @ (up - p) - hold * weights
        curve = (x * (p * (1 - p))[:, None]).T @ x + np.diag(hold)
        step = np.linalg.solve(curve, slope)
        weights += step
        if np.abs(step).max() < 1e-8:
            break
    return weights


def _fit_line(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    x = _with_one(x)
    hold = np.full(x.shape[1], SHRINK * len(x))
    hold[0] = 0.0
    return np.linalg.solve(x.T @ x + np.diag(hold), x.T @ y)


def _split(day: np.ndarray) -> np.ndarray:
    """True for the older rows, false for the days that are kept back."""
    days = np.unique(day)
    return day < days[int(len(days) * (1 - KEPT_BACK))]


def _spread(moves: np.ndarray, size: np.ndarray) -> np.ndarray:
    return np.quantile(moves / np.exp(size), INSIDE)


@dataclass
class Answer:
    """For each row: the chance, why, and the range."""

    chance: np.ndarray
    why: np.ndarray | None  # how much each fact added to the odds
    low: np.ndarray | None = None
    high: np.ndarray | None = None
    size: np.ndarray | None = None


class Logistic:
    def __init__(self, facts: np.ndarray, seen: FactSet = SHARE_FACTS):
        self.scale = Scale(facts)
        self.columns = self.columns_of(seen)

    @staticmethod
    def columns_of(seen: FactSet) -> list[int]:
        return [seen.names.index(n) for n in seen.sizes]

    def learn(self, facts: np.ndarray, up: np.ndarray) -> np.ndarray:
        return _fit_logistic(self.scale(facts), up)

    def chance(self, weights: np.ndarray, facts: np.ndarray) -> Answer:
        why = self.scale(facts) * weights[1:]
        return Answer(_chance(weights[0] + why.sum(axis=1)), why.astype(np.float32))

    def learn_size(self, facts, size, moves, day) -> tuple[np.ndarray, np.ndarray]:
        x, old = self.scale(facts)[:, self.columns], _split(day)
        first = _fit_line(x[old], size[old])
        spread = _spread(moves[~old], _with_one(x[~old]) @ first)
        return _fit_line(x, size), spread

    def range(self, learned, facts) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        weights, spread = learned
        size = _with_one(self.scale(facts)[:, self.columns]) @ weights
        return size, spread[0] * np.exp(size), spread[1] * np.exp(size)


class Trees:
    def __init__(self, threads: int = 2):
        self.threads = threads

    def _train(self, facts, target, objective: str) -> lightgbm.Booster:
        leaf = max(20, int(len(facts) * LEAF))
        settings = TREE_SETTINGS | {
            "objective": objective,
            "min_data_in_leaf": leaf,
            "num_threads": self.threads,
        }
        return lightgbm.train(settings, lightgbm.Dataset(facts, target), ROUNDS)

    def learn(self, facts: np.ndarray, up: np.ndarray) -> lightgbm.Booster:
        return self._train(facts, up, "binary")

    def chance(self, model: lightgbm.Booster, facts: np.ndarray, *, why: bool = False) -> Answer:
        if not why:
            return Answer(model.predict(facts, num_threads=self.threads), None)
        parts = model.predict(facts, pred_contrib=True, num_threads=self.threads)
        return Answer(_chance(parts.sum(axis=1)), parts[:, :-1].astype(np.float32))

    def learn_size(self, facts, size, moves, day) -> tuple[lightgbm.Booster, np.ndarray]:
        old = _split(day)
        first = self._train(facts[old], size[old], "regression")
        spread = _spread(moves[~old], first.predict(facts[~old], num_threads=self.threads))
        return self._train(facts, size, "regression"), spread

    def range(self, learned, facts) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        model, spread = learned
        size = model.predict(facts, num_threads=self.threads)
        return size, spread[0] * np.exp(size), spread[1] * np.exp(size)


def told_by_logistic(answer: Answer, seen: FactSet = SHARE_FACTS) -> np.ndarray:
    """What LightGBM + Logistic sees besides the facts: the odds, the size, and the reasons."""
    groups = np.cumsum([0, *(len(names.split()) for names in seen.groups.values())])
    reasons = [answer.why[:, a:b].sum(axis=1) for a, b in zip(groups, groups[1:], strict=False)]
    odds = _logit(np.clip(answer.chance, 1e-4, 1 - 1e-4))
    return np.column_stack([odds, answer.size, *reasons]).astype(np.float32)
