"""Finds the signals of ORB while the app is open, and trades them on paper.

Every 5 minutes it reads the finished candles of all markets, on a connection of its own to
MetaTrader 5. After a break it reads what is missing: signals that are found too late are kept, but
not traded, and open trades go on from the stored candles. Nothing is ever sent to the broker.

Shares are read from symbols that trade around the clock, because only those have a candle at 09:30.
Their nights are left out: a single quote with a spread of 50 times the usual one would end trades
at prices that no exchange had. The opening of a share comes from the exchange (openings.py), so
what happens to it from 09:30 is only worked out once the first half hour is over.
"""

import asyncio
import logging
import time
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, timedelta
from typing import NamedTuple

import asyncpg

from . import orb, orb_engine, paper
from .bell import Note
from .candles import ICMARKETS_CLOCK, NEW_YORK, Candle, server_to_utc, utc_to_server
from .database import Database
from .hours import share_hours
from .jobs import DATABASE_ERRORS
from .mt5 import Mt5Link, Mt5RequestFailed, Mt5Unavailable
from .openings import Openings
from .yahoo import Yahoo

log = logging.getLogger(__name__)

END_OF_TIME = datetime(9999, 1, 1, tzinfo=UTC)
SETTLES = 3.0  # seconds after a candle ends until it is read
ASK_AGAIN = 10.0  # when the newest candle of a market is not there yet
LOADS = 1.0  # between two looks at what MT5 has after a break
ASK_FOR = 60.0  # and for how long
LATE = timedelta(minutes=3)  # a signal that is found later is not traded any more
SPAN = timedelta(days=5)  # of one request
SHARES_REST = timedelta(minutes=30)  # after their close
OVERLAP = timedelta(hours=1)  # read again, in case a candle was missing
TIMEOUT = 90.0
QUOTE_SECONDS = 1.0
WATCHED = 20.0  # seconds after somebody looked at an account
FIELDS = "ts", "open", "high", "low", "close", "spread"
PART = 300  # candles, a little more than a day
DOUBT_AFTER = timedelta(days=10)  # how long a trade is followed further, to see what a hair changes
MOST_DOUBTED = 20_000  # candles of one trade
JUMP = 0.02  # how near to a whole number a split of a share is
SPLITS = (2, 3, 4, 5, 6, 7, 8, 10, 15, 20, 25, 30, 40, 50)


class Market(NamedTuple):
    id: int
    symbol: str
    broker_symbol: str
    name: str
    kind: str
    decimals: int


class Fresh(NamedTuple):
    """A new signal that can be traded."""

    rules: orb.Rules
    market: Market
    side: int


class Price(NamedTuple):
    bid: float
    ask: float


def is_split(before: float, after: float) -> bool:
    """A share that suddenly costs a half, a third, or twice as much was split, not sold."""
    ratio = max(before, after) / min(before, after)
    return any(abs(ratio / n - 1) < JUMP for n in SPLITS)


def trades_on(day: date, rules: orb.Rules = orb.ORB_NEW_YORK) -> bool:
    """Whether signals are looked for in this session on this day."""
    return share_hours(day) is not None if rules.share_days else day.weekday() < 5


def in_hours(ts: datetime) -> bool:
    """Whether American shares trade at this time."""
    hours = share_hours(ts.astimezone(NEW_YORK).date())
    return hours is not None and hours[0] <= ts < hours[1]


def last_close(at: datetime) -> datetime:
    """The newest time until which shares have candles: now, or the last time that they closed."""
    day = at.astimezone(NEW_YORK).date()
    while True:
        hours = share_hours(day)
        if hours and hours[0] < at:
            return min(at, hours[1])
        day -= timedelta(days=1)


def ends_of(rules: orb.Rules, *, share: bool) -> Callable[[datetime], datetime]:
    """Gives the first end of a session after a time."""

    def ends(ts: datetime) -> datetime:
        day = ts.astimezone(rules.zone).date()
        while True:
            if trades_on(day, rules):
                end = orb.session(day, rules)[1]
                if share and (hours := share_hours(day)):
                    end = min(end, hours[1])
                if ts < end:
                    return end
            day += timedelta(days=1)

    return ends


