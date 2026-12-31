"""What the Signals and Paper trading screens show."""

import json
from datetime import UTC, datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Annotated, Any, Literal

import asyncpg
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field, StringConstraints

from . import paper
from .database import Database
from .orb import ORB, STEP, STRATEGIES, WON, Rules, session
from .trading import Trading, looks_at

PAGE = 100
MOST_CANDLES = 1500  # of the chart of one signal. A longer trade gets longer candles
MINUTES = 5, 15, 60, 240, 1440
AFTER = timedelta(hours=1)  # shown after it was closed
MOST_POINTS = 1500  # of the curve of an account

Strategy = Literal["orb", "orb-asia", "orb-london"]
Text = StringConstraints(strip_whitespace=True)
Symbol = Annotated[str, Field(max_length=20)]


class Row(BaseModel):
    id: int
    strategy: str
    symbol: str
    broker_symbol: str
    name: str
    kind: str
    decimals: int
    number: int
    side: int
    at: datetime
    late: bool
    entry: float
    stop: float
    target: float
    box_high: float
    box_low: float
    moved_at: datetime | None
    half: float | None  # what a half was closed at, at 1R
    ran_at: datetime | None  # when 1.5R was reached, and the stop began to follow the price
    trail: float | None  # that stop
    closed_at: datetime | None
    exit: float | None
    result: str | None
    r: float | None


class Count(BaseModel):
    """Buys and sells of one market, or of all. A half reached only 1R, and is one of the won."""

    strategy: str  # empty: all
    symbol: str
    buys: int
    buys_won: int
    buys_lost: int
    buys_half: int
    sells: int
    sells_won: int
    sells_lost: int
    sells_half: int
    r: float  # the sum


class SignalPage(BaseModel):
    count: int
    rows: list[Row]
    markets: list[Count]
    total: Count
    ok: bool
    message: str
    read_until: datetime | None


class SignalOpened(BaseModel):
    row: Row
    candles: list[tuple[float, float, float, float, float]]  # seconds, and the four prices
    opens: datetime
    now: float | None  # what an open trade could be closed at
    taken: list[dict[str, Any]]


class Settings(BaseModel):
    """What cannot be changed after the first trade."""

    currency: Literal[paper.CURRENCIES]
    start_balance: Annotated[float, Field(ge=100, le=1e9, allow_inf_nan=False)]
    strategies: Annotated[list[Strategy], Field(min_length=1, max_length=1)]
    markets: Annotated[list[Symbol], Field(max_length=200)] = []  # empty: all
    risk: Annotated[float, Field(ge=0.0001, le=0.05, allow_inf_nan=False)]
    most_risk: Annotated[float, Field(ge=0.0001, le=1, allow_inf_nan=False)]
    commission: paper.Commission
    commission_buy: Annotated[float, Field(ge=0, le=1000, allow_inf_nan=False)]
    commission_sell: Annotated[float, Field(ge=0, le=1000, allow_inf_nan=False)]
    slippage: Annotated[float, Field(ge=0, le=5, allow_inf_nan=False)]
    nights: bool


class Wanted(Settings):
    name: Annotated[str, Text, Field(min_length=1, max_length=40)]
    notes: Annotated[str, Text, Field(max_length=2000)] = ""


class Account(Wanted):
    id: int
    created_at: datetime
    fixed: bool  # it has traded
    balance: float
    equity: float
    open_trades: int
    open_risk: float
    leverage: float  # the value of all open trades, in balances
    closed_trades: int
    win_rate: float | None


@cache
def backtest() -> dict[str, Any]:
    """How the rules did on older prices, by strategy: research/orb of the project, not live."""
    return json.loads(Path(__file__).with_name("orb_backtest.json").read_text(encoding="utf-8"))


SIGNALS = (
    "SELECT s.id, s.strategy, m.symbol, m.broker_symbol, m.name, m.kind, m.decimals, s.number,"
    " s.side, s.at, s.late, s.entry, s.stop, s.target, s.box_high, s.box_low, s.moved_at,"
    " s.half, s.ran_at, s.trail, s.closed_at, s.exit, s.result, s.r"
    " FROM signals s JOIN trade_markets m ON m.id = s.market_id"
)


