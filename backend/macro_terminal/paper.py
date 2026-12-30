"""Paper accounts: which signals they take, how large, what it costs, and how they did.

An account risks a part of its balance on each trade. All money is in the currency of the account;
the instruments are priced in dollars.
"""

import math
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from datetime import datetime, timedelta
from typing import Any, Literal, NamedTuple

import asyncpg

from .candles import NEW_YORK

HOUR = timedelta(hours=1)
# How a dollar becomes another currency: the pair, and whether the dollar comes first in it.
RATES = {
    "EUR": ("EURUSD", False),
    "GBP": ("GBPUSD", False),
    "AUD": ("AUDUSD", False),
    "NZD": ("NZDUSD", False),
    "CHF": ("USDCHF", True),
    "CAD": ("USDCAD", True),
    "JPY": ("USDJPY", True),
}
CURRENCIES = ("USD", *RATES)
Commission = Literal["order", "unit", "percent"]
SIDE = {1: "Buy", -1: "Sell"}
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday")


class Costs(NamedTuple):
    commission: Commission
    buy: float  # for an order that buys
    sell: float  # and for one that sells
    slippage: float
    nights: bool


def order_cost(costs: Costs, side: int, units: float, price: float, rate: float) -> float:
    """The commission of one order. A trade has two: a buy, and the sell that closes it."""
    each = costs.buy if side > 0 else costs.sell
    if costs.commission == "order":
        return each
    return each * units if costs.commission == "unit" else each / 100 * units * price * rate


def filled(price: float, side: int, spread: float, costs: Costs) -> float:
    """What an order at the market pays: worse than the price by the slippage."""
    return price + side * costs.slippage * spread


def nights_between(start: datetime, end: datetime) -> int:
    """How often it was 17:00 in New York."""
    days = [(t.astimezone(NEW_YORK) + 7 * HOUR).date() for t in (start, end)]
    return (days[1] - days[0]).days


def size(risked: float, distance: float, step: float) -> float:
    """As many units as the risk allows, rounded down to what the broker trades."""
    return round(math.floor(risked / distance / step + 1e-9) * step, 8)


async def _rate(conn: asyncpg.Connection, currency: str, at: datetime) -> float | None:
    """What a dollar was worth."""
    if currency == "USD":
        return 1.0
    pair, dollar_first = RATES[currency]
    price = await conn.fetchval(
        "SELECT c.close FROM trade_candles c JOIN trade_markets m ON m.id = c.market_id"
        " WHERE m.symbol = $1 AND c.ts < $2 ORDER BY c.ts DESC LIMIT 1",
        pair,
        at,
    )
    return None if price is None else price if dollar_first else 1 / price


async def settle(conn: asyncpg.Connection) -> bool:
    """Every account does what followed from the signals, in the order of time."""
    changed = False
    for account in await conn.fetch("SELECT * FROM paper_accounts ORDER BY id FOR UPDATE"):
        changed |= await _settle(conn, account)
    return changed


async def _settle(conn: asyncpg.Connection, account: asyncpg.Record) -> bool:
    rows = await conn.fetch(
        "SELECT s.*, m.night_buy, m.night_sell, m.unit_step, t.state, t.units, t.price,"
        " t.risked, t.commission FROM signals s JOIN trade_markets m ON m.id = s.market_id"
        " LEFT JOIN paper_trades t ON t.signal_id = s.id AND t.account_id = $1"
        " WHERE s.at >= $2 AND s.strategy = ANY($3) AND ($4::text[] = '{}' OR m.symbol = ANY($4))"
        " AND (t.id IS NULL OR t.state = 'open')",
        account["id"],
        account["created_at"],
        account["strategies"],
        account["markets"],
    )
    costs = Costs(
        *(account[k] for k in ("commission", "commission_buy", "commission_sell")),
        account["slippage"],
        account["nights"],
    )
    balance = account["start_balance"] + await conn.fetchval(
        "SELECT coalesce(sum(profit), 0) FROM paper_trades WHERE account_id = $1", account["id"]
    )
    opened = {r["id"]: dict(r) for r in rows if r["state"] == "open"}
    # What closes comes before what opens at the same time: its risk is free again.
    events = [(r["at"], 1, r["id"], r) for r in rows if r["state"] is None]
    events += [(r["closed_at"], 0, r["id"], r) for r in rows if r["closed_at"]]
    events.sort(key=lambda e: e[:3])
    changed = False
    for at, opens, id, row in events:
        if opens:
            taken = await _open(conn, account, costs, row, balance, opened.values())
            if taken:
                opened[id] = taken
            changed = True
        elif trade := opened.pop(id, None):
            rate = await _rate(conn, account["currency"], at)
            profit = await _close(conn, account, costs, trade, rate or trade["rate"], balance)
            balance += profit
            changed = True
    return changed


