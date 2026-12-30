"""Keeps the daily prices that models learn from: the Nasdaq 100, indices, and what moves them.

Yahoo's prices are for learning, because they go back many years. Those of IC Markets are where the
user trades. They only show here whether both mean the same company, and are never mixed.
What moves an index at home comes from Yahoo, central banks and an exchange: see study_home.py.
"""

import asyncio
import logging
import re
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from difflib import SequenceMatcher
from typing import Any

import asyncpg
import httpx

from . import index_members, official
from .database import Database
from .index_members import ListUnreadable, Spell
from .jobs import DATABASE_ERRORS, RETRY, Job, JobFailed
from .mt5 import Mt5RequestFailed, Mt5Unavailable
from .prices import Prices
from .study_goods import GOODS
from .study_home import SOURCES, clock
from .study_markets import AMERICA, next_ready
from .yahoo import DailyBar, Yahoo, YahooRefused, YahooUnavailable

log = logging.getLogger(__name__)

BEGINNING = date(2007, 1, 1)  # the list of changes goes back to here
LIST_EVERY = timedelta(days=7)
OVERLAP = timedelta(days=10)  # asked for again each time, to see corrections and splits
PAUSE = 1.0  # seconds between questions to Yahoo
OFFICIAL_EVERY = timedelta(hours=3)  # they publish at different times of the day
GIVE_UP = 5  # questions in a row without an answer
BROKER_DAYS = 120  # enough to compare. More would make MT5 download years of minutes
SAME_PRICE = 0.02  # how far the closes of Yahoo and IC Markets may usually be apart
MIN_DAYS = 20  # to compare

# All cash indices of IC Markets but CHINA50, of which Yahoo has no history.
# Our name (that of IC Markets), Yahoo's symbol, and the name of the index.
INDICES = (
    ("USTEC", "^NDX", "Nasdaq 100"),
    ("US500", "^GSPC", "S&P 500"),
    ("US30", "^DJI", "Dow Jones"),
    ("US2000", "^RUT", "Russell 2000"),
    ("DE40", "^GDAXI", "DAX 40"),
    ("UK100", "^FTSE", "FTSE 100"),
    ("F40", "^FCHI", "CAC 40"),
    ("ES35", "^IBEX", "IBEX 35"),
    ("IT40", "FTSEMIB.MI", "FTSE MIB"),
    ("NETH25", "^AEX", "AEX 25"),
    ("SWI20", "^SSMI", "SMI 20"),
    ("SE30", "^OMX", "OMX Stockholm 30"),
    ("JP225", "^N225", "Nikkei 225"),
    ("HK50", "^HSI", "Hang Seng"),
    ("CHINAH", "^HSCE", "Hang Seng China"),
    ("AUS200", "^AXJO", "ASX 200"),
    ("MidDE50", "^MDAXI", "MDAX 50"),
    ("TecDE30", "^TECDAX", "TecDAX 30"),
    ("NOR25", "OBX.OL", "OBX 25"),
    ("SA40", "^J200.JO", "Top 40 of South Africa"),
    ("CA60", "^GSPTSE", "S&P/TSX"),  # of more companies, because Yahoo has no years of the 60
)
FACTORS = (
    ("VIX", "^VIX", "Expected volatility of the S&P 500"),
    ("DXY", "DX-Y.NYB", "US dollar index"),
    ("US10Y", "^TNX", "US 10-year yield"),
    ("US3M", "^IRX", "US 3-month yield"),
    ("GOLD", "GC=F", "Gold"),
    ("WTI", "CL=F", "Oil"),
    ("SEMIS", "^SOX", "Semiconductor shares"),
    ("CREDIT", "HYG", "Bonds of risky companies"),
    ("BONDS", "TLT", "Long US government bonds"),
)
# Yahoo keeps the prices of a company under its last ticker.
MOVED = {"NLOK": "GEN", "RIMM": "BB", "FI": "FISV"}
# Another company bought the old name with the ticker, so the prices before are its own.
NAME_SOLD = frozenset({"BBBY"})  # Overstock.com
MARKETS = (".NAS", ".NAS-24", ".NYSE", ".NYSE-24")  # the first that IC Markets has
# Words that say nothing about which company it is.
COMMON = frozenset(
    "the inc incorporated corp corporation co company companies ltd limited plc nv sa se ag ab asa"
    " holding holdings group class a b c new com international technologies technology"
    " and of american".split()
)