async def counts(db: asyncpg.Pool, rules: Rules) -> list[Count]:
    parts = ", ".join(
        f"count(*) FILTER (WHERE s.side = {side}{more}) AS {name}{suffix}"
        for name, side in (("buys", 1), ("sells", -1))
        for suffix, more in (
            ("", ""),
            ("_won", f" AND s.result IN {WON}"),
            ("_lost", " AND s.result = 'loss'"),
            ("_half", " AND s.result = 'half'"),
        )
    )
    rows = await db.fetch(
        f"SELECT m.symbol, {parts}, coalesce(sum(s.r), 0) AS r"  # noqa: S608 (only our own words)
        " FROM trade_markets m LEFT JOIN signals s ON s.market_id = m.id AND s.strategy = $1"
        " WHERE m.kind <> 'rate' GROUP BY m.id ORDER BY m.id",
        rules.key,
    )
    return [Count(strategy=rules.key, **r) for r in rows if looks_at(rules, r["symbol"])]


def total(markets: list[Count]) -> Count:
    fields = [name for name in Count.model_fields if name not in ("strategy", "symbol")]
    return Count(strategy="", symbol="", **{f: sum(getattr(m, f) for m in markets) for f in fields})


async def trades_of(
    db: asyncpg.Pool, account: asyncpg.Record, *states: str
) -> list[dict[str, Any]]:
    """Those in one of the states, the oldest first."""
    rows = await db.fetch(
        "SELECT s.id, s.strategy, m.id AS market_id, m.symbol, m.broker_symbol, m.name, m.kind,"
        " m.decimals, m.night_buy, m.night_sell, s.number, s.side, s.at, s.stop, s.target,"
        " s.moved_at, s.spread, s.entry, t.state, t.reason, t.units, t.price, t.rate, t.risked,"
        " t.commission, t.nights, t.closed_at, t.exit, t.profit, t.balance,"
        " s.ran_at, s.trail, t.half_at, t.half_units, t.half_exit, t.half_profit,"
        " CASE WHEN t.state = 'closed' THEN s.result END AS result"
        " FROM paper_trades t JOIN signals s ON s.id = t.signal_id"
        " JOIN trade_markets m ON m.id = s.market_id WHERE t.account_id = $1"
        " AND t.state = ANY($2) ORDER BY s.at, s.id",
        account["id"],
        list(states),
    )
    costs = costs_of(account)
    found = []
    for r in rows:
        trade = dict(r)
        if r["units"] is not None:
            args = r["side"], r["units"], r["price"], r["rate"]
            trade["opening"] = paper.order_cost(costs, *args)
        found.append(trade)
    return found


def costs_of(account: asyncpg.Record) -> paper.Costs:
    names = "commission", "commission_buy", "commission_sell", "slippage", "nights"
    return paper.Costs(*(account[name] for name in names))