async def _open(
    conn: asyncpg.Connection,
    account: asyncpg.Record,
    costs: Costs,
    signal: asyncpg.Record,
    balance: float,
    others: Iterable[dict[str, Any]],
) -> dict[str, Any] | None:
    async def leave(state: str, reason: str) -> None:
        await conn.execute(
            "INSERT INTO paper_trades (account_id, signal_id, state, reason)"
            " VALUES ($1, $2, $3, $4)",
            account["id"],
            signal["id"],
            state,
            reason,
        )

    if signal["late"]:
        return await leave("missed", "The app was not running or had no prices.")
    if (rate := await _rate(conn, account["currency"], signal["at"])) is None:
        return await leave("skipped", f"There was no exchange rate for {account['currency']}.")
    price = filled(signal["entry"], signal["side"], signal["spread"], costs)
    wanted = max(balance, 0) * account["risk"]
    # From the price that was paid, so that slippage does not make the loss larger than planned.
    distance = abs(price - signal["stop"]) * rate
    units = size(wanted, distance, signal["unit_step"])
    if units <= 0:
        return await leave("skipped", "The smallest trade of the broker risks too much.")
    risked = units * distance
    at_risk = sum(
        o["risked"] for o in others if o["moved_at"] is None or o["moved_at"] > signal["at"]
    )
    if at_risk + risked > balance * account["most_risk"] * (1 + 1e-9):
        return await leave(
            "skipped", f"All open trades may risk {account['most_risk'] * 100:g}% together."
        )
    commission = order_cost(costs, signal["side"], units, price, rate)
    await conn.execute(
        "INSERT INTO paper_trades (account_id, signal_id, state, units, price, rate, risked,"
        " commission, nights) VALUES ($1, $2, 'open', $3, $4, $5, $6, $7, 0)",
        account["id"],
        signal["id"],
        units,
        price,
        rate,
        risked,
        commission,
    )
    return dict(signal) | {
        "units": units,
        "price": price,
        "rate": rate,
        "risked": risked,
        "commission": commission,
    }


def night_cost(trade: dict[str, Any], until: datetime, rate: float, costs: Costs) -> float:
    each = trade["night_buy"] if trade["side"] > 0 else trade["night_sell"]
    nights = nights_between(trade["at"], until) if costs.nights else 0
    return nights * each * trade["units"] * trade["price"] * rate


async def _close(
    conn: asyncpg.Connection,
    account: asyncpg.Record,
    costs: Costs,
    trade: dict[str, Any],
    rate: float,
    balance: float,
) -> float:
    side, units = trade["side"], trade["units"]
    if trade["result"] == "void":  # as if it had never been
        price, commission, nights, profit = trade["price"], 0.0, 0.0, 0.0
    else:
        # The target is an order that waits at its price. A stop sells at the market.
        price = trade["exit"]
        if trade["result"] != "win":
            price = filled(price, -side, trade["spread"], costs)
        commission = trade["commission"] + order_cost(costs, -side, units, price, rate)
        nights = night_cost(trade, trade["closed_at"], rate, costs)
        profit = (price - trade["price"]) * side * units * rate - commission - nights
    await conn.execute(
        "UPDATE paper_trades SET state = 'closed', closed_at = $3, exit = $4, commission = $5,"
        " nights = $6, profit = $7, balance = $8 WHERE account_id = $1 AND signal_id = $2",
        account["id"],
        trade["id"],
        trade["closed_at"],
        price,
        commission,
        nights,
        profit,
        balance + profit,
    )
    return profit


