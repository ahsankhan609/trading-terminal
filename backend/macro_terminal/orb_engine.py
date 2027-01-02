"""The ORB-Trading-Engine: the rules of orb.py in Rust (engine/src/lib.rs), for speed.

orb.py stays the text to read, and what the tests compare the engine with. The numbers of the rules
are only there, and are given to the engine with every call. Without the library, which Docker
builds itself, and `cargo build --release` in engine/ on Windows, orb.py does the work.
"""

import ctypes
import logging
import sys
from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, date, datetime
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np

from . import orb

log = logging.getLogger(__name__)

NAME = {"win32": "orb_engine.dll", "darwin": "liborb_engine.dylib"}.get(
    sys.platform, "liborb_engine.so"
)
HERE = Path(__file__).resolve().parent
PLACES = HERE / NAME, HERE.parents[1] / "engine/target/release" / NAME

NEVER = np.iinfo(np.int64).min
RESULTS = None, "win", "half", "loss"
# Why a closed trade deserves a second look, in the order of the engine. lib.rs explains them.
DOUBTS = "hair", "order", "hole", "size", "spread", "entry"
ENDINGS = None, "stop", "emergency", "breakeven", "trail", "session"


def _fields(text: str) -> np.dtype:
    """The names of whole numbers begin with #. All fields have 8 bytes, as in Rust."""
    return np.dtype([(n.lstrip("#"), "i8" if n[0] == "#" else "f8") for n in text.split()])


BAR = _fields("#ts open high low close spread")
SESSION = _fields("#opens #box_ends #last_entry #closes")
NUMBERS = _fields("#step #box_candles #range_candles #most #day_only target emergency trail")
SIGNAL = _fields("#number #side #at entry stop target box_high box_low spread")
STATE = _fields("#moved_at half #closed_at exit #result r #ran_at trail #ended_by")
TRADE = np.dtype([("session", "i8"), ("signal", SIGNAL), ("state", STATE), ("doubts", "i8")])


class EngineFailed(Exception):
    """The engine refused its input. That is a mistake in the program."""


@cache
def library() -> ctypes.CDLL | None:
    path = next((p for p in PLACES if p.exists()), None)
    if path is None:
        log.warning("The ORB engine was not built, so the slower Python rules are used.")
        return None
    found = ctypes.CDLL(str(path))
    p, n = ctypes.c_void_p, ctypes.c_size_t
    found.orb_signals.argtypes = [p, p, p, n, p, p, n]
    found.orb_follow.argtypes = [p, p, p, n, n, p, p, n]
    found.orb_doubts.argtypes = found.orb_follow.argtypes
    found.orb_trades.argtypes = [p, p, n, p, n, p, n, p, n, p, n]
    for call in (found.orb_signals, found.orb_follow, found.orb_doubts, found.orb_trades):
        call.restype = ctypes.c_int64
    return found


def signals_of(
    day: date,
    bars: Sequence[orb.Bar],
    rules: orb.Rules = orb.ORB_NEW_YORK,
    edges: tuple[float, float] | None = None,
) -> list[orb.Signal]:
    """As orb.signals_of."""
    engine = library()
    if engine is None:
        return orb.signals_of(day, bars, rules, edges)
    candles, when = bars_of(bars), sessions_of([day], rules)
    limits = None if edges is None else np.array(edges, "f8")
    out = np.empty(len(bars), SIGNAL)  # a candle is one signal at most
    count = engine.orb_signals(
        _at(_numbers(rules)),
        _at(when),
        *_part(candles),
        None if limits is None else _at(limits),
        *_part(out),
    )
    _check(count)
    return [_signal(row) for row in out[:count].tolist()]


def follow(
    signal: orb.Signal,
    bars: Iterable[orb.Bar],
    state: orb.State,
    ends: Callable[[datetime], datetime],
    before: Sequence[orb.Bar] = (),
    *,
    day_only: bool = False,
) -> orb.State:
    """As orb.follow."""
    engine, bars = library(), list(bars)
    if engine is None:
        return orb.follow(signal, bars, state, ends, before, day_only=day_only)
    if not bars:
        return orb.State(state.moved_at, state.half)
    candles = bars_of([*before, *bars])
    given = _row_of(signal)
    found = np.zeros(1, STATE)
    found["moved_at"] = NEVER if state.moved_at is None else _seconds(state.moved_at)
    found["half"] = np.nan if state.half is None else state.half
    limits = ends_between(signal.at, bars[-1].ts, ends)
    _check(
        engine.orb_follow(
            _at(_numbers(orb.ORB_NEW_YORK, day_only=day_only)),
            _at(given),
            *_part(candles),
            len(before),
            _at(found),
            *_part(limits),
        )
    )
    return state_of(found.tolist()[0])