def add_routes(app: FastAPI, database: Database, trading: Trading) -> None:
    async def newest(open_trades: list[dict[str, Any]]) -> None:
        """What the open trades are worth now, with what was paid until now."""
        if not open_trades:
            return
        stored = {
            r["market_id"]: r
            for r in await database.pool.fetch(
                "SELECT m.id AS market_id, c.ts, c.close, c.spread FROM"
                " unnest($1::smallint[]) AS m (id), LATERAL (SELECT ts, close, spread"
                " FROM trade_candles WHERE market_id = m.id ORDER BY ts DESC LIMIT 1) AS c",
                sorted({t["market_id"] for t in open_trades}),
            )
        }
        for t in open_trades:
            last = stored.get(t["market_id"])
            live = trading.prices.get(t["market_id"])
            if live:
                now = live.bid if t["side"] > 0 else live.ask
            elif last:
                spread = last["spread"] if last["spread"] is not None else t["spread"]
                now = last["close"] + (0 if t["side"] > 0 else spread)
            else:
                now = t["price"]
            t["now"] = now

    analyses: dict[int, tuple[Any, dict[str, Any]]] = {}  # by account, and what they are of

    async def look(account: asyncpg.Record) -> tuple[Account, list[dict[str, Any]]]:
        """An account now, and its open trades."""
        costs = costs_of(account)
        open_trades = await trades_of(database.pool, account, "open")
        await newest(open_trades)
        closed = await database.pool.fetchrow(
            "SELECT count(*) AS trades, coalesce(sum(t.profit), 0) AS profit,"  # noqa: S608
            f" count(*) FILTER (WHERE s.result IN {WON}) AS wins,"
            " count(*) FILTER (WHERE s.result = 'loss') AS losses"
            " FROM paper_trades t JOIN signals s ON s.id = t.signal_id"
            " WHERE t.account_id = $1 AND t.state = 'closed'",
            account["id"],
        )
        at = await database.pool.fetchval("SELECT now()")
        for t in open_trades:
            t["nights"] = paper.night_cost(t, at, t["rate"], costs)
            t["left"] = paper.open_worth(t, t["now"], at, t["rate"], costs)
            t["profit"] = t["left"] + (t["half_profit"] or 0)
        banked = sum(t["half_profit"] or 0 for t in open_trades)
        balance = account["start_balance"] + closed["profit"] + banked
        ended = closed["wins"] + closed["losses"]
        worth = sum(paper.units_at(t, at) * t["now"] * t["rate"] for t in open_trades)
        found = Account(
            **account,
            fixed=bool(open_trades or closed["trades"]),
            balance=balance,
            equity=balance + sum(t["left"] for t in open_trades),
            open_trades=len(open_trades),
            open_risk=sum(t["risked"] for t in open_trades if t["moved_at"] is None),
            leverage=worth / balance if balance > 0 else 0,
            closed_trades=closed["trades"],
            win_rate=closed["wins"] / ended if ended else None,
        )
        return found, open_trades

    async def account_of(id: int) -> asyncpg.Record:
        row = await database.pool.fetchrow("SELECT * FROM paper_accounts WHERE id = $1", id)
        if row is None:
            raise HTTPException(404, "This account was deleted.")
        return row

    @app.get("/signals")
    async def list_signals(
        symbol: Annotated[str, Query(max_length=20)] = "",
        side: Literal["", "buy", "sell"] = "",
        result: Literal["", "open", "won", "win", "half", "loss", "late"] = "",
        skip: Annotated[int, Query(ge=0)] = 0,
    ) -> SignalPage:
        where = (
            " WHERE ($1 = '' OR m.symbol = $1) AND ($2 = 0 OR s.side = $2) AND CASE $3"
            " WHEN '' THEN true WHEN 'open' THEN s.closed_at IS NULL WHEN 'late' THEN s.late"
            f" WHEN 'won' THEN s.result IN {WON} ELSE s.result = $3 END"
        )
        asked = symbol, {"": 0, "buy": 1, "sell": -1}[side], result
        db = database.pool
        rows = await db.fetch(
            f"{SIGNALS}{where} ORDER BY s.at DESC, s.id DESC LIMIT {PAGE} OFFSET $4", *asked, skip
        )
        count = await db.fetchval(
            f"SELECT count(*) FROM ({SIGNALS}{where}) AS found",  # noqa: S608
            *asked,
        )
        markets = [c for rules in STRATEGIES.values() for c in await counts(db, rules)]
        return SignalPage(
            count=count,
            rows=[Row(**r) for r in rows],
            markets=markets,
            total=total(markets),
            ok=trading.ok,
            message=trading.message,
            read_until=trading.read_until,
        )

    @app.get("/signals/{id}")
    async def open_signal(id: int) -> SignalOpened:
        db = database.pool
        row = await db.fetchrow(f"{SIGNALS} WHERE s.id = $1", id)
        if row is None:
            raise HTTPException(404, "This signal does not exist.")
        rules = STRATEGIES[row["strategy"]]
        opens = session(row["at"].astimezone(rules.zone).date(), rules)[0]
        now = None
        if row["closed_at"] is None:
            trading.watch()
            market = await db.fetchval("SELECT market_id FROM signals WHERE id = $1", id)
            if live := trading.prices.get(market):
                now = live.bid if row["side"] > 0 else live.ask
        start = opens - AFTER
        until = row["closed_at"] + AFTER if row["closed_at"] else datetime.now(UTC)
        fits = (m for m in MINUTES if (until - start) / timedelta(minutes=m) <= MOST_CANDLES)
        candles = await db.fetch(
            "SELECT extract(epoch FROM time_bucket($4::interval, ts))::float8 AS t,"
            " first(open, ts), max(high), min(low), last(close, ts) FROM trade_candles"
            " WHERE market_id = (SELECT market_id FROM signals WHERE id = $1)"
            " AND ts >= $2 AND ts < $3 GROUP BY t ORDER BY t",
            id,
            start,
            until,
            timedelta(minutes=next(fits, MINUTES[-1])),
        )
        taken = await db.fetch(
            "SELECT a.id, a.name, a.currency, t.state, t.reason, t.units, t.profit"
            " FROM paper_trades t JOIN paper_accounts a ON a.id = t.account_id"
            " WHERE t.signal_id = $1 ORDER BY a.id",
            id,
        )
        return SignalOpened(
            row=Row(**row),
            candles=[tuple(c) for c in candles],
            opens=opens,
            now=now,
            taken=[dict(t) for t in taken],
        )

    @app.get("/strategies/orb")
    async def strategy() -> dict[str, Any]:
        markets = await counts(database.pool, ORB)
        names = await database.pool.fetch(
            "SELECT symbol, broker_symbol, name, kind FROM trade_markets WHERE kind <> 'rate'"
            " ORDER BY id"
        )
        return {
            "markets": [dict(n) for n in names],
            "live": markets,
            "total": total(markets),
            "backtest": backtest()[ORB.key],
            "others": {
                key: {
                    "markets": rules.symbols,
                    "live": total(await counts(database.pool, rules)),
                    "backtest": backtest()[key],
                }
                for key, rules in STRATEGIES.items()
                if rules is not ORB
            },
        }

    @app.get("/paper")
    async def list_accounts() -> list[Account]:
        trading.watch()
        rows = await database.pool.fetch("SELECT * FROM paper_accounts ORDER BY id")
        return [(await look(row))[0] for row in rows]

    async def checked(wanted: Wanted) -> dict[str, Any]:
        """The values for the database, with each instrument once and in one order."""
        known = await database.pool.fetch(
            "SELECT symbol FROM trade_markets WHERE kind <> 'rate' ORDER BY id"
        )
        (rules,) = (STRATEGIES[key] for key in wanted.strategies)
        symbols = [r["symbol"] for r in known if looks_at(rules, r["symbol"])]
        if unknown := set(wanted.markets) - set(symbols):
            raise HTTPException(422, f"{rules.name} does not look at {', '.join(sorted(unknown))}.")
        chosen = wanted.markets or rules.symbols
        return wanted.model_dump() | {"markets": [s for s in symbols if s in chosen]}

    @app.post("/paper")
    async def make_account(wanted: Wanted) -> dict[str, int]:
        values = await checked(wanted)
        try:
            id = await database.pool.fetchval(
                f"INSERT INTO paper_accounts ({', '.join(values)})"  # noqa: S608
                f" VALUES ({', '.join(f'${n + 1}' for n in range(len(values)))}) RETURNING id",
                *values.values(),
            )
        except asyncpg.UniqueViolationError:
            raise HTTPException(409, "There is already an account with this name.") from None
        return {"id": id}

    @app.put("/paper/{id}")
    async def change_account(id: int, wanted: Wanted) -> None:
        values = await checked(wanted)
        try:
            async with database.pool.acquire() as conn, conn.transaction():
                old = await conn.fetchrow(
                    "SELECT * FROM paper_accounts WHERE id = $1 FOR UPDATE", id
                )
                if old is None:
                    raise HTTPException(404, "This account was deleted.")
                fixed = await conn.fetchval(
                    "SELECT EXISTS (SELECT FROM paper_trades WHERE account_id = $1"
                    " AND state IN ('open', 'closed'))",
                    id,
                )
                if fixed and any(old[k] != values[k] for k in Settings.model_fields):
                    raise HTTPException(
                        409,
                        "This account has traded, so only its name and notes can be changed."
                        " Make a copy to try other settings.",
                    )
                await conn.execute(
                    f"UPDATE paper_accounts SET "  # noqa: S608
                    f"{', '.join(f'{k} = ${n + 2}' for n, k in enumerate(values))} WHERE id = $1",
                    id,
                    *values.values(),
                )
                if any(old[k] != values[k] for k in ("strategies", "markets")):
                    # It begins again now: signals that are over already must not be traded.
                    await conn.execute(
                        "UPDATE paper_accounts SET created_at = now() WHERE id = $1", id
                    )
                    await conn.execute("DELETE FROM paper_trades WHERE account_id = $1", id)
        except asyncpg.UniqueViolationError:
            raise HTTPException(409, "There is already an account with this name.") from None

    @app.delete("/paper/{id}")
    async def delete_account(id: int) -> None:
        await account_of(id)
        await database.pool.execute("DELETE FROM paper_accounts WHERE id = $1", id)
        analyses.pop(id, None)

    @app.get("/paper/{id}")
    async def analyse(id: int) -> dict[str, Any]:
        trading.watch()
        row = await account_of(id)
        account, _ = await look(row)
        # The rest reads every candle of every trade, so only again when something is different.
        hour = trading.read_until and trading.read_until.replace(minute=0)
        state = tuple(row.values()), trading.version, hour
        if id not in analyses or analyses[id][0] != state:
            analyses[id] = state, await analysis_of(row)
        return {"account": account, **analyses[id][1]}

    async def analysis_of(row: asyncpg.Record) -> dict[str, Any]:
        real = await trades_of(database.pool, row, "open", "closed")
        left = await database.pool.fetchrow(
            "SELECT count(*) FILTER (WHERE state = 'skipped') AS skipped,"
            " count(*) FILTER (WHERE state = 'missed') AS missed"
            " FROM paper_trades WHERE account_id = $1",
            row["id"],
        )
        closed = sorted(
            (t for t in real if t["state"] == "closed"), key=lambda t: (t["closed_at"], t["id"])
        )
        counted = [t for t in closed if t["result"] != "void"]
        async with database.pool.acquire() as conn:
            points = await paper.curve(conn, row, real, costs_of(row))
        fall, part = paper.drawdown(points)
        profits = [t["profit"] for t in counted]
        won = [t["profit"] for t in counted if t["result"] in WON]
        lost = [t["profit"] for t in counted if t["result"] == "loss"]
        held = [(t["closed_at"] - t["at"]).total_seconds() for t in counted]

        def mean(values: list[float]) -> float | None:
            return sum(values) / len(values) if values else None

        def opened(t: dict[str, Any]) -> datetime:
            return (t["at"] - STEP).astimezone(STRATEGIES[t["strategy"]].zone)

        return {
            "score": paper.score(closed),
            "facts": {
                "best": max(profits, default=None),
                "worst": min(profits, default=None),
                "average_win": mean(won),
                "average_loss": mean(lost),
                "drawdown": fall,
                "drawdown_part": part,
                "wins_in_a_row": paper.longest(counted, WON),
                "losses_in_a_row": paper.longest(counted, ("loss",)),
                "held": mean(held),
                "commission": sum(t["commission"] for t in closed),
                "nights": sum(t["nights"] for t in closed),
                **left,
            },
            "curve": [(at.timestamp(), b, e) for at, b, e in thinned(points)],
            "months": paper.months(counted, row["start_balance"]),
            "sides": paper.groups(counted, lambda t: paper.SIDE[t["side"]], paper.SIDE.values()),
            "entries": paper.groups(
                sorted(counted, key=lambda t: t["number"]), lambda t: f"Entry {t['number']}"
            ),
            "markets": sorted(
                paper.groups(counted, lambda t: t["symbol"]), key=lambda g: -g["profit"]
            ),
            "weekdays": paper.groups(
                counted, lambda t: paper.WEEKDAYS[opened(t).weekday()], paper.WEEKDAYS
            ),
            "hours": sorted(
                paper.groups(counted, lambda t: f"{opened(t):%H}:00"), key=lambda g: g["name"]
            ),
        }

    @app.get("/paper/{id}/trades")
    async def list_trades(
        id: int,
        state: Literal["open", "closed", "left"] = "closed",
        skip: Annotated[int, Query(ge=0)] = 0,
    ) -> dict[str, Any]:
        trading.watch()
        row = await account_of(id)
        if state == "open":
            _, found = await look(row)
        else:
            states = ("skipped", "missed") if state == "left" else (state,)
            found = await trades_of(database.pool, row, *states)
        found.sort(key=lambda t: (t["closed_at"] or t["at"], t["id"]), reverse=True)
        return {"count": len(found), "rows": found[skip : skip + PAGE]}


def thinned(points: list[tuple[datetime, float, float]]) -> list[tuple[datetime, float, float]]:
    """Fewer for a long time, but always the lowest and highest equity of each part."""
    if len(points) <= MOST_POINTS:
        return points
    size = len(points) / (MOST_POINTS / 2)
    kept = {0, len(points) - 1}
    for n in range(MOST_POINTS // 2):
        part = range(int(n * size), min(int((n + 1) * size), len(points)))
        if part:
            kept |= {min(part, key=lambda i: points[i][2]), max(part, key=lambda i: points[i][2])}
    return [points[i] for i in sorted(kept)]
