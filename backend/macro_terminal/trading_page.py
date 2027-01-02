"""What the Signals and Paper trading screens show."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

import asyncpg
from fastapi import FastAPI, HTTPException, Query, Response
from pydantic import BaseModel, Field, StringConstraints

from . import backtests, orb_results, paper
from .database import Database
from .orb import SESSIONS, STEP, WON, Rules, session
from .review_page import SAME
from .trading import Trading, looks_at

PAGE = 100
MOST_CANDLES = 1500  # of the chart of one signal. A longer trade gets longer candles
MINUTES = 5, 15, 60, 240, 1440
AFTER = timedelta(hours=1)  # shown after it was closed
MOST_POINTS = 1500  # of the curve of an account

# Which instruments the Dashboard shows, and from when its older prices are.
Group = Literal["", "share", "fx", "other"]
Period = Literal["", "old", "new"]  # all, and those before and since September 2025
GROUP = "CASE WHEN m.kind IN ('share', 'fx') THEN m.kind ELSE 'other' END"

Session = Literal["asia", "london", "new-york"]
Text = StringConstraints(strip_whitespace=True)
Symbol = Annotated[str, Field(max_length=20)]


class Row(BaseModel):
    id: int
    session: str
    symbol: str
    broker_symbol: str
    name: str
    kind: str
    decimals: int
    number: int
    side: int
    at: datetime
    late: bool
    skipped: str | None  # the accounts that did not trade it, each with its reason
    entry: float
    stop: float
    emergency: float  # where a touch ends it at once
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
    ended_by: str | None
    r: float | None
    doubts: list[str]  # why a trade that ended deserves a second look


class Count(BaseModel):
    """Buys and sells of one market, or of all. A half reached only 1R, and is one of the won."""

    session: str  # empty: all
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


class Skipped(BaseModel):
    """How the signals did that at least one account skipped."""

    signals: int
    won: int
    lost: int
    r: float  # the sum


class SignalPage(BaseModel):
    count: int
    rows: list[Row]
    markets: list[Count]
    total: Count
    skipped: Skipped
    ok: bool
    message: str
    read_until: datetime | None


class SignalOpened(BaseModel):
    row: Row
    candles: list[tuple[float, float, float, float, float]]  # seconds, and the four prices
    day: list[Row]  # all signals of this market on that day, in all sessions, the oldest first
    opens: dict[str, datetime]  # when the sessions of these signals opened
    now: float | None  # what an open trade could be closed at
    taken: list[dict[str, Any]]
    review: dict[str, Any] | None  # what the user decided about it, and if that was of this result


class Settings(BaseModel):
    """What cannot be changed after the first trade."""

    currency: Literal[paper.CURRENCIES]
    start_balance: Annotated[float, Field(ge=100, le=1e9, allow_inf_nan=False)]
    sessions: Annotated[list[Session], Field(min_length=1, max_length=3)]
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


SIGNALS = (
    "SELECT s.id, s.session, m.symbol, m.broker_symbol, m.name, m.kind, m.decimals, s.number,"
    " s.side, s.at, s.late, s.entry, s.stop, s.emergency, s.target, s.box_high, s.box_low,"
    " s.moved_at, s.half, s.ran_at, s.trail, s.closed_at, s.exit, s.result, s.ended_by, s.r,"
    " coalesce(s.doubts, '{}') AS doubts,"
    " (SELECT string_agg(a.name || ': ' || t.reason, E'\\n' ORDER BY a.id) FROM paper_trades t"
    " JOIN paper_accounts a ON a.id = t.account_id"
    " WHERE t.signal_id = s.id AND t.state = 'skipped') AS skipped"
    " FROM signals s JOIN trade_markets m ON m.id = s.market_id"
)
WAS_SKIPPED = "EXISTS (SELECT FROM paper_trades WHERE signal_id = s.id AND state = 'skipped')"
# The shares by their ticker: some were added later than others.
MARKET_ORDER = "m.kind = 'share', CASE WHEN m.kind = 'share' THEN m.symbol END, m.id"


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
        " FROM trade_markets m LEFT JOIN signals s ON s.market_id = m.id AND s.session = $1"
        f" WHERE m.kind <> 'rate' GROUP BY m.id ORDER BY {MARKET_ORDER}",
        rules.key,
    )
    return [Count(session=rules.key, **r) for r in rows if looks_at(rules, r["symbol"])]


def total(markets: list[Count]) -> Count:
    fields = [name for name in Count.model_fields if name not in ("session", "symbol")]
    return Count(session="", symbol="", **{f: sum(getattr(m, f) for m in markets) for f in fields})


async def trades_of(
    db: asyncpg.Pool, account: asyncpg.Record, *states: str
) -> list[dict[str, Any]]:
    """Those in one of the states, the oldest first."""
    rows = await db.fetch(
        "SELECT s.id, s.session, m.id AS market_id, m.symbol, m.broker_symbol, m.name, m.kind,"
        " m.decimals, m.night_buy, m.night_sell, s.number, s.side, s.at, s.stop, s.target,"
        " s.moved_at, s.spread, s.entry, t.state, t.reason, t.units, t.price, t.rate, t.risked,"
        " t.commission, t.nights, t.closed_at, t.exit, t.profit, t.balance,"
        " s.ran_at, s.trail, t.half_at, t.half_units, t.half_exit, t.half_profit,"
        " CASE WHEN t.state = 'closed' THEN s.result END AS result,"
        " CASE WHEN t.state = 'closed' THEN s.ended_by END AS ended_by"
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
        session: Literal["", "asia", "london", "new-york"] = "",
        side: Literal["", "buy", "sell"] = "",
        result: Literal["", "open", "won", "win", "half", "loss", "late", "skipped"] = "",
        skip: Annotated[int, Query(ge=0)] = 0,
    ) -> SignalPage:
        where = (
            " WHERE ($1 = '' OR m.symbol = $1) AND ($2 = 0 OR s.side = $2) AND CASE $3"
            " WHEN '' THEN true WHEN 'open' THEN s.closed_at IS NULL WHEN 'late' THEN s.late"
            f" WHEN 'skipped' THEN {WAS_SKIPPED}"
            f" WHEN 'won' THEN s.result IN {WON} ELSE s.result = $3 END"
            " AND ($4 = '' OR s.session = $4)"
        )
        asked = symbol, {"": 0, "buy": 1, "sell": -1}[side], result, session
        db = database.pool
        rows = await db.fetch(
            f"{SIGNALS}{where} ORDER BY s.at DESC, s.id DESC LIMIT {PAGE} OFFSET $5", *asked, skip
        )
        count = await db.fetchval(
            f"SELECT count(*) FROM ({SIGNALS}{where}) AS found",  # noqa: S608
            *asked,
        )
        skipped = await db.fetchrow(
            f"SELECT count(*) AS signals, count(*) FILTER (WHERE s.result IN {WON}) AS won,"  # noqa: S608
            " count(*) FILTER (WHERE s.result = 'loss') AS lost, coalesce(sum(s.r), 0) AS r"
            f" FROM signals s WHERE {WAS_SKIPPED}"
        )
        markets = [c for rules in SESSIONS.values() for c in await counts(db, rules)]
        return SignalPage(
            count=count,
            rows=[Row(**r) for r in rows],
            markets=markets,
            total=total(markets),
            skipped=Skipped(**skipped),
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
        # A day has the same date in all sessions: they open between 00:00 and 15:00 UTC.
        day = await db.fetch(
            f"{SIGNALS} WHERE (s.market_id, s.day) ="  # noqa: S608
            " (SELECT market_id, day FROM signals WHERE id = $1) ORDER BY s.at, s.id",
            id,
        )
        date = row["at"].astimezone(SESSIONS[row["session"]].zone).date()
        hours = {key: session(date, SESSIONS[key]) for key in {r["session"] for r in day}}
        now = None
        if row["closed_at"] is None:
            trading.watch()
            market = await db.fetchval("SELECT market_id FROM signals WHERE id = $1", id)
            if live := trading.prices.get(market):
                now = live.bid if row["side"] > 0 else live.ask
        start = min(opens for opens, _ in hours.values()) - AFTER
        # The other trades are shown until their session ends. Some go on for days.
        ends = [
            min(r["closed_at"] or hours[r["session"]][1], hours[r["session"]][1]) + AFTER
            for r in day
        ]
        until = max(row["closed_at"] + AFTER if row["closed_at"] else datetime.now(UTC), *ends)
        fits = (m for m in MINUTES if (until - start) / timedelta(minutes=m) <= MOST_CANDLES)
        candles = await db.fetch(
            "SELECT extract(epoch FROM time_bucket($4::interval, ts))::float8 AS t,"
            " first(open, ts), max(high), min(low), last(close, ts) FROM trade_bars"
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
        review = await db.fetchrow(
            "SELECT v.verdict, v.note, abs(v.r - s.r) > $2 OR v.ended_by <> s.ended_by AS changed"
            " FROM trade_reviews v JOIN signals s USING (market_id, session, at)"
            " WHERE v.strategy = 'orb' AND s.id = $1 AND s.closed_at IS NOT NULL",
            id,
            SAME,
        )
        return SignalOpened(
            row=Row(**row),
            candles=[tuple(c) for c in candles],
            day=[Row(**r) for r in day],
            opens={key: opens for key, (opens, _) in hours.items()},
            now=now,
            taken=[dict(t) for t in taken],
            review=dict(review) if review else None,
        )

    @app.get("/strategies/orb")
    async def strategy() -> dict[str, Any]:
        names = await database.pool.fetch(
            "SELECT symbol, broker_symbol, name, kind FROM trade_markets m"  # noqa: S608
            f" WHERE kind <> 'rate' ORDER BY {MARKET_ORDER}"
        )
        live = {key: await counts(database.pool, rules) for key, rules in SESSIONS.items()}
        changed_at = await database.pool.fetchval(
            "SELECT changed_at FROM strategies WHERE key = 'orb'"
        )
        # What the last change replaced is shown too, above what came in its place.
        lines = await database.pool.fetch(
            "SELECT section, text, added_at IS NOT DISTINCT FROM $1 AS fresh,"
            " removed_at IS NOT NULL AS removed FROM strategy_lines WHERE strategy = 'orb'"
            " AND (removed_at IS NULL OR removed_at = $1) ORDER BY position, removed DESC, id",
            changed_at,
        )
        tested = json.loads(await backtests.results(database.pool, backtests.BY_MARKET))
        return {
            "changed_at": changed_at,
            "tested_at": await backtests.refresh(database.pool),
            "lines": [dict(line) for line in lines],
            "versions": await backtests.versions(database.pool),
            "markets": [dict(n) for n in names],
            "sessions": {
                key: {
                    "live": found,
                    "total": total(found),
                    "backtest": tested[key],
                }
                for key, found in live.items()
            },
        }

    @app.get("/strategies/orb/results")
    async def strategy_results(
        days: Annotated[int, Query(ge=0, le=3650)] = 0,  # 0: all
        session: Literal["", "asia", "london", "new-york"] = "",
        side: Literal["", "buy", "sell"] = "",
        kind: Group = "",
    ) -> orb_results.Results:
        """Everything that the Dashboard draws of the live signals."""
        rows = await database.pool.fetch(
            "SELECT m.symbol, m.name, s.session, s.day, s.number, s.side, s.at, s.closed_at,"  # noqa: S608
            f" s.result, s.r, s.late, {WAS_SKIPPED} AS skipped,"
            " (s.box_high - s.box_low) / s.entry AS box"
            " FROM signals s JOIN trade_markets m ON m.id = s.market_id"
            " WHERE ($1 = 0 OR s.at >= now() - make_interval(days => $1))"
            " AND ($2 = '' OR s.session = $2) AND ($3 = 0 OR s.side = $3)"
            f" AND ($4 = '' OR {GROUP} = $4) ORDER BY s.at, s.id",
            days,
            session,
            {"": 0, "buy": 1, "sell": -1}[side],
            kind,
        )
        known = await database.pool.fetch(
            "SELECT symbol FROM trade_markets m WHERE kind <> 'rate'"  # noqa: S608
            f" AND ($1 = '' OR {GROUP} = $1)",
            kind,
        )
        markets = {
            key: sum(looks_at(rules, m["symbol"]) for m in known) for key, rules in SESSIONS.items()
        }
        signals = [orb_results.Signal(**r) for r in rows]
        return await asyncio.to_thread(orb_results.results, signals, markets)

    @app.get("/strategies/orb/backtest", response_model=orb_results.Results)
    async def strategy_backtest(
        period: Period = "",
        session: Literal["", "asia", "london", "new-york"] = "",
        side: Literal["", "buy", "sell"] = "",
        kind: Group = "",
    ) -> Response:
        """The same of the trades on older prices."""
        text = await backtests.results(database.pool, "|".join((period, session, side, kind)))
        return Response(text, media_type="application/json")

    @app.get("/paper")
    async def list_accounts() -> list[Account]:
        trading.watch()
        rows = await database.pool.fetch("SELECT * FROM paper_accounts ORDER BY id")
        return [(await look(row))[0] for row in rows]

    async def checked(wanted: Wanted) -> dict[str, Any]:
        """The values for the database, with each instrument once and in one order."""
        known = await database.pool.fetch(
            f"SELECT symbol FROM trade_markets m WHERE kind <> 'rate' ORDER BY {MARKET_ORDER}"  # noqa: S608
        )
        chosen = {key: rules for key, rules in SESSIONS.items() if key in wanted.sessions}
        symbols = [
            r["symbol"]
            for r in known
            if any(looks_at(rules, r["symbol"]) for rules in chosen.values())
        ]
        if unknown := set(wanted.markets) - set(symbols):
            names = ", ".join(sorted(unknown))
            raise HTTPException(422, f"{names} cannot be traded in the chosen sessions.")
        some = wanted.markets or (symbols if len(symbols) < len(known) else [])
        markets = [s for s in symbols if s in some]
        return wanted.model_dump() | {"sessions": list(chosen), "markets": markets}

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
                if any(old[k] != values[k] for k in ("sessions", "markets")):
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
            return (t["at"] - STEP).astimezone(SESSIONS[t["session"]].zone)

        # Hours of different places cannot be compared, so an account with several sessions has UTC.
        one = len(row["sessions"]) == 1

        def hour(t: dict[str, Any]) -> datetime:
            return opened(t) if one else opened(t).astimezone(UTC)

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
            "sessions": paper.groups(
                counted,
                lambda t: SESSIONS[t["session"]].name,
                [rules.name for rules in SESSIONS.values()],
            ),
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
                paper.groups(counted, lambda t: f"{hour(t):%H}:00"), key=lambda g: g["name"]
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
