"""Finds news of several websites about the same story, so that one comment is enough for all.

Careful rather than complete: the titles share most of their words, no number is different, and
both mean the same for the same instruments. So "Brent closes at $90.80" and "at $90.65" stay two.
"""

import re
from collections.abc import Iterable, Mapping
from typing import Any

SAME = 0.6  # of all the words of both titles
FEWEST = 4  # words, or two titles are alike by chance
CLEAR = 0.2  # the smallest rating with an arrow
PUBLISHER = re.compile(r"\s+(?:-+|\||–|—|By)\s+[^-|–—]{2,40}$")
WORD = re.compile(r"[^\W_]+(?:[.,]\d+)*%?")
EMPTY = frozenset(
    "a an the of to in on for and as at by with is are its it from after amid be has have will"
    " this that".split()
)


def words(title: str) -> set[str]:
    return {w.lower() for w in WORD.findall(PUBLISHER.sub("", title))} - EMPTY


def alike(a: str, b: str) -> bool:
    return alike_words(words(a), words(b))


def alike_words(first: set[str], second: set[str]) -> bool:
    if min(len(first), len(second)) < FEWEST:
        return False
    if len(first & second) < SAME * len(first | second):
        return False
    if len(first - second) == len(second - first) == 1:
        return False  # one word is exchanged, often a name: "Tokyo stocks", "European stocks"
    numbers = [{w for w in found if w[0].isdigit()} for found in (first, second)]
    return numbers[0] <= numbers[1] or numbers[1] <= numbers[0]


def meaning(markets: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    """For each instrument whether it is good, bad or neither."""
    return {
        m["symbol"]: 0 if abs(m["rating"]) < CLEAR else 1 if m["rating"] > 0 else -1
        for m in markets
    }
