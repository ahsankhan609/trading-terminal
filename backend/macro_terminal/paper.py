"""Paper accounts: which signals they take, how large, what it costs, and how they did.

An account risks a part of its balance on each trade. All money is in the currency of the account.
The instruments are priced in dollars, or in the second currency of a pair such as USDJPY.
"""

import math
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from datetime import datetime, timedelta
from typing import Any, Literal, NamedTuple

import asyncpg

from .candles import NEW_YORK
from .orb import WON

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


async def _rate(conn: asyncpg.Connection, quote: str, currency: str, at: datetime) -> float | None:
    """What one unit of the instrument's currency was worth in that of the account."""
    if quote == currency:
        return 1.0
    quotes, units = await _dollar(conn, quote, at), await _dollar(conn, currency, at)
    return units / quotes if quotes and units else None


async def _dollar(conn: asyncpg.Connection, currency: str, at: datetime) -> float | None:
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
    # A candle that was corrected can take back that a trade reached 1R, or change when.
    changed = bool(
        await conn.fetch(
            "UPDATE paper_trades t SET half_at = NULL, half_units = NULL, half_exit = NULL,"
            " half_paid = NULL, half_profit = NULL FROM signals s"
            " WHERE s.id = t.signal_id AND t.account_id = $1"
            " AND t.state = 'open' AND t.half_at IS NOT NULL"
            " AND (t.half_at, t.half_exit) IS DISTINCT FROM (s.moved_at, s.half) RETURNING t.id",
            account["id"],
        )
    )
    rows = await conn.fetch(
        "SELECT s.*, m.night_buy, m.night_sell, m.unit_step, m.quote, t.state, t.units, t.price,"
        " t.rate, t.risked, t.half_at, t.half_units, t.half_paid, t.half_profit"
        " FROM signals s JOIN trade_markets m ON m.id = s.market_id"
        " LEFT JOIN paper_trades t ON t.signal_id = s.id AND t.account_id = $1"
        " WHERE s.at >= $2 AND s.session = ANY($3) AND ($4::text[] = '{}' OR m.symbol = ANY($4))"
        " AND (t.id IS NULL OR t.state = 'open')",
        account["id"],
        account["created_at"],
        account["sessions"],
        account["markets"],
    )
    costs = Costs(
        *(account[k] for k in ("commission", "commission_buy", "commission_sell")),
        account["slippage"],
        account["nights"],
    )
    balance = account["start_balance"] + await conn.fetchval(
        "SELECT coalesce(sum(coalesce(profit, half_profit)), 0) FROM paper_trades"
        " WHERE account_id = $1",
        account["id"],
    )
    opened = {r["id"]: dict(r) for r in rows if r["state"] == "open"}
    # What closes comes before what opens at the same time: its risk is free again.
    events = [(r["at"], 2, r["id"], r) for r in rows if r["state"] is None]
    events += [(r["closed_at"], 1, r["id"], r) for r in rows if r["closed_at"]]
    events += [(r["moved_at"], 0, r["id"], r) for r in rows if r["moved_at"] and not r["half_at"]]
    events.sort(key=lambda e: e[:3])
    for at, kind, id, row in events:
        if kind == 2:
            taken = await _open(conn, account, costs, row, balance, opened.values())
            if taken:
                opened[id] = taken
            changed = True
        elif trade := opened.get(id):
            rate = await _rate(conn, row["quote"], account["currency"], at) or trade["rate"]
            if kind == 0:
                balance += await _close_half(conn, account, costs, trade, rate)
            else:
                balance = await _close(conn, account, costs, trade, rate, balance)
                del opened[id]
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
    rate = await _rate(conn, signal["quote"], account["currency"], signal["at"])
    if rate is None:
        pair = f"{signal['quote']} to {account['currency']}"
        return await leave("skipped", f"There was no exchange rate from {pair}.")
    price = filled(signal["entry"], signal["side"], signal["spread"], costs)
    wanted = max(balance, 0) * account["risk"]
    # From the price that was paid, so that slippage does not make the loss larger than planned.
    distance = abs(price - signal["stop"]) * rate
    units = size(wanted, distance, signal["unit_step"])
    if units <= 0:
        return await leave("skipped", "The smallest trade of the broker risks too much.")
    if half_of(units, signal["unit_step"]) <= 0:
        return await leave("skipped", "The trade is too small to close a half of it at 1R.")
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
    }


def half_of(units: float, step: float) -> float:
    """What is closed at 1R, rounded down to what the broker trades."""
    return size(units, 2, step)


def units_at(trade: dict[str, Any], at: datetime) -> float:
    """What is still open of a trade: after 1R only the rest."""
    halved = trade["half_at"] and at >= trade["half_at"]
    return round(trade["units"] - trade["half_units"], 8) if halved else trade["units"]


