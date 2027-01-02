"""The trades that the engine doubts, and what the user decided about each."""

from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import FastAPI, HTTPException, Query
from pydantic import AwareDatetime, BaseModel, Field, StringConstraints

from .database import Database

PAGE = 50
SAME = 0.005  # a result that moved less than this, in risks, is still the one that was judged

Source = Literal["live", "backtest"]
Doubt = Literal["", "hair", "order", "hole", "size", "spread", "entry"]
SessionKey = Literal["asia", "london", "new-york"]
Verdict = Literal["right", "wrong"]

TABLES = {"live": "signals", "backtest": "backtest_trades"}


class Doubted(BaseModel):
    id: int | None  # of the signal. A trade on older prices has none
    symbol: str
    broker_symbol: str
    name: str
    kind: str
    decimals: int
    session: str
    number: int
    side: int
    at: datetime
    entry: float
    stop: float
    emergency: float
    closed_at: datetime
    exit: float
    result: str
    ended_by: str
    r: float
    doubts: list[str]
    verdict: str | None
    note: str
    changed: bool  # it was judged, but a new rule gave it another result


class Doubts(BaseModel):
    count: int  # that fit the filters
    rows: list[Doubted]
    trades: int  # all that ended
    doubted: int  # or judged
    right: int
    wrong: int
    kinds: dict[str, int]


class Review(BaseModel):
    source: Source
    symbol: Annotated[str, Field(max_length=20)]
    session: SessionKey
    at: AwareDatetime
    verdict: Verdict | None  # None: take it back
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""


def _found(source: Source) -> str:
    """Every doubted trade with its review, and those that the user judged without a doubt."""
    own = "t.id" if source == "live" else "NULL::bigint"
    return (
        f"SELECT {own} AS id, m.symbol, m.broker_symbol, m.name, m.kind, m.decimals, t.session,"  # noqa: S608
        " t.number, t.side, t.at, t.entry, t.stop, t.emergency, t.closed_at, t.exit, t.result,"
        f" t.ended_by, t.r, t.doubts, v.note, abs(v.r - t.r) > {SAME}"
        " OR v.ended_by <> t.ended_by AS changed, v.verdict AS judged"
        f" FROM {TABLES[source]} t JOIN trade_markets m ON m.id = t.market_id"
        " LEFT JOIN trade_reviews v ON v.strategy = 'orb' AND v.market_id = t.market_id"
        " AND v.session = t.session AND v.at = t.at WHERE t.doubts <> '{}'"
        " OR v.verdict IS NOT NULL"
    )


def add_routes(app: FastAPI, database: Database) -> None:
    @app.get("/strategies/orb/doubts")
    async def doubts(
        source: Source = "live",
        doubt: Doubt = "",
        state: Literal["", "open", "right", "wrong"] = "",
        symbol: Annotated[str, Query(max_length=20)] = "",
        skip: Annotated[int, Query(ge=0)] = 0,
    ) -> Doubts:
        db = database.pool
        judged = "CASE WHEN changed THEN NULL ELSE judged END"
        fits = (
            f" FROM ({_found(source)}) AS f WHERE ($1 = '' OR $1 = ANY(doubts))"
            f" AND ($2 = '' OR coalesce({judged}, 'open') = $2) AND ($3 = '' OR symbol = $3)"
        )
        asked = doubt, state, symbol
        rows = await db.fetch(
            f"SELECT *, {judged} AS verdict{fits} ORDER BY at DESC, symbol, session"  # noqa: S608
            f" LIMIT {PAGE} OFFSET $4",
            *asked,
            skip,
        )
        numbers: dict[str, Any] = dict(
            await db.fetchrow(
                f"SELECT count(*) AS doubted, count(*) FILTER (WHERE {judged} = 'right') AS right,"  # noqa: S608
                f" count(*) FILTER (WHERE {judged} = 'wrong') AS wrong"
                f" FROM ({_found(source)}) AS f"
            )
        )
        kinds = await db.fetch(
            f"SELECT unnest(doubts) AS doubt, count(*) AS n FROM {TABLES[source]}"  # noqa: S608
            " WHERE doubts <> '{}' GROUP BY 1"
        )
        return Doubts(
            count=await db.fetchval(f"SELECT count(*){fits}", *asked),
            rows=[
                Doubted(**{**r, "note": r["note"] or "", "changed": bool(r["changed"])})
                for r in rows
            ],
            trades=await db.fetchval(
                f"SELECT count(*) FROM {TABLES[source]} WHERE result <> 'void'"  # noqa: S608
            ),
            kinds={k["doubt"]: k["n"] for k in kinds},
            **numbers,
        )

    @app.put("/strategies/orb/reviews", status_code=204)
    async def review(wanted: Review) -> None:
        key = wanted.symbol, wanted.session, wanted.at
        trade = await database.pool.fetchrow(
            f"SELECT t.market_id, t.ended_by, t.r FROM {TABLES[wanted.source]} t"  # noqa: S608
            " JOIN trade_markets m ON m.id = t.market_id"
            " WHERE m.symbol = $1 AND t.session = $2 AND t.at = $3 AND t.ended_by IS NOT NULL",
            *key,
        )
        if trade is None:
            raise HTTPException(404, "This trade does not exist, or it is still open.")
        if wanted.verdict is None:
            await database.pool.execute(
                "DELETE FROM trade_reviews WHERE strategy = 'orb' AND market_id = $1"
                " AND session = $2 AND at = $3",
                trade["market_id"],
                *key[1:],
            )
            return
        await database.pool.execute(
            "INSERT INTO trade_reviews (strategy, market_id, session, at, verdict, note, ended_by,"
            " r) VALUES ('orb', $1, $2, $3, $4, $5, $6, $7)"
            " ON CONFLICT (strategy, market_id, session, at) DO UPDATE SET"
            " verdict = excluded.verdict, note = excluded.note, ended_by = excluded.ended_by,"
            " r = excluded.r, reviewed_at = now()",
            trade["market_id"],
            *key[1:],
            wanted.verdict,
            wanted.note,
            trade["ended_by"],
            trade["r"],
        )