# ------------------------------------------------------------------ how an account did
def score(trades: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Of closed trades. Those that ended at their entry are neither won nor lost."""
    counted = [t for t in trades if t["result"] != "void"]
    wins = [t for t in counted if t["result"] == "win"]
    losses = [t for t in counted if t["result"] == "loss"]
    won = sum(max(t["profit"], 0) for t in counted)
    lost = -sum(min(t["profit"], 0) for t in counted)
    return {
        "trades": len(counted),
        "wins": len(wins),
        "losses": len(losses),
        "even": len(counted) - len(wins) - len(losses),
        "win_rate": len(wins) / (len(wins) + len(losses)) if wins or losses else None,
        "profit": sum(t["profit"] for t in counted),
        "r": sum(t["profit"] / t["risked"] for t in counted) / len(counted) if counted else None,
        "profit_factor": won / lost if lost else None,
    }


def groups(
    trades: Sequence[dict[str, Any]],
    key: Callable[[dict[str, Any]], Any],
    names: Iterable[Any] = (),
) -> list[dict[str, Any]]:
    found: dict[Any, list[dict[str, Any]]] = {name: [] for name in names}
    for t in trades:
        found.setdefault(key(t), []).append(t)
    return [{"name": str(k)} | score(v) for k, v in found.items() if v]


def longest(trades: Sequence[dict[str, Any]], result: str) -> int:
    """The longest row of the same result, over trades at the entry."""
    best = run = 0
    for t in trades:
        if t["result"] in ("win", "loss"):
            run = run + 1 if t["result"] == result else 0
            best = max(best, run)
    return best


def drawdown(points: Sequence[tuple[datetime, float, float]]) -> tuple[float, float]:
    """The deepest fall of the equity from its highest point: money, and part of that point."""
    top, money, part = 0.0, 0.0, 0.0
    for _, _, equity in points:
        top = max(top, equity)
        money = max(money, top - equity)
        part = max(part, (top - equity) / top if top > 0 else 0)
    return money, part


def months(trades: Sequence[dict[str, Any]], start: float) -> list[dict[str, Any]]:
    """What each month in New York added, as a part of the balance it began with."""
    sums: dict[str, float] = defaultdict(float)
    for t in trades:
        sums[f"{t['closed_at'].astimezone(NEW_YORK):%Y-%m}"] += t["profit"]
    found = []
    for month, profit in sorted(sums.items()):
        found.append({"month": month, "profit": profit, "growth": profit / start if start else 0})
        start += profit
    return found


async def curve(
    conn: asyncpg.Connection,
    account: asyncpg.Record,
    trades: Sequence[dict[str, Any]],
    costs: Costs,
) -> list[tuple[datetime, float, float]]:
    """Balance and equity at the end of every hour in which an open trade had a price."""
    # Trade by trade (OFFSET 0 keeps it so): joined at once, it reads all candles for every trade.
    prices = await conn.fetch(
        "SELECT t.signal_id AS id, c.h, c.close, coalesce(c.spread, s.spread) AS spread"
        " FROM paper_trades t JOIN signals s ON s.id = t.signal_id"
        " CROSS JOIN LATERAL (SELECT DISTINCT ON (h) date_trunc('hour', ts) AS h, close, spread"
        "  FROM trade_candles WHERE market_id = s.market_id AND ts >= s.at"
        "  AND ts < coalesce(s.closed_at, 'infinity') ORDER BY h, ts DESC OFFSET 0) AS c"
        " WHERE t.account_id = $1 AND t.state IN ('open', 'closed')",
        account["id"],
    )
    by_id = {t["id"]: t for t in trades}
    marks: list[tuple[datetime, int, int, float]] = []  # time, order, trade, what it is worth
    for id, hour, close, spread in prices:
        t = by_id.get(id)
        if t is None:
            continue
        at = hour + HOUR
        if t["closed_at"] and at >= t["closed_at"]:
            continue
        price = close if t["side"] > 0 else close + spread
        worth = (price - t["price"]) * t["side"] * t["units"] * t["rate"] - t["opening"]
        marks.append((at, 1, id, worth - night_cost(t, at, t["rate"], costs)))
    marks += [(t["closed_at"], 0, t["id"], t["profit"]) for t in trades if t["closed_at"]]
    marks.sort()
    balance = account["start_balance"]
    points = [(account["created_at"], balance, balance)]
    worth: dict[int, float] = {}
    for at, open_, id, value in marks:
        if open_:
            worth[id] = value
        else:
            worth.pop(id, None)
            balance += value
        point = (at, balance, balance + sum(worth.values()))
        if points[-1][0] == at:
            points[-1] = point
        else:
            points.append(point)
    return points
