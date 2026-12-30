"""Child process that talks to MetaTrader 5 for as long as the app is open.

It reads one JSON request per line from stdin and writes one JSON answer per line to stdout.
The parent (mt5.Mt5Link) stops it when MT5 hangs, and it exits when the parent does.

This app never places orders: nothing here may call an mt5.order_* function.
"""

import json
import sys
import time
from pathlib import Path
from typing import Any

import MetaTrader5 as mt5

from .mt5 import CLOSED, Mt5Status, is_running, probe_connection

TIMEFRAMES = {
    "1m": mt5.TIMEFRAME_M1,
    "5m": mt5.TIMEFRAME_M5,
    "15m": mt5.TIMEFRAME_M15,
    "30m": mt5.TIMEFRAME_M30,
    "1h": mt5.TIMEFRAME_H1,
    "4h": mt5.TIMEFRAME_H4,
    "1d": mt5.TIMEFRAME_D1,
    "1w": mt5.TIMEFRAME_W1,
}


# This MT5 was closed. A new one may be open already, but only a new connection reaches it.
LOST = {
    mt5.RES_E_INTERNAL_FAIL_SEND,
    mt5.RES_E_INTERNAL_FAIL_RECEIVE,
    mt5.RES_E_INTERNAL_FAIL_INIT,
    mt5.RES_E_INTERNAL_FAIL_CONNECT,
}
FIRST_PRICE_TRIES = 15  # a tenth of a second each


class RequestFailed(Exception):
    pass


def connect(terminal: str, provider: str) -> dict:
    # mt5.initialize opens MT5 when it is closed. The parent checked this before starting this
    # process, which takes a second or two, so check again at the last moment.
    if not is_running(Path(terminal)):
        return Mt5Status(ok=False, message=CLOSED).model_dump()
    return probe_connection(terminal, provider).model_dump()


def symbols() -> list[list]:
    """Everything the broker offers: name, description, folder and number of decimals."""
    return [[s.name, s.description, s.path, s.digits] for s in mt5.symbols_get() or []]


def select(symbols: list[str]) -> list[str]:
    """Add the symbols to Market Watch, which MT5 needs before it sends their prices."""
    return [s for s in symbols if mt5.symbol_select(s, True)]


def quotes(symbols: list[str]) -> list[list]:
    if (info := mt5.terminal_info()) is None or not info.connected:
        raise RequestFailed("disconnected")
    found = [mt5.symbol_info(s) for s in symbols]
    return [[i.name, i.time, i.bid, i.ask, i.price_change] for i in found if i and i.time]


def smallest_trades(symbols: list[str]) -> list[list]:
    """How many units, such as shares or ounces, the smallest step of a trade has."""
    found = [mt5.symbol_info(s) for s in symbols]
    return [[i.name, i.trade_contract_size * i.volume_step] for i in found if i]


def look(symbol: str) -> list:
    """The price of any symbol, and whether this put it in Market Watch, without which MT5 has none.

    `forget` takes it out again.
    """
    info = mt5.symbol_info(symbol)
    if info is None:
        raise RequestFailed("disconnected" if mt5.terminal_info() is None else "unknown")
    added = not info.visible and mt5.symbol_select(symbol, True)
    for _ in range(FIRST_PRICE_TRIES):
        if (info := mt5.symbol_info(symbol)) is None or info.time:
            break
        time.sleep(0.1)
    if info is None:
        raise RequestFailed("unknown")
    return [info.time, info.bid, info.ask, info.price_change, added]


def forget(symbols: list[str]) -> list[str]:
    return [s for s in symbols if mt5.symbol_select(s, False)]


def _rows(symbol: str, rates: Any) -> list[list]:
    info = mt5.symbol_info(symbol)
    if info is None or (rates is None and mt5.last_error()[0] != mt5.RES_S_OK):
        error = mt5.last_error()[0]
        raise RequestFailed("disconnected" if error in LOST else f"error {error}")
    if rates is None:  # "success" without an answer means there is nothing
        return []
    return [
        [
            int(r["time"]),
            float(r["open"]),
            float(r["high"]),
            float(r["low"]),
            float(r["close"]),
            int(r["tick_volume"]),
            # 0 means "not recorded": most currency candles before November 2026 have it.
            round(int(r["spread"]) * info.point, info.digits) or None,
        ]
        for r in rates
    ]


def candles_before(symbol: str, timeframe: str, end: int, count: int) -> list[list]:
    """The newest `count` candles that opened before `end` (server time)."""
    rates = mt5.copy_rates_from(symbol, TIMEFRAMES[timeframe], end - 1, count)
    return [r for r in _rows(symbol, rates) if r[0] < end]


def candles_between(symbol: str, timeframe: str, start: int, end: int) -> list[list]:
    rates = mt5.copy_rates_range(symbol, TIMEFRAMES[timeframe], start, end - 1)
    # When the range is empty MT5 answers with the nearest older candle instead.
    return [r for r in _rows(symbol, rates) if start <= r[0] < end]


ACTIONS = {
    f.__name__: f
    for f in (
        connect,
        symbols,
        select,
        quotes,
        smallest_trades,
        look,
        forget,
        candles_before,
        candles_between,
    )
}


def main() -> None:
    try:
        for line in sys.stdin:
            name, *arguments = json.loads(line)
            try:
                answer = {"result": ACTIONS[name](*arguments)}
            except RequestFailed as exc:
                answer = {"error": str(exc)}
            sys.stdout.write(json.dumps(answer) + "\n")
            sys.stdout.flush()
    finally:
        mt5.shutdown()  # only disconnects; MT5 itself stays open


if __name__ == "__main__":
    main()