def doubts(
    signal: orb.Signal,
    state: orb.State,
    bars: Sequence[orb.Bar],
    ends: Callable[[datetime], datetime],
    before: Sequence[orb.Bar] = (),
    *,
    day_only: bool = False,
) -> list[str] | None:
    """Why a trade that ended deserves a second look. `bars` are all since the signal, also some
    after its end, as far as they are known. None: the engine is not there."""
    engine = library()
    if engine is None:
        return None
    candles, given = bars_of([*before, *bars]), _row_of(signal)
    found = np.zeros(1, STATE)
    found["moved_at"] = NEVER if state.moved_at is None else _seconds(state.moved_at)
    found["ran_at"] = NEVER if state.ran_at is None else _seconds(state.ran_at)
    found["closed_at"] = _seconds(state.closed_at)
    found["result"], found["r"] = RESULTS.index(state.result), state.r
    found["ended_by"] = ENDINGS.index(state.ended_by)
    limits = ends_between(signal.at, bars[-1].ts, ends)
    answer = engine.orb_doubts(
        _at(_numbers(orb.ORB_NEW_YORK, day_only=day_only)),
        _at(given),
        *_part(candles),
        len(before),
        _at(found),
        *_part(limits),
    )
    _check(answer)
    return doubts_of(answer)


def doubts_of(added_up: int) -> list[str]:
    return [name for n, name in enumerate(DOUBTS) if added_up >> n & 1]


def trades(
    bars: np.ndarray,
    days: Sequence[date],
    rules: orb.Rules,
    ends: Callable[[datetime], datetime],
    splits: Sequence[int] = (),
    *,
    day_only: bool = False,
) -> np.ndarray:
    """All signals of these days as rows of TRADE, each followed to its end, or to the last candle.

    `bars` are rows of BAR, in order. `splits` are the places of the first candles after a split of
    the share: a trade that is open then stays open. This needs the library.
    """
    engine = library()
    if engine is None:
        raise EngineFailed("Build the engine first: cargo build --release, in engine/.")
    if not len(bars) or not len(days):
        return np.empty(0, TRADE)
    bars = np.ascontiguousarray(bars, BAR)
    if (np.diff(bars["ts"]) <= 0).any():
        raise EngineFailed("The candles are not in order.")
    when = sessions_of(days, rules)
    limits = ends_between(moment(bars["ts"][0]), moment(bars["ts"][-1]), ends)
    cuts = np.array(splits, "i8")
    out = np.empty(len(days) * 8, TRADE)
    while True:
        count = engine.orb_trades(
            _at(_numbers(rules, day_only=day_only)),
            *_part(bars),
            *_part(when),
            *_part(limits),
            *_part(cuts),
            *_part(out),
        )
        _check(count)
        if count <= len(out):
            return out[:count]
        out = np.empty(count, TRADE)


def bars_of(bars: Sequence[orb.Bar]) -> np.ndarray:
    return np.array([(_seconds(b.ts), *b[1:]) for b in bars], BAR)


def sessions_of(days: Sequence[date], rules: orb.Rules) -> np.ndarray:
    clocks = rules.opens, rules.box_ends, rules.last_entry, rules.closes
    return np.array(
        [tuple(_seconds(datetime.combine(d, t, rules.zone)) for t in clocks) for d in days],
        SESSION,
    )


def ends_between(
    first: datetime, last: datetime, ends: Callable[[datetime], datetime]
) -> np.ndarray:
    """Every end of a session after the first candle, and one after the last candle."""
    found = [ends(first)]
    while found[-1] <= last:
        found.append(ends(found[-1]))
    return np.array([_seconds(end) for end in found], "i8")


def state_of(row: tuple[Any, ...]) -> orb.State:
    """From the values of a row of STATE."""
    moved, half, closed, out, result, r, ran, trail, by = row
    over = result != 0
    return orb.State(
        None if moved == NEVER else moment(moved),
        None if moved == NEVER else half,
        moment(closed) if over else None,
        out if over else None,
        RESULTS[result],
        r if over else None,
        None if ran == NEVER else moment(ran),
        None if ran == NEVER else trail,
        ENDINGS[by],
    )


def moment(seconds: int) -> datetime:
    return datetime.fromtimestamp(int(seconds), UTC)


def _row_of(signal: orb.Signal) -> np.ndarray:
    return np.array([(*signal[:2], _seconds(signal.at), *signal[3:])], SIGNAL)


def _signal(row: tuple[Any, ...]) -> orb.Signal:
    return orb.Signal(*row[:2], moment(row[2]), *row[3:])


def _numbers(rules: orb.Rules, *, day_only: bool = False) -> np.ndarray:
    step = int(orb.STEP.total_seconds())
    counts = step, orb.BOX_CANDLES, orb.RANGE_CANDLES, rules.most or 0, int(day_only)
    return np.array([(*counts, orb.TARGET, orb.EMERGENCY, orb.TRAIL)], NUMBERS)


def _seconds(at: datetime) -> int:
    return int(at.timestamp())


def _at(values: np.ndarray) -> int:
    return values.ctypes.data


def _part(values: np.ndarray) -> tuple[int, int]:
    return values.ctypes.data, len(values)


def _check(answer: int) -> None:
    if answer < 0:
        raise EngineFailed("The ORB engine could not use these candles.")