def same_company(ours: str, theirs: str) -> bool:
    """Old tickers are given to other companies, so the name must fit as well."""

    def words(name: str) -> list[str]:
        found = re.sub(r"[^a-z0-9 ]", "", name.casefold().replace("-", " ").replace(".", " "))
        return [w for w in found.split() if w not in COMMON]

    a, b = words(ours), words(theirs)
    if set(a) & set(b):
        return True
    a, b = "".join(a), "".join(b)
    if min(len(a), len(b)) < 4:
        return False
    # Flextronics became Flex, and Supermicro is written in two words.
    return a.startswith(b) or b.startswith(a) or SequenceMatcher(None, a, b).ratio() > 0.9


class Study(Job):
    id = "study"
    name = "Prices to learn from"
    about = "Daily prices of the Nasdaq 100 and of stock indices, soon after each market closes"
    after_start = 45.0  # the predictions of the last close wait for them

    def __init__(self, database: Database, yahoo: Yahoo, prices: Prices) -> None:
        super().__init__(database)
        self._yahoo = yahoo
        self._prices = prices
        self.then: Callable[[], None] = lambda: None  # called when new prices are there
        self._all_read = True  # each series of SOURCES at least once

    def after(self, last: datetime) -> datetime:
        """What was never read keeps the models of the indices from learning."""
        return next_ready(last) if self._all_read else last + timedelta(seconds=RETRY)

    async def _restore(self) -> None:
        await super()._restore()
        await self._see_if_all_read()

    async def _see_if_all_read(self) -> None:
        try:
            read = await self._database.pool.fetchval(
                "SELECT count(*) FROM study_series WHERE kind = 'home' AND yahoo_at IS NOT NULL"
                " AND symbol = ANY($1::text[])",
                list(SOURCES),
            )
        except DATABASE_ERRORS:
            read = 0  # asking once more than needed does no harm
        self._all_read = read == len(SOURCES)

    def _due(self, earliest: datetime) -> datetime:
        """Series that are new in this version of the app do not wait for the next close."""
        return super()._due(earliest) if self._all_read else earliest

    async def work(self) -> dict[str, Any]:
        parts = [await self._list()]
        # Both finish, whatever happens to the other: the Riksbank alone takes some minutes.
        for found in await asyncio.gather(
            self._from_yahoo(), self._from_officials(), return_exceptions=True
        ):
            if isinstance(found, BaseException):
                raise found
            parts.append(found)
        await self._see_if_all_read()
        self.then()
        parts.append(await self._from_broker())
        return {"message": ". ".join(p for p in parts if p)}

    # ------------------------------------------------------------------ what there is
    async def _list(self) -> str:
        db = self._database.pool
        await db.executemany(
            "INSERT INTO study_series (symbol, yahoo_symbol, name, kind, broker_symbol)"
            " VALUES ($1, $2, $3, $4, $5) ON CONFLICT (kind, symbol) DO UPDATE"
            " SET yahoo_symbol = excluded.yahoo_symbol, name = excluded.name",
            [(*i, "index", i[0]) for i in INDICES] + [(*f, "factor", None) for f in FACTORS],
        )
        await db.executemany(
            "INSERT INTO study_series (symbol, yahoo_symbol, name, kind, origin)"
            " VALUES ($1, $2, $3, 'home', $4) ON CONFLICT (kind, symbol) DO UPDATE"
            " SET yahoo_symbol = excluded.yahoo_symbol, name = excluded.name,"
            " origin = excluded.origin",
            [(symbol, s.code or symbol, s.name, s.origin) for symbol, s in SOURCES.items()],
        )
        await db.executemany(
            "INSERT INTO study_series (symbol, yahoo_symbol, name, kind, broker_symbol, origin)"
            " VALUES ($1, $2, $3, $4, $2, 'icmarkets') ON CONFLICT (kind, symbol) DO UPDATE"
            " SET name = excluded.name",
            [(symbol, g.broker, g.name, g.group) for symbol, g in GOODS.items()],
        )
        read = await db.fetchval("SELECT last_ok FROM task_runs WHERE task = 'index_members'")
        now = datetime.now(UTC)
        if read and now - read < LIST_EVERY:
            return ""
        self.doing = "The list of the Nasdaq 100"
        try:
            async with httpx.AsyncClient(
                headers={"User-Agent": index_members.AGENT}, timeout=30
            ) as client:
                spells = await index_members.read(client)
        except (httpx.HTTPError, ListUnreadable) as exc:
            reason = str(exc) if isinstance(exc, ListUnreadable) else "Wikipedia does not answer."
            if read is None:
                raise JobFailed(reason) from None
            log.warning("the members of the Nasdaq 100 stay as they were: %s", reason)
            return "The list of the Nasdaq 100 was not read"
        joined, left = await self._save_members(spells, now)
        if read is None or not (joined or left):
            return ""
        news = [f"{', '.join(who)} {what}" for who, what in ((joined, "joined"), (left, "left"))]
        return " and ".join(n for n, who in zip(news, (joined, left), strict=True) if who)

    async def _save_members(self, spells: list[Spell], now: datetime) -> tuple[list, list]:
        """Returns the tickers that are new and those that are gone since the last time."""
        now_there = "SELECT s.symbol FROM index_members m JOIN study_series s ON s.id = m.series_id"
        now_there += " WHERE m.gone IS NULL"
        # A ticker of the past can be that of another company today, which has a row of its own.
        names: dict[str, str] = {}
        for spell in sorted(spells, key=lambda s: s.left or date.max, reverse=True):
            names.setdefault(spell.ticker, spell.company)
        async with self._database.pool.acquire() as db, db.transaction():
            before = {r[0] for r in await db.fetch(now_there)}
            await db.executemany(
                "INSERT INTO study_series (symbol, yahoo_symbol, name, kind)"
                " VALUES ($1, $2, $3, 'share') ON CONFLICT (kind, symbol) DO UPDATE"
                " SET yahoo_symbol = excluded.yahoo_symbol, name = excluded.name",
                [(t, MOVED.get(t, t).replace(".", "-"), name) for t, name in names.items()],
            )
            await db.execute("DELETE FROM index_members")
            await db.executemany(
                "INSERT INTO index_members (series_id, joined, gone)"
                " SELECT id, coalesce($2::date, '-infinity'), $3 FROM study_series"
                " WHERE kind = 'share' AND symbol = $1",
                [(s.ticker, s.joined, s.left) for s in spells],
            )
            await db.execute(
                "INSERT INTO task_runs (task, last_ok) VALUES ('index_members', $1)"
                " ON CONFLICT (task) DO UPDATE SET last_ok = $1",
                now,
            )
            after = {r[0] for r in await db.fetch(now_there)}
        return sorted(after - before), sorted(before - after)

    # ---------------------------------------------------------------------- Yahoo
    async def _from_yahoo(self) -> str:
        """All years once, and then the new days of those that are predicted or needed for it."""
        now = datetime.now(UTC)
        rows = await self._database.pool.fetch(
            "SELECT s.*, m.there, p.last FROM study_series s"
            " CROSS JOIN LATERAL (SELECT EXISTS (SELECT FROM index_members"
            "  WHERE series_id = s.id AND gone IS NULL) AS there) m"
            " CROSS JOIN LATERAL (SELECT max(day) AS last FROM study_prices"
            "  WHERE series_id = s.id AND source = 'yahoo') p"
            " WHERE s.origin = 'yahoo' AND (s.yahoo_at IS NULL OR s.kind <> 'share' OR m.there)"
            " ORDER BY m.there DESC, s.kind, s.symbol"
        )
        wanted = [
            r
            for r in rows
            if r["yahoo_at"] is None
            or r["yahoo_at"] < clock(r["kind"], r["symbol"]).last_ready(now)
        ]
        without, silent = 0, 0
        for n, row in enumerate(wanted, start=1):
            self.doing = f"{row['symbol']} from Yahoo ({n} of {len(wanted)})"
            await asyncio.sleep(PAUSE)
            try:
                problem = await self._read(row)
            except YahooUnavailable as exc:
                silent += 1
                if exc.limited or silent >= GIVE_UP:
                    raise JobFailed(str(exc)) from None  # goes on from here in half an hour
                continue
            silent = 0
            without += problem is not None
            await self._database.pool.execute(
                "UPDATE study_series SET yahoo_at = $2, problem = $3 WHERE id = $1",
                row["id"],
                datetime.now(UTC),
                problem,
            )
        if not wanted:
            return ""
        return f"{len(wanted) - without} price series are up to date" + (
            f", {without} have no prices" if without else ""
        )

    async def _from_officials(self) -> str:
        """One after the other. The rest does not need them, so a missing answer stops nothing."""
        db = self._database.pool
        rows = await db.fetch(
            "SELECT s.id, s.origin, s.yahoo_symbol, (SELECT max(day) FROM study_prices"
            "  WHERE series_id = s.id) AS last FROM study_series s"
            " WHERE s.origin NOT IN ('yahoo', 'icmarkets')"
            " AND (s.yahoo_at IS NULL OR s.yahoo_at < $1) ORDER BY s.yahoo_at NULLS FIRST, s.id",
            datetime.now(UTC) - OFFICIAL_EVERY,
        )
        silent: dict[str, str] = {}
        async with official.client() as client:
            for row in rows:
                origin = row["origin"]
                if origin in silent:
                    continue
                since = row["last"] - OVERLAP if row["last"] else BEGINNING
                try:
                    found = await official.read(client, origin, row["yahoo_symbol"], since)
                except official.OfficialUnavailable as exc:
                    silent[origin] = str(exc)
                    continue
                bars = [DailyBar(day, v, v, v, v, None, None) for day, v in found]
                await self._save(row["id"], "official", bars)
                await db.execute(
                    "UPDATE study_series SET yahoo_at = $2 WHERE id = $1",
                    row["id"],
                    datetime.now(UTC),
                )
                await asyncio.sleep(official.PAUSE.get(origin, PAUSE) if PAUSE else 0)
        return " ".join(silent.values()).removesuffix(".")

    async def _read(self, row: asyncpg.Record) -> str | None:
        """Save what is new. Returns why there is nothing to learn from."""
        symbol, last = row["yahoo_symbol"], row["last"]
        try:
            found = await self._yahoo.daily(symbol, last - OVERLAP if last else BEGINNING)
            if last and (found.split or await self._changed(row["id"], found.bars)):
                found, last = await self._yahoo.daily(symbol, BEGINNING), None
        except YahooRefused:
            return "Yahoo does not have it any more."
        # The tickers of present members and those in MOVED are right, whatever the company's name.
        past = row["kind"] == "share" and not row["there"] and symbol not in MOVED.values()
        if past and symbol in NAME_SOLD:
            return "Another company has its name and ticker now."
        if past and not same_company(row["name"], found.company):
            log.info("%s is %s at Yahoo, not %s", symbol, found.company or "nobody", row["name"])
            return f"At Yahoo this ticker is {found.company or 'without a name'} now."
        if not found.bars and not last:
            return "Yahoo has no prices of it."
        await self._save(row["id"], "yahoo", found.bars, replace=last is None)
        return None

    async def _changed(self, series: int, bars: list[DailyBar]) -> bool:
        """Whether the same days have other prices now, as after a split."""
        rows = await self._database.pool.fetch(
            "SELECT day, close FROM study_prices"
            " WHERE series_id = $1 AND source = 'yahoo' AND day = ANY($2::date[])",
            series,
            [b.day for b in bars],
        )
        saved = dict(rows)
        both = [(saved[b.day], b.close) for b in bars if b.day in saved]
        return bool(both) and abs(both[0][0] - both[0][1]) > 0.01 * abs(both[0][0])

    async def _save(
        self, series: int, source: str, bars: list[DailyBar], *, replace: bool = False
    ) -> None:
        async with self._database.pool.acquire() as db, db.transaction():
            if replace:
                await db.execute(
                    "DELETE FROM study_prices WHERE series_id = $1 AND source = $2", series, source
                )
            await db.executemany(
                "INSERT INTO study_prices VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)"
                " ON CONFLICT (series_id, source, day) DO UPDATE SET open = excluded.open,"
                " high = excluded.high, low = excluded.low, close = excluded.close,"
                " volume = excluded.volume, dividend = excluded.dividend",
                [(series, source, *b) for b in bars],
            )

    # ----------------------------------------------------------------- IC Markets
    async def _from_broker(self) -> str:
        offered = {o.symbol for o in self._prices.offered}
        if not offered:
            return "IC Markets is not connected"
        db = self._database.pool
        rows = await db.fetch(
            "SELECT s.* FROM study_series s WHERE s.kind = 'index' OR EXISTS"
            " (SELECT FROM index_members m WHERE m.series_id = s.id AND m.gone IS NULL)"
            " ORDER BY s.kind, s.symbol"
        )
        ready, missing, failed = AMERICA.last_ready(datetime.now(UTC)), [], []
        for n, row in enumerate(rows, start=1):
            names = [row["symbol"]] if row["kind"] == "index" else []
            names = names or [row["symbol"] + market for market in MARKETS]
            symbol = next((name for name in names if name in offered), None)
            if symbol != row["broker_symbol"]:
                await db.execute(
                    "UPDATE study_series SET broker_symbol = $2, broker_at = NULL WHERE id = $1",
                    row["id"],
                    symbol,
                )
            elif row["broker_at"] and row["broker_at"] >= ready:
                continue
            if symbol is None:
                missing.append(row["symbol"])
                continue
            self.doing = f"{symbol} from IC Markets ({n} of {len(rows)})"
            try:
                days = await self._prices.days(symbol, BROKER_DAYS)
            except Mt5RequestFailed:
                failed.append(symbol)
                continue
            except Mt5Unavailable as exc:
                return f"IC Markets: {exc}"
            bars = [
                DailyBar(day, c.open, c.high, c.low, c.close, c.volume, None) for day, c in days
            ]
            await self._save(row["id"], "icmarkets", bars, replace=True)
            await db.execute(
                "UPDATE study_series SET broker_at = $2 WHERE id = $1", row["id"], datetime.now(UTC)
            )
        other = await self._not_alike()
        parts = [
            f"IC Markets does not have {', '.join(missing)}" if missing else "",
            f"no answer about {', '.join(failed)}" if failed else "",
            f"other prices than Yahoo for {', '.join(other)}" if other else "",
        ]
        return ", ".join(p for p in parts if p)

    async def _not_alike(self) -> list[str]:
        """Symbols whose prices at IC Markets are those of something else."""
        rows = await self._database.pool.fetch(
            "SELECT s.symbol FROM study_series s"
            " JOIN study_prices y ON y.series_id = s.id AND y.source = 'yahoo'"
            " JOIN study_prices b ON b.series_id = s.id AND b.day = y.day"
            "  AND b.source = 'icmarkets'"
            " WHERE s.kind = 'share' GROUP BY s.symbol HAVING count(*) >= $1"
            " AND percentile_cont(0.5) WITHIN GROUP (ORDER BY abs(b.close / y.close - 1)) > $2"
            " ORDER BY 1",
            MIN_DAYS,
            SAME_PRICE,
        )
        return [r[0] for r in rows]
