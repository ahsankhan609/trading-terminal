"""New models every month, and whether they may follow those in use.

New models learn from all days until now. From then on both are asked about the same days, which
neither has seen. Only when the new ones did at least as well on enough of them, the user is asked.
Nothing is saved for this but the comparison: models that do not change say the same at any time.
"""

from datetime import UTC, date, datetime
from typing import Any

import numpy as np
from pydantic import BaseModel

from . import study_learn as models
from .study_backtest import lead, targets
from .study_facts import HORIZONS, Table
from .study_learn import Learned
from .study_models import Trees

ENOUGH_DAYS = 20  # with results, before anybody decides
OUTSIDE = 10  # what a result outside a range of 8 in 10 costs, for each unit of its distance


class Pair(BaseModel):
    """The same number of the models in use, and of the new ones."""

    old: float
    new: float


class Proof(BaseModel):
    days: int
    since: date | None = None
    until: date | None = None
    error: Pair | None = None  # the mean squared error of the chances
    width: Pair | None = None  # of the ranges, with a fine for each result outside of them
    inside: Pair | None = None
    lead: float = 0.0  # of the new ones, a mean of the days. Both numbers above weigh the same
    luck: float = 1.0  # how likely chance alone gives such a difference

    @property
    def enough(self) -> bool:
        return self.days >= ENOUGH_DAYS

    @property
    def passed(self) -> bool:
        return self.enough and self.lead >= 0


def due(learned_at: datetime, now: datetime) -> bool:
    """Once in each calendar month."""
    return (learned_at.astimezone(UTC).year, learned_at.astimezone(UTC).month) < (
        now.year,
        now.month,
    )


def compare(
    table: Table, kind: str, old: list[Learned], new: list[Learned], since: date, trees: Trees
) -> Proof:
    """On all days after `since`, the last one that any of them learned from."""
    rows = np.flatnonzero((table.day > np.datetime64(since)) & ~np.isnan(table.moves[:, 0]))
    if not len(rows):
        return Proof(days=0)
    parts: list[dict[str, Any]] = []
    for target, *both in zip(targets(kind), old, new, strict=True):
        move = target.of(table)[rows]
        known = ~np.isnan(move)
        if not known.any():
            continue
        move, asked = move[known], rows[known]
        said = [models.answers(m, table.facts[asked], trees) for m in both]
        for name in models.METHODS.values():
            a, b = (_judged(move, s[name]) for s in said)
            # Ranges of 3 days are wider than those of one, so each goal is its own measure.
            gain = (a["error"] - b["error"]) / a["error"].mean()
            gain = gain + (a["width"] - b["width"]) / a["width"].mean()
            parts.append({"day": table.day[asked], "gain": gain / 2, "both": (a, b)})
    day = np.concatenate([p["day"] for p in parts])
    ahead, luck = lead(day, np.concatenate([p["gain"] for p in parts]), lag=max(HORIZONS) + 2)

    def pair(what: str) -> Pair:
        found = [np.concatenate([p["both"][i][what] for p in parts]).mean() for i in (0, 1)]
        return Pair(old=float(found[0]), new=float(found[1]))

    return Proof(
        days=len(np.unique(day)),
        since=day.min().item(),
        until=day.max().item(),
        error=pair("error"),
        width=pair("width"),
        inside=pair("inside"),
        lead=ahead,
        luck=luck,
    )


def _judged(move: np.ndarray, answer) -> dict[str, np.ndarray]:
    low, high = answer.low, answer.high
    outside = np.maximum(low - move, 0) + np.maximum(move - high, 0)
    return {
        "error": (answer.chance - (move > 0)) ** 2,
        "width": high - low + OUTSIDE * outside,
        "inside": ((move > low) & (move < high)).astype(float),
    }