def looks_at(rules: orb.Rules, symbol: str) -> bool:
    return not rules.symbols or symbol in rules.symbols


def in_session(end: datetime) -> list[orb.Rules]:
    """The sessions for which a candle that ended now can be a signal."""
    found = []
    for rules in orb.SESSIONS.values():
        day = end.astimezone(rules.zone).date()
        opens, closes = orb.session(day, rules)
        if opens < end <= closes and trades_on(day, rules):
            found.append(rules)
    return found


def slot(now: datetime) -> datetime:
    """The end of the newest finished candle."""
    return now.replace(minute=now.minute // 5 * 5, second=0, microsecond=0)


class Trading:
    def __init__(self, database: Database, link: Mt5Link, yahoo: Yahoo) -> None:
        self._database = database
        self._openings = Openings(database, yahoo)
        self._link = link
        self._markets: list[Market] = []
        self._prepared = False  # the symbols are in Market Watch
        self._missing: set[str] = set()  # symbols that the broker does not have
        self._fresh = True  # nothing was read yet on this connection
        self._again: dict[int, datetime] = {}  # by market: read from here once more
        self._notes: list[Note] = []
        self._watched_at = 0.0
        self.prices: dict[int, Price] = {}  # by market
        self.version = 0  # goes up with every change of a signal or a trade
        self.message = "Connecting to MetaTrader 5."
        self.ok = False
        self.read_until: datetime | None = None

    # ------------------------------------------------------------ what the app sees
    def watch(self) -> None:
        """Somebody looks at an account, so its open trades need the newest prices."""
        self._watched_at = time.monotonic()

    async def notes(self) -> list[Note]:
        ready, self._notes = self._notes, []
        return ready

    # ------------------------------------------------------------ the loop
    async def run(self) -> None:
        """Run until cancelled."""
        try:
            while True:
                try:
                    await self._go_on()
                except Mt5Unavailable as exc:
                    self.ok, self.message, self._prepared = False, str(exc), False
                    self.prices = {}  # they would soon be old
                    if self._link.ended:
                        await asyncio.Event().wait()
                    await asyncio.sleep({"closed": 3, "busy": 30, "error": 10}[exc.state])
                except Mt5RequestFailed as exc:
                    log.warning("trading: MetaTrader 5 did not answer (%s)", exc)
                    self.ok, self.message = False, "MetaTrader 5 gives no prices."
                    await asyncio.sleep(5)
                except DATABASE_ERRORS:
                    await asyncio.sleep(2)
                except Exception:
                    log.exception("the signals could not be looked for")
                    self.ok, self.message = False, "It failed. Details are in the log."
                    await asyncio.sleep(30)
        finally:
            await self._link.stop()

    async def _go_on(self) -> None:
        if not self._markets:
            rows = await self._database.pool.fetch(
                "SELECT id, symbol, broker_symbol, name, kind, decimals FROM trade_markets"
                " ORDER BY id"
            )
            self._markets = [Market(**r) for r in rows]
        if not self._prepared:
            if not self._link.connected:
                await self._link.connect()
            await self._prepare()
        end = slot(datetime.now(UTC) - timedelta(seconds=SETTLES))
        if self.read_until is None or end > self.read_until:
            await self.step(end)
        elif self._openings.due(datetime.now(UTC)):
            await self._read_openings()
        elif time.monotonic() - self._watched_at < WATCHED:
            await self._read_quotes()
        await asyncio.sleep(QUOTE_SECONDS)

    async def _prepare(self) -> None:
        names = [m.broker_symbol for m in self._markets]
        found = await self._link.call("select", names, timeout=TIMEOUT)
        self._missing = set(names) - set(found)
        if self._missing:
            log.warning("trading: IC Markets has no %s", ", ".join(sorted(self._missing)))
        for name, step in await self._link.call("smallest_trades", found, timeout=TIMEOUT):
            if step > 0:
                await self._database.pool.execute(
                    "UPDATE trade_markets SET unit_step = $2 WHERE broker_symbol = $1", name, step
                )
        self._prepared = self._fresh = True

    async def _read_quotes(self) -> datetime:
        """Returns the time of the newest one: the clock of the broker, not of this computer."""
        ids = {m.broker_symbol: m.id for m in self._markets if m.broker_symbol not in self._missing}
        rows = await self._link.call("quotes", list(ids), timeout=TIMEOUT)
        newest = server_to_utc(max((row[1] for row in rows), default=0), ICMARKETS_CLOCK)
        closed = set() if in_hours(newest) else {m.id for m in self._markets if m.kind == "share"}
        self.prices = {
            ids[name]: Price(bid, ask)
            for name, _, bid, ask, _ in rows
            if bid and ask and ids[name] not in closed
        }
        return newest

    # ------------------------------------------------------------ one step
    async def step(self, end: datetime) -> None:
        """Read all candles that ended until `end`, and do what follows from them."""
        started = time.monotonic()
        # Fails when MT5 has no connection to the broker: then its candles can be unfinished.
        broker = await self._read_quotes()
        shares_end = last_close(end)
        # After the close they are read for a while, in case a candle comes late, and then rest.
        rest = not (self._fresh or self._again) and self.read_until >= shares_end + SHARES_REST
        markets = [
            m
            for m in self._markets
            if m.broker_symbol not in self._missing and not (rest and m.kind == "share")
        ]
        starts, long = {}, False
        for m in markets:
            until = shares_end if m.kind == "share" else end
            starts[m.id], is_long = await self._start_of(m, until)
            long |= is_long
        failed: set[str] = set()
        if long or self._fresh:
            await self._load(starts, end)
        waiting = markets
        # At night and in quiet moments a candle can be missing for good, so not for long.
        while True:
            late = []
            for m in waiting:
                try:
                    if not await self._read(m, starts[m.id], end, broker):
                        late.append(m)
                    failed.discard(m.symbol)
                except Mt5RequestFailed as exc:
                    log.warning("trading: no candles of %s (%s)", m.broker_symbol, exc)
                    failed.add(m.symbol)
            if len(failed) == len(markets):
                raise Mt5RequestFailed("no market can be read")
            active = in_session(end)
            waiting = [m for m in late if any(looks_at(rules, m.symbol) for rules in active)]
            await self.evaluate()
            if not waiting or time.monotonic() - started > ASK_FOR:
                break
            await asyncio.sleep(ASK_AGAIN)
            broker = await self._read_quotes()
        # What was missing for longer is read once more in the next step: MT5 may still load it.
        self._again = starts if long or self._fresh else {}
        self._fresh = False
        self.read_until = end
        missing = failed | {m.symbol for m in self._markets if m.broker_symbol in self._missing}
        names = ", ".join(sorted(missing))
        self.ok, self.message = True, f"IC Markets gives no prices for {names}." if names else ""
        await self._read_openings()

    async def _read_openings(self) -> None:
        now = datetime.now(UTC)
        if self._openings.due(now) and await self._openings.read(now):
            await self.evaluate()
        if self._openings.failed:
            self.message = "Yahoo gives no opening prices. The signals of shares wait for them."
        elif self.message.startswith("Yahoo"):
            self.message = ""

    async def _start_of(self, market: Market, end: datetime) -> tuple[datetime, bool]:
        """From when candles are read, and whether that is after a break."""
        if again := self._again.get(market.id):
            return again, False
        last = await self._database.pool.fetchval(
            "SELECT ts FROM trade_candles WHERE market_id = $1 ORDER BY ts DESC LIMIT 1", market.id
        )
        if last is None:
            # The first time: whole days, so that there are boxes, and as many as the others have.
            today = end.astimezone(NEW_YORK).date()
            first = await self._database.pool.fetchval("SELECT min(day) FROM signals")
            day = min(first or today, today)
            midnight = datetime(day.year, day.month, day.day, tzinfo=NEW_YORK)
            return midnight.astimezone(UTC), True
        start = last + orb.STEP - OVERLAP
        # A market without newer candles, such as a halted share, is no break when we were here.
        away = self.read_until is None or end - self.read_until > OVERLAP
        return start, away and end - start > 2 * OVERLAP

    async def _load(self, starts: dict[int, datetime], end: datetime) -> None:
        """After a break MT5 is still loading, and answers with a part. Ask until it is the same."""
        before = None
        for _ in range(5):
            counts = []
            for m in self._markets:
                if m.id not in starts:
                    continue
                try:
                    counts.append(len(await self._candles(m, starts[m.id], end)))
                except Mt5RequestFailed:
                    counts.append(-1)
            if counts == before:
                break
            before = counts
            await asyncio.sleep(LOADS)

    async def _read(self, market: Market, start: datetime, end: datetime, broker: datetime) -> bool:
        """Store the candles of a market. True when the newest one is there."""
        candles = [c for c in await self._candles(market, start, end) if c.ts + orb.STEP <= broker]
        newest = any(c.ts == end - orb.STEP for c in candles)
        if market.kind == "share":
            candles = [c for c in candles if in_hours(c.ts)]
        if not candles:
            return newest
        columns = list(zip(*candles, strict=True))
        async with self._database.pool.acquire() as conn, conn.transaction():
            changed = await conn.fetch(
                "INSERT INTO trade_candles AS old (market_id, ts, open, high, low, close, spread)"
                " SELECT $1, * FROM unnest($2::timestamptz[], $3::float8[], $4::float8[],"
                " $5::float8[], $6::float8[], $7::float8[])"
                " ON CONFLICT (market_id, ts) DO UPDATE SET open = excluded.open,"
                " high = excluded.high, low = excluded.low, close = excluded.close,"
                " spread = excluded.spread WHERE (old.open, old.high, old.low, old.close)"
                " IS DISTINCT FROM (excluded.open, excluded.high, excluded.low, excluded.close)"
                " RETURNING ts",
                market.id,
                *(columns[Candle._fields.index(n)] for n in FIELDS),
            )
            if changed:
                # Open signals that were already followed past such a candle go back to it.
                await conn.execute(
                    "UPDATE signals SET checked = greatest(at, $2),"
                    " moved_at = CASE WHEN moved_at <= $2 THEN moved_at END,"
                    " half = CASE WHEN moved_at <= $2 THEN half END"
                    " WHERE market_id = $1 AND closed_at IS NULL AND checked > $2",
                    market.id,
                    min(r["ts"] for r in changed),
                )
        return newest

    async def _candles(self, market: Market, start: datetime, end: datetime) -> list[Candle]:
        found: list[Candle] = []
        while start < end:
            stop = min(start + SPAN, end)
            rows = await self._link.call(
                "candles_between",
                market.broker_symbol,
                "5m",
                utc_to_server(start, ICMARKETS_CLOCK),
                utc_to_server(stop, ICMARKETS_CLOCK),
                timeout=TIMEOUT,
            )
            found += [Candle(server_to_utc(r[0], ICMARKETS_CLOCK), *r[1:]) for r in rows]
            start = stop
        return found

    async def evaluate(self, now: datetime | None = None) -> None:
        """Find signals in the stored candles, follow the open ones, and settle the accounts."""
        now = now or datetime.now(UTC)
        async with self._database.pool.acquire() as conn, conn.transaction():
            fresh = await self._find(conn, now)
            closed = await self._follow(conn)
            await self._doubt(conn)
            traded = await paper.settle(conn)
        if fresh or closed or traded:
            self.version += 1
        if fresh:
            self._notes += _notes(fresh)

    async def _find(self, conn: asyncpg.Connection, now: datetime) -> list[Fresh]:
        """Returns the new ones that can still be traded."""
        fresh: list[Fresh] = []
        for rules in orb.SESSIONS.values():
            for m in self._markets:
                if m.kind != "rate" and looks_at(rules, m.symbol):
                    fresh += await self._find_in(conn, now, rules, m)
        return fresh

    async def _find_in(
        self, conn: asyncpg.Connection, now: datetime, rules: orb.Rules, m: Market
    ) -> list[Fresh]:
        fresh = []
        # The newest day that was looked at, and all days after it.
        since = await conn.fetchval(
            "SELECT max(day) FROM signals WHERE market_id = $1 AND session = $2", m.id, rules.key
        )
        first, last = await conn.fetchrow(
            "SELECT min(ts), max(ts) FROM trade_candles WHERE market_id = $1"
            " AND ts >= coalesce($2, '-infinity'::timestamptz)",
            m.id,
            orb.session(since, rules)[0] if since else None,
        )
        if first is None:
            return []
        day, until = (t.astimezone(rules.zone).date() for t in (first, last))
        while day <= until:
            if trades_on(day, rules):
                bars = await _bars(conn, m.id, *orb.session(day, rules))
                edges = await conn.fetchrow(
                    "SELECT box_high, box_low FROM trade_openings WHERE market_id = $1"
                    " AND day = $2 AND box_high IS NOT NULL",
                    m.id,
                    day,
                )
                for s in orb_engine.signals_of(day, bars, rules, tuple(edges) if edges else None):
                    if m.kind == "share" and not in_hours(s.at):
                        continue  # the last candle of a short day: the market is closed
                    late = now - s.at > LATE
                    new = await conn.fetchval(
                        "INSERT INTO signals (session, market_id, day, number, side, at,"
                        " seen_at, late, entry, stop, target, box_high, box_low, spread,"
                        " checked) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12,"
                        " $13, $14, $6) ON CONFLICT DO NOTHING RETURNING id",
                        rules.key,
                        m.id,
                        day,
                        s.number,
                        s.side,
                        s.at,
                        now,
                        late,
                        *s[3:],
                    )
                    if new and not late:
                        fresh.append(Fresh(rules, m, s.side))
            day += timedelta(days=1)
        return fresh

    async def _follow(self, conn: asyncpg.Connection) -> bool:
        kinds = {m.id: m.kind for m in self._markets}
        changed = False
        for row in await conn.fetch("SELECT * FROM signals WHERE closed_at IS NULL ORDER BY id"):
            share = kinds[row["market_id"]] == "share"
            signal = orb.Signal(*(row[name] for name in orb.Signal._fields))
            ends = ends_of(orb.SESSIONS[row["session"]], share=share)
            state, checked = orb.State(row["moved_at"], row["half"]), row["checked"]
            if row["ran_at"]:  # from the start: a stop that follows the price needs all of it
                state, checked = orb.State(), row["at"]
            before = await _bars_before(conn, row["market_id"], checked)
            # In parts: after a long break most trades end soon, and the rest is not needed.
            most = PART
            while state.result is None and (
                bars := await _bars(conn, row["market_id"], checked, END_OF_TIME, most)
            ):
                found = _go_on_with(signal, bars, state, ends, before, share=share)
                if found.ran_at and found.result is None and len(bars) == most:
                    most *= 2  # nor can it be continued from the next part
                    continue
                state = found
                checked, before = bars[-1].ts + orb.STEP, bars[-orb.RANGE_CANDLES - 1 :]
            if checked == row["checked"] and state.result is None:
                continue
            await conn.execute(
                "UPDATE signals SET checked = $2, moved_at = $3, half = $4, closed_at = $5,"
                " exit = $6, result = $7, r = $8, ran_at = $9, trail = $10,"
                " ended_by = $11 WHERE id = $1",
                row["id"],
                checked,
                *state,
            )
            old = row["moved_at"], row["trail"]
            changed |= state.result is not None or (state.moved_at, state.trail) != old
        return changed

    async def _doubt(self, conn: asyncpg.Connection) -> None:
        """Ask the engine which of the trades that ended deserve a second look."""
        if orb_engine.library() is None:
            return
        kinds = {m.id: m.kind for m in self._markets}
        for row in await conn.fetch(
            "SELECT * FROM signals WHERE closed_at IS NOT NULL AND doubts IS NULL"
            " AND result <> 'void' ORDER BY id"
        ):
            signal = orb.Signal(*(row[name] for name in orb.Signal._fields))
            state = orb.State(*(row[name] for name in orb.State._fields))
            share = kinds[row["market_id"]] == "share"
            ends = ends_of(orb.SESSIONS[row["session"]], share=share)
            until = row["closed_at"] + DOUBT_AFTER
            bars = await _bars(conn, row["market_id"], row["at"], until, MOST_DOUBTED)
            before = await _bars_before(conn, row["market_id"], row["at"])
            found = (
                orb_engine.doubts(signal, state, bars, ends, before, day_only=share) if bars else []
            )
            await conn.execute("UPDATE signals SET doubts = $2 WHERE id = $1", row["id"], found)


def _go_on_with(
    signal: orb.Signal,
    bars: list[orb.Bar],
    state: orb.State,
    ends: Callable[[datetime], datetime],
    before: Sequence[orb.Bar],
    *,
    share: bool,
) -> orb.State:
    if not share:
        return orb_engine.follow(signal, bars, state, ends, before)
    closes = [before[-1].close if before else bars[0].open, *(b.close for b in bars)]
    split = next((n for n, b in enumerate(bars) if is_split(closes[n], b.open)), None)
    state = orb_engine.follow(signal, bars[:split], state, ends, before, day_only=True)
    if split is not None and state.result is None:
        return orb.State(*state[:2], bars[split].ts, closes[split], "void", 0.0, ended_by="split")
    return state


async def _bars_before(conn: asyncpg.Connection, market_id: int, at: datetime) -> list[orb.Bar]:
    """The candles from which the usual range of the next one is known."""
    rows = await conn.fetch(
        "SELECT ts, open, high, low, close, coalesce(spread, 0) FROM trade_bars"
        " WHERE known AND market_id = $1 AND ts < $2 ORDER BY ts DESC LIMIT $3",
        market_id,
        at,
        orb.RANGE_CANDLES + 1,
    )
    return [orb.Bar(*r) for r in reversed(rows)]


async def _bars(
    conn: asyncpg.Connection, market_id: int, start: datetime, end: datetime, most: int = 1000
) -> list[orb.Bar]:
    """Stored candles. One without a spread has the usual one, or else the one before it."""
    rows = await conn.fetch(
        "SELECT b.ts, b.open, b.high, b.low, b.close, coalesce(b.spread, m.usual_spread) AS spread"
        " FROM trade_bars b JOIN trade_markets m ON m.id = b.market_id"
        " WHERE b.known AND b.market_id = $1 AND b.ts >= $2 AND b.ts < $3 ORDER BY b.ts LIMIT $4",
        market_id,
        start,
        end,
        most,
    )
    if not rows:
        return []
    spread = rows[0]["spread"]
    if spread is None:
        spread = await conn.fetchval(
            "SELECT spread FROM trade_bars WHERE market_id = $1 AND spread IS NOT NULL"
            " ORDER BY abs(extract(epoch FROM ts - $2::timestamptz)) LIMIT 1",
            market_id,
            start,
        )
    bars = []
    for r in rows:
        spread = r["spread"] if r["spread"] is not None else (spread or 0.0)
        bars.append(orb.Bar(*tuple(r)[:5], spread))
    return bars


def _notes(fresh: list[Fresh]) -> list[Note]:
    """One for each session."""
    notes = []
    for rules in orb.SESSIONS.values():
        named = [
            f"{f.market.symbol} {'buy' if f.side > 0 else 'sell'}"
            for f in fresh
            if f.rules == rules
        ]
        if named:
            one = len(named) == 1
            title = f"ORB {rules.name}: " + (named[0] if one else f"{len(named)} new signals")
            notes.append(Note(title=title, lines=[", ".join(named)], about="signals"))
    return notes