def night_cost(trade: dict[str, Any], until: datetime, rate: float, costs: Costs) -> float:
    if not costs.nights:
        return 0.0
    each = trade["night_buy"] if trade["side"] > 0 else trade["night_sell"]
    start, nights = trade["at"], 0.0  # nights times units
    if trade["half_at"] and trade["half_at"] < until:
        nights = nights_between(start, trade["half_at"]) * trade["units"]
        start = trade["half_at"]
    nights += nights_between(start, until) * units_at(trade, start)
    return nights * each * trade["price"] * rate


def open_worth(
    trade: dict[str, Any], price: float, at: datetime, rate: float, costs: Costs
) -> float:
    """What closing the open part at this price would add to the balance, with all that was paid."""
    gross = (price - trade["price"]) * trade["side"] * units_at(trade, at) * rate
    return gross - trade["opening"] - night_cost(trade, at, rate, costs)


async def _close_half(
    conn: asyncpg.Connection,
    account: asyncpg.Record,
    costs: Costs,
    trade: dict[str, Any],
    rate: float,
) -> float:
    """At 1R waits an order at its price, as at the target. Returns what it added."""
    side, price = trade["side"], trade["half"]
    units = half_of(trade["units"], trade["unit_step"])
    paid = order_cost(costs, -side, units, price, rate)
    profit = (price - trade["price"]) * side * units * rate - paid
    trade |= {
        "half_at": trade["moved_at"],
        "half_units": units,
        "half_paid": paid,
        "half_profit": profit,
    }
    await conn.execute(
        "UPDATE paper_trades SET half_at = $3, half_units = $4, half_exit = $5, half_paid = $6,"
        " half_profit = $7 WHERE account_id = $1 AND signal_id = $2",
        account["id"],
        trade["id"],
        trade["moved_at"],
        units,
        price,
        paid,
        profit,
    )
    return profit


async def _close(
    conn: asyncpg.Connection,
    account: asyncpg.Record,
    costs: Costs,
    trade: dict[str, Any],
    rate: float,
    balance: float,
) -> float:
    """Closes what is still open. Returns the balance after it."""
    side, units = trade["side"], units_at(trade, trade["closed_at"])
    banked = trade["half_profit"] or 0.0  # is in the balance already
    if trade["result"] == "void":  # as if it had never been
        price, commission, nights, profit = trade["price"], 0.0, 0.0, 0.0
    else:
        # 1.5R after the session is an order that waits at its price. The rest is at the market.
        price = trade["exit"]
        if trade["result"] != "win" or trade["ran_at"]:
            price = filled(price, -side, trade["spread"], costs)
        paid = order_cost(costs, side, trade["units"], trade["price"], trade["rate"])
        paid += order_cost(costs, -side, units, price, rate)
        nights = night_cost(trade, trade["closed_at"], rate, costs)
        profit = banked + (price - trade["price"]) * side * units * rate - paid - nights
        commission = paid + (trade["half_paid"] or 0.0)
    balance += profit - banked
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
        balance,
    )
    return balance


# ------------------------------------------------------------------ how an account did
def score(trades: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Of closed trades. One that reached 1R is won, also when the rest ended at its entry."""
    counted = [t for t in trades if t["result"] != "void"]
    wins = [t for t in counted if t["result"] in WON]
    losses = [t for t in counted if t["result"] == "loss"]
    won = sum(max(t["profit"], 0) for t in counted)
    lost = -sum(min(t["profit"], 0) for t in counted)
    return {
        "trades": len(counted),
        "wins": len(wins),
        "losses": len(losses),
        "halves": sum(t["result"] == "half" for t in wins),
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


def longest(trades: Sequence[dict[str, Any]], results: Sequence[str]) -> int:
    """The longest row of trades that ended in one of these ways."""
    best = run = 0
    for t in trades:
        run = run + 1 if t["result"] in results else 0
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
    # Time, order, trade, what the balance gets, and what the open part is worth then.
    marks: list[tuple[datetime, int, int, float, float]] = []
    for id, hour, close, spread in prices:
        t = by_id.get(id)
        if t is None:
            continue
        at = hour + HOUR
        if t["closed_at"] and at >= t["closed_at"]:
            continue
        price = close if t["side"] > 0 else close + spread
        marks.append((at, 2, id, 0.0, open_worth(t, price, at, t["rate"], costs)))
    for t in trades:
        banked = t["half_profit"] or 0.0
        if t["half_at"]:
            left = open_worth(t, t["half_exit"], t["half_at"], t["rate"], costs)
            marks.append((t["half_at"], 0, t["id"], banked, left))
        if t["closed_at"]:
            marks.append((t["closed_at"], 1, t["id"], t["profit"] - banked, 0.0))
    marks.sort()
    balance = account["start_balance"]
    points = [(account["created_at"], balance, balance)]
    worth: dict[int, float] = {}
    for at, _, id, added, left in marks:
        balance += added
        worth[id] = left
        point = (at, balance, balance + sum(worth.values()))
        if points[-1][0] == at:
            points[-1] = point
        else:
            points.append(point)
    return points
