"""Keeps prices current while the app is open: live quotes, new candles, and older history.

Each broker has its own copy of MT5, and each copy gets two connections: one for quotes and one for
history. A copy does one thing at a time, and downloading an old year takes it up to 40 seconds, so
history is loaded in small steps.
"""

import asyncio
import contextlib
import logging
import math
import time
from bisect import bisect_left
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from typing import Literal, NamedTuple

import asyncpg
from pydantic import BaseModel

from . import history, hours
from .candles import STEPS, Candle, ServerClock, server_to_utc, utc_to_server
from .database import Database, DatabaseUnavailable
from .history import Older, Series
from .laptop import Laptop
from .mt5 import Mt5Link, Mt5Program, Mt5RequestFailed, Mt5Unavailable
from .settings import load_settings
from .yahoo import WINDOW as YAHOO_WINDOW
from .yahoo import Yahoo, YahooRefused, YahooUnavailable, oldest

log = logging.getLogger(__name__)

MT5_QUOTE_SECONDS = 0.05  # MT5 answers in about a millisecond
HIDDEN = "(hidden)"  # what a window sends instead of an instrument while nobody can see it
HIDDEN_SECONDS = 1.0  # and how often prices are read and sent then
YAHOO_QUOTE_SECONDS = 60
CLOSES_SECONDS = 10
KEEP_FREE = 20 * 2**30  # bytes on this laptop: older candles are not loaded below that
HOURS_SECONDS = 6 * 3600  # the usual trading hours hardly ever change
ON_SCREEN_SECONDS = 5  # how often the newest 1m candle is loaded for a chart that is open
MT5_TIMEOUT = 90  # every request waits while MT5 downloads old years
CHECK_EVERY = 3600
# MT5 is opened once, just after the app starts. If the app was closed and reopened quickly, the
# old MT5 may still be closing then. After this the user closed it on purpose.
OPEN_WITHIN = 30
OPENING_TAKES = 60  # it starts and logs in, so do not report an error yet
SLOW_REQUEST = 3  # seconds before the app says that MT5 is downloading
NO_NEW_PRICE = timedelta(minutes=15)  # after this a market is shown as not trading

HOUR, DAY = timedelta(hours=1), timedelta(days=1)

# The dollar index by the formula of its owner, ICE: this factor times each rate to its power.
# No broker here has the index itself, only futures that end every three months.
DXY = "DXY"
DXY_FACTOR = 50.14348112
DXY_POWERS = {
    "EURUSD": -0.576,
    "USDJPY": 0.136,
    "GBPUSD": -0.119,
    "USDCAD": 0.091,
    "USDSEK": 0.042,
    "USDCHF": 0.036,
}

# Folders of instruments in MT5, at IC Markets and other brokers. Everything else is "other".
ASSET_CLASSES = {
    "Forex": "fx",
    "Metals": "metal",
    "Indexes": "index",
    "Stock": "stock",
    "ETF": "fund",
    "Metal Futures": "metal",
    "Metals Gram": "metal",
    "Metals 24/7": "metal",
    "Energies": "energy",
    "Indices": "index",
    "Stock CFD's": "stock",
    "Crypto": "crypto",
}

# Sizes that MT5 answers well within its own 60-second limit.
MT5_COUNT = {"1d": 250, "1w": 52}
MT5_SPAN = {
    "1m": DAY,
    "5m": 5 * DAY,
    "15m": 10 * DAY,
    "30m": 20 * DAY,
    "1h": 40 * DAY,
    "4h": 160 * DAY,
    "1d": 250 * DAY,
    "1w": 364 * DAY,
}


Source = Literal["icmarkets", "yahoo"]

# Yahoo's candles for the years before the broker's, in rows of their own such as US100.YAHOO.
OLDER_HISTORY = ".YAHOO"


LOOK_AGAIN = 1.5  # seconds that a price of something outside the watchlist is good for
LOOK_TIMEOUT = 25.0
LOOK_DAYS = 270  # daily candles: a year, and a little more
LOOK_ENDS = 180.0  # seconds after the last look


class SourceStatus(BaseModel):
    state: Literal["connecting", "ok", "downloading", "busy", "closed", "error"]
    message: str


class BrokerStatus(SourceStatus):
    id: Source
    name: str


class Quote(BaseModel):
    symbol: str
    source: Literal["icmarkets", "yahoo", "calculated"]
    bid: float
    ask: float | None
    change_pct: float | None  # today: since the close of the day before
    # The last closes before this week and this month, to measure their changes from.
    week_close: float | None = None
    month_close: float | None = None
    time: datetime
    # live: moving now. delayed: about 10 minutes late. idle: the market is not trading.
    # stale: the source is not connected, so this is the last price it gave.
    state: Literal["live", "delayed", "idle", "stale"] = "live"
    closed: str | None = None  # why it is idle, such as "Closed for Christmas"
    opens_at: datetime | None = None


class Offered(BaseModel):
    """An instrument that can be put in the watchlist."""

    symbol: str  # the source's name for it
    label: str  # the name people know: Yahoo calls Brent BZ=F
    source: Source
    name: str
    asset_class: str
    price_decimals: int
    added_as: str | None = None  # our name for it, if it is in the watchlist
    loaded: int | None = None  # how much of its history is here already, in percent


class Look(NamedTuple):
    """An instrument that somebody looks at without having it in the watchlist. Not stored."""

    time: datetime | None
    bid: float | None
    ask: float | None
    change_pct: float | None
    days: list[Candle]
    minutes: list[Candle]  # of a quarter of an hour


class UnknownSymbol(Exception):
    """No source has this symbol."""


class HistoryStatus(BaseModel):
    done: int
    total: int
    paused: bool
    current: str | None  # what is loading now, such as "GOLD 1d, back to Mar 2014"


class Snapshot(BaseModel):
    brokers: list[BrokerStatus]
    yahoo: SourceStatus
    quotes: list[Quote]
    history: HistoryStatus
    news: int = 0  # goes up when there is news to show
    calendar: int = 0  # and this for the calendar
    bell: int = 0  # the id of the newest alert
    unseen: int = 0  # how many alerts were not looked at yet
    macro: int = 0  # and for the Macro screen
    predictions: int = 0  # and for the Predictions screen
    trading: int = 0  # and for the signals and paper accounts
    work: str = ""  # what goes on in the background, in a few words
    problem: bool = False  # `work` is about something that has stopped


class Mt5Source:
    def __init__(self, link: Mt5Link, clock: ServerClock) -> None:
        self._link = link
        self._clock = clock
        self._count = {tf: MT5_COUNT.get(tf, 1000) for tf in STEPS}

    async def _call(self, action: str, series: Series, *arguments: int) -> list[Candle]:
        try:
            rows = await self._link.call(
                action, series.symbol, series.timeframe, *arguments, timeout=MT5_TIMEOUT
            )
        except Mt5Unavailable as exc:
            if exc.state == "busy":  # ask for less next time
                self._count[series.timeframe] = max(20, self._count[series.timeframe] // 2)
            raise
        return [Candle(server_to_utc(r[0], self._clock), *r[1:]) for r in rows]

    async def older(self, series: Series, before: datetime) -> Older:
        # MT5 also answers "nothing" while it is still downloading, so ask three times.
        for attempt in range(3):
            if attempt:
                await asyncio.sleep(1)
            candles = await self._call(
                "candles_before",
                series,
                utc_to_server(before, self._clock),
                self._count[series.timeframe],
            )
            if candles:
                return Older(candles, min(c.ts for c in candles), complete=False)
        return Older([], before, complete=True)

    async def between(self, series: Series, start: datetime, end: datetime) -> list[Candle]:
        candles: list[Candle] = []
        while start < end:
            stop = min(start + MT5_SPAN[series.timeframe], end)
            candles += await self._call(
                "candles_between",
                series,
                utc_to_server(start, self._clock),
                utc_to_server(stop, self._clock),
            )
            start = stop
        return candles


class YahooSource:
    def __init__(self, yahoo: Yahoo) -> None:
        self._yahoo = yahoo

    async def older(self, series: Series, before: datetime) -> Older:
        limit = oldest(series.timeframe, datetime.now(UTC))
        start = max(limit, before - YAHOO_WINDOW[series.timeframe])
        candles = await self.between(series, start, before)
        return Older(candles, start, complete=start <= limit)

    async def between(self, series: Series, start: datetime, end: datetime) -> list[Candle]:
        start = max(start, oldest(series.timeframe, datetime.now(UTC)))
        candles: list[Candle] = []
        while start < end:
            stop = min(start + YAHOO_WINDOW[series.timeframe], end)
            candles += await self._yahoo.candles(series.symbol, series.timeframe, start, stop)
            start = stop
        return candles


class Loader:
    """Decides what one source does next. Each call to `step` makes at most a few requests."""

    def __init__(
        self,
        source: Mt5Source | YahooSource,
        series: list[Series],
        *,
        spans: dict[str, timedelta],
        overlap: Callable[[str], timedelta],
        refresh: Callable[[str], timedelta],
        on_screen: timedelta | None = None,
    ) -> None:
        self._source = source
        self._spans = spans
        self._overlap = overlap
        self._refresh = refresh
        self._on_screen = on_screen  # a faster refresh of 1m candles
        self.series = series
        self.started: set[Series] = set()  # the newest candles are stored
        self.complete: set[Series] = set()  # and so are all older ones
        self.focus: set[str] = set()  # the instruments on screen, which go first
        self.current: str | None = None
        self._refresh_at = dict.fromkeys(series, 0.0)
        self._retry_at = dict.fromkeys(series, 0.0)
        self._check_at = dict.fromkeys(series, 0.0)
        self._asking: set[Series] = set()  # gaps found, and now being requested again
        self._reopened: set[Series] = set()

    async def restore(self, db: asyncpg.Pool) -> None:
        await self._restore(db, self.series)

    async def _restore(self, db: asyncpg.Pool, series: list[Series]) -> None:
        for s in series:
            done = await history.progress(db, s)
            if done.next_before:
                self.started.add(s)
            if done.complete:
                self.complete.add(s)

    def look_at(self, names: set[str]) -> None:
        for s in self.series:
            if self._on_screen and s.timeframe == "1m" and s.name in names - self.focus:
                self._refresh_at[s] = 0.0
        self.focus = names

    async def add(self, db: asyncpg.Pool, series: list[Series]) -> None:
        await self._restore(db, series)
        for s in series:
            self._refresh_at[s] = self._retry_at[s] = self._check_at[s] = 0.0
        self.series = self.series + series

    def remove(self, name: str) -> None:
        removed = {s for s in self.series if s.name == name}
        self.series = [s for s in self.series if s not in removed]
        self.started -= removed
        self.complete -= removed
        self._asking -= removed

    def _next_to_load(self, usable: list[Series]) -> Series | None:
        """The newest candles of every series come before the older ones of any."""
        return min(
            (s for s in usable if s not in self.complete),
            key=lambda s: (s in self.started, s.name not in self.focus),
            default=None,
        )

    async def step(self, db: asyncpg.Pool, *, paused: bool) -> bool:
        """Returns False when there is nothing to do now."""
        now = time.monotonic()
        work: tuple[Series, Callable[[asyncpg.Pool, Series], Awaitable[None]]] | None = None
        usable = [s for s in self.series if self._retry_at[s] <= now]
        if due := next((s for s in usable if self._refresh_at[s] <= now), None):
            work = due, self._load_newer
        elif (loading := self._next_to_load(usable)) and loading not in self.started:
            work = loading, self._load_older
        elif not paused:
            if asking := next((s for s in usable if s in self._asking), None):
                work = asking, self._ask_again
            elif loading:
                work = loading, self._load_older
            elif check := next((s for s in usable if self._check_at[s] <= now), None):
                work = check, self._check
        if work is None:
            self.current = None
            return False
        series, action = work
        try:
            await action(db, series)
        except (Mt5RequestFailed, YahooRefused) as exc:
            log.warning("%s %s: request failed (%s)", series.name, series.timeframe, exc)
            self._retry_at[series] = time.monotonic() + 60
        return True

    async def _load_newer(self, db: asyncpg.Pool, s: Series) -> None:
        await history.load_newer(
            db, s, self._source, overlap=self._overlap(s.timeframe), span=self._spans[s.timeframe]
        )
        # Just after the next candle starts, so that the finished one is stored soon.
        every = self._refresh(s.timeframe).total_seconds()
        if self._on_screen and s.timeframe == "1m" and s.name in self.focus:
            every = self._on_screen.total_seconds()
        self._refresh_at[s] = time.monotonic() + every - time.time() % every + 1

    async def _load_older(self, db: asyncpg.Pool, s: Series) -> None:
        before = (await history.progress(db, s)).next_before
        self.current = f"{s.name} {s.timeframe}" + (f", back to {before:%b %Y}" if before else "")
        more = await history.load_older(db, s, self._source)
        self.started.add(s)
        if not more:
            log.info("%s %s: history complete", s.name, s.timeframe)
            self.complete.add(s)
            await self._check(db, s)
            await _refresh_aggregates(db, s.timeframe)

    async def _check(self, db: asyncpg.Pool, s: Series) -> None:
        if s not in self._reopened:  # once each time the app runs
            self._reopened.add(s)
            await history.reopen_missing(db, s)
        await history.find_gaps(db, s)
        self._asking.add(s)
        self._check_at[s] = time.monotonic() + CHECK_EVERY

    async def _ask_again(self, db: asyncpg.Pool, s: Series) -> None:
        self.current = f"{s.name} {s.timeframe}, checking gaps"
        if not await history.ask_again(db, s, self._source, span=self._spans[s.timeframe]):
            await history.find_gaps(db, s)
            self._asking.discard(s)


async def _refresh_aggregates(db: asyncpg.Pool, timeframe: str) -> None:
    """Have the database rebuild its own timeframes now instead of within 30 minutes."""
    if timeframe in ("1m", "1d"):
        await db.execute(
            "SELECT (alter_job(job_id, next_start => now())).job_id"
            " FROM timescaledb_information.jobs"
            " WHERE proc_name = 'policy_refresh_continuous_aggregate'"
            " AND (hypertable_name = 'candles_1mo') = $1",
            timeframe == "1d",
        )


def _broker_symbol(source: Source, name: str, description: str, path: str, digits: int) -> Offered:
    folders = path.split("\\")[:-1]
    known = (ASSET_CLASSES[f] for f in reversed(folders) if f in ASSET_CLASSES)
    return Offered(
        symbol=name,
        label=name,
        source=source,
        name=description or name,
        asset_class=next(known, "other"),
        price_decimals=digits,
    )


class Broker:
    """One copy of MT5, logged in to one broker."""

    def __init__(
        self, id: Source, name: str, clock: ServerClock, link: Mt5Link, program: Mt5Program | None
    ) -> None:
        self.id: Source = id
        self.name = name
        self.clock = clock
        self.quote_link, self.history_link = link, link.another()
        self.look_link = link.another()  # only connected while somebody looks at something else
        self.trade_link = link.another()  # for trading.py
        self.program = program
        self.status = SourceStatus(state="connecting", message="Connecting.")
        self.unselected: set[str] = set()  # not yet in MT5's Market Watch
        self.open_until = self.opening_until = 0.0
        self.request_started: float | None = None
        self.ended = False

    def snapshot(self) -> BrokerStatus:
        status, started = self.status, self.request_started
        if status.state == "ok" and started and time.monotonic() - started > SLOW_REQUEST:
            status = SourceStatus(
                state="downloading",
                message="Downloading old history. Live prices pause for up to a minute.",
            )
        return BrokerStatus(id=self.id, name=self.name, **status.model_dump())

    def give_up(self) -> None:
        """The app is ending: MT5 is not opened or connected any more."""
        self.ended, self.open_until = True, 0.0
        for link in (self.quote_link, self.history_link, self.look_link, self.trade_link):
            link.ended = True

    async def stop(self) -> None:
        await self.quote_link.stop()
        await self.history_link.stop()
        await self.look_link.stop()
        await self.trade_link.stop()


class Prices:
    def __init__(
        self,
        database: Database,
        brokers: list[Broker],
        yahoo: Yahoo,
        laptop: Laptop | None = None,
    ) -> None:
        """New instruments come from the first broker."""
        self._laptop = laptop or Laptop()
        self._database = database
        self._brokers = {b.id: b for b in brokers}
        self._main = brokers[0]
        self._yahoo = yahoo
        self._yahoo_status = SourceStatus(state="connecting", message="Asking Yahoo Finance.")
        self._quotes: dict[str, Quote] = {}
        self._order: list[str] = []
        self._closes: dict[str, list[tuple[date, float]]] = {}  # of the last weeks, oldest first
        self._classes: dict[str, str] = {}
        self._hours: dict[str, hours.Hours] = {}  # when each instrument usually trades
        self._hours_at = 0.0
        self._closed: dict[str, hours.Closure] = {}
        # A source's name to ours, for what is in the watchlist.
        self._names: dict[Source, dict[str, str]] = {id: {} for id in (*self._brokers, "yahoo")}
        # What the database knows: our name first, then others, such as US100 and NAS100 for USTEC.
        # Also after it was removed from the watchlist.
        self._known: dict[tuple[Source, str], list[str]] = {}
        self._offered: list[Offered] = []
        self._can_search = False
        self._focus: dict[object, str] = {}  # each open window and its instrument
        self._loaders: dict[Source, Loader] = {}
        self._adding = asyncio.Lock()
        self._looking = asyncio.Lock()
        self._looks: dict[str, tuple[float, Look]] = {}  # when each was asked for, and the answer
        self._looked_at = 0.0
        self._put_there: set[str] = set()  # in MT5's Market Watch, to look at them
        self.paused = False
        self.low_space = False
        self.first: str | None = None  # the instrument that the user wants to be loaded first
        self.version = 0  # goes up with every new price from a broker

    # ------------------------------------------------------------ what the app sees
    def snapshot(self) -> Snapshot:
        now = datetime.now(UTC)
        brokers = [b.snapshot() for b in self._brokers.values()]
        states = {b.id: b.state for b in brokers} | {"yahoo": self._yahoo_status.state}
        states["calculated"] = states[self._main.id]
        quotes = []
        for symbol in self._order:
            if (quote := self._quotes.get(symbol)) is None:
                continue
            delay = timedelta(minutes=15) if quote.source == "yahoo" else timedelta()
            if states[quote.source] not in ("ok", "downloading"):
                state = "stale"
            elif now - quote.time > NO_NEW_PRICE + delay:
                state = "idle"
            else:
                state = "delayed" if quote.source == "yahoo" else "live"
            closed, opens_at = (
                self._closed.get(symbol, (None, None)) if state == "idle" else (None, None)
            )
            more = {"state": state, "closed": closed, "opens_at": opens_at}
            quotes.append(quote.model_copy(update=more | self._changes(quote)))
        return Snapshot(
            brokers=brokers,
            yahoo=self._yahoo_status,
            quotes=quotes,
            history=HistoryStatus(
                done=sum(len(x.complete) for x in self._loaders.values()),
                total=sum(len(x.series) for x in self._loaders.values()),
                paused=self.paused,
                current=None
                if self.paused
                else next((x.current for x in self._loaders.values() if x.current), None),
            ),
        )

    def _changes(self, quote: Quote) -> dict[str, float | None]:
        closes = self._closes.get(quote.symbol, [])
        today = self._trading_day(quote.time)

        def close_before(day: date) -> float | None:
            i = bisect_left(closes, (day,))
            # An older one means that the candles in between are not loaded yet.
            return closes[i - 1][1] if i and (day - closes[i - 1][0]).days <= 7 else None

        found: dict[str, float | None] = {
            "week_close": close_before(today - timedelta(days=today.weekday())),
            "month_close": close_before(today.replace(day=1)),
        }
        if quote.source == "yahoo" and (yesterday := close_before(today)):
            found["change_pct"] = (quote.bid / yesterday - 1) * 100
        return found

    def _trading_day(self, ts: datetime) -> date:
        """The broker's day, which starts at 17:00 in New York."""
        return datetime.fromtimestamp(utc_to_server(ts, self._main.clock), UTC).date()

    # ------------------------------------------------------------ the loops
    async def run(self) -> None:
        """Run until cancelled."""
        try:
            await self._wait_for_instruments()
            async with asyncio.TaskGroup() as group:
                for broker in self._brokers.values():
                    broker.open_until = time.monotonic() + OPEN_WITHIN
                    group.create_task(self._forever(self._quotes_loop, broker))
                    group.create_task(self._forever(self._history_loop, broker))
                group.create_task(self._forever(self._yahoo_loop))
                group.create_task(self._forever(self._closes_loop))
                group.create_task(self._forever(self._forget_loop))
        finally:
            for broker in self._brokers.values():
                await broker.stop()
            await self._yahoo.close()

    async def _forever(self, loop: Callable[..., Awaitable[None]], *arguments: Broker) -> None:
        while True:
            try:
                await loop(*arguments)
            except DatabaseUnavailable, asyncpg.PostgresError, asyncpg.InterfaceError, OSError:
                await asyncio.sleep(2)  # the database supervisor reports and repairs this
            except Exception:
                log.exception("price loop failed")
                await asyncio.sleep(5)

    async def _closes_loop(self) -> None:
        while True:
            await self._read_closes()
            await self._look_at_hours()
            with contextlib.suppress(OSError):  # the helper on Windows may not answer
                free = await asyncio.to_thread(self._laptop.disk_free)
                self.low_space = free < KEEP_FREE
            await asyncio.sleep(CLOSES_SECONDS)

    async def _look_at_hours(self) -> None:
        """Why each instrument without a new price is closed, and until when."""
        now = datetime.now(UTC)
        new = any(s not in self._hours for s in self._order)
        # A new instrument has no candles at first, so it is looked at again soon.
        if time.monotonic() >= self._hours_at - (HOURS_SECONDS - 300 if new else 0):
            self._hours = await hours.learn(self._database.pool)
            self._hours_at = time.monotonic() + HOURS_SECONDS
        found = {}
        for symbol, quote in self._quotes.items():
            if now - quote.time > NO_NEW_PRICE:
                usual = self._hours.get(symbol, frozenset())
                kind = self._classes.get(symbol, "other")
                if closure := hours.why_closed(now, quote.time, usual, kind):
                    found[symbol] = closure
        self._closed = found

    async def _read_closes(self) -> None:
        rows = await self._database.pool.fetch(
            "SELECT i.symbol, c.ts, c.bid_close FROM candles c"
            " JOIN instruments i ON i.id = c.instrument_id"
            " WHERE i.in_watchlist AND c.timeframe = '1d' AND c.ts > now() - interval '45 days'"
            " ORDER BY c.ts"
        )
        closes: dict[str, list[tuple[date, float]]] = {}
        for symbol, ts, close in rows:
            closes.setdefault(symbol, []).append((self._trading_day(ts), close))
        self._closes = closes

    async def _wait_for_instruments(self) -> None:
        while True:
            try:
                db = self._database.pool
                rows = await db.fetch("SELECT * FROM instruments ORDER BY sort_order, id")
                self.paused = (await load_settings(db)).history_paused
                break
            except DatabaseUnavailable, asyncpg.PostgresError, asyncpg.InterfaceError, OSError:
                await asyncio.sleep(0.5)
        rows = [r for r in rows if r["feed"] in self._names]
        for r in rows:
            self._known[r["feed"], _source_symbol(r)] = [r["symbol"], *r["aliases"]]
        # The main broker sends its own list. This is what only the other sources have.
        self._offered = [
            Offered(
                symbol=_source_symbol(r),
                label=r["symbol"],
                source=r["feed"],
                name=r["name"],
                asset_class=r["asset_class"],
                price_decimals=r["price_decimals"],
            )
            for r in rows
            if r["feed"] != self._main.id and not r["symbol"].endswith(OLDER_HISTORY)
        ]

        found: list[Series] = []
        for r in rows:
            if r["in_watchlist"]:
                found += self._follow(r) + await self._older_history(r["symbol"])
        # Short timeframes first: they are quick, and they are needed first.
        found.sort(key=lambda s: list(STEPS).index(s.timeframe))

        def series(source: Source) -> list[Series]:
            return [s for s in found if s.source == source]

        self._loaders = {
            b.id: Loader(
                Mt5Source(b.history_link, b.clock),
                series(b.id),
                spans=MT5_SPAN,
                overlap=lambda tf: 3 * STEPS[tf],
                refresh=lambda tf: min(STEPS[tf], HOUR),
                on_screen=timedelta(seconds=ON_SCREEN_SECONDS),
            )
            for b in self._brokers.values()
        }
        self._loaders["yahoo"] = Loader(
            YahooSource(self._yahoo),
            series("yahoo"),
            spans=YAHOO_WINDOW,
            overlap=lambda tf: max(DAY, 2 * STEPS[tf]),
            refresh=lambda tf: max(5 * STEPS["1m"], min(STEPS[tf], HOUR)),
        )
        self._look()

    def _follow(self, row: asyncpg.Record) -> list[Series]:
        """Show this instrument's prices from now on. Returns the history to load for it."""
        source, symbol = row["feed"], _source_symbol(row)
        self._names[source][symbol] = row["symbol"]
        self._classes[row["symbol"]] = row["asset_class"]
        self._order.append(row["symbol"])
        if broker := self._brokers.get(source):
            broker.unselected.add(symbol)
        return [
            Series(
                row["id"],
                symbol,
                row["symbol"],
                timeframe,
                source,
                # Old currency history, which is made from daily prices, skips bank holidays too.
                row["is_reference"] or (row["asset_class"] == "fx" and timeframe in ("4h", "1d")),
            )
            for timeframe in STEPS
        ]

    async def _older_history(self, name: str) -> list[Series]:
        """What is still to load, once, from Yahoo. Its shorter candles do not go back enough."""
        rows = await self._database.pool.fetch(
            "SELECT i.*, t.timeframe FROM instruments i, unnest($2::text[]) AS t (timeframe)"
            " WHERE i.symbol = $1 AND NOT i.in_watchlist AND NOT EXISTS (SELECT FROM history h"
            "  WHERE h.instrument_id = i.id AND h.timeframe = t.timeframe AND h.complete)",
            name + OLDER_HISTORY,
            ["1d", "1w"],
        )
        return [
            Series(
                r["id"],
                r["yfinance_symbol"],
                r["symbol"],
                r["timeframe"],
                "yahoo",
                r["asset_class"] == "fx" and r["timeframe"] == "1d",
            )
            for r in rows
        ]

    # ------------------------------------------------------------ the watchlist
    def focus(self, window: object, name: str | None) -> None:
        """Tell which instrument a window shows, or None when it is closed."""
        if name is None:
            self._focus.pop(window, None)
        else:
            self._focus[window] = name
        self._look()

    def load_first(self, name: str) -> bool:
        """Its candles, news and ratings go before those of the others, until the app is closed."""
        if name not in self._order:
            return False
        self.first = name
        self._look()
        return True

    @property
    def _only_newest(self) -> bool:
        """Older candles are not loaded now."""
        return self.paused or self.low_space

    @property
    def unseen(self) -> bool:
        """No window is on screen."""
        return all(name == HIDDEN for name in self._focus.values())

    def _look(self) -> None:
        for loader in self._loaders.values():
            loader.look_at({*self._focus.values(), *([self.first] if self.first else [])})

    def search(self, text: str, limit: int = 50) -> list[Offered]:
        """The instruments that match, best first."""
        text = text.strip().casefold()

        def rank(s: Offered) -> tuple[int, int, str] | None:
            symbol, name = s.label.casefold(), s.name.casefold()
            ours = [x.casefold() for x in self._known.get((s.source, s.symbol), [])]
            if text in ours:
                return 0, 0, symbol  # GOLD is the metal before it is the share
            if found := [x for x in (symbol, *ours) if text in x]:
                best = min(found, key=lambda x: (not x.startswith(text), len(x)))
                return 1 if best.startswith(text) else 2, len(best), symbol
            if text in name:
                return 3 if f" {text}" in f" {name}" else 4, len(name), symbol
            return None

        def added_as(s: Offered) -> str | None:
            name = self._known.get((s.source, s.symbol), [None])[0]
            return name if name in self._order else None

        ranked = [(r, s) for s in self._offered if (r := rank(s))]
        ranked.sort(key=lambda x: x[0])
        return [s.model_copy(update={"added_as": added_as(s)}) for _, s in ranked[:limit]]

    @property
    def offered(self) -> list[Offered]:
        """What the main broker has. Empty until it has been connected once."""
        return [s for s in self._offered if s.source == self._main.id]

    @property
    def can_search(self) -> bool:
        """False until the main broker has been connected once."""
        return self._can_search

    async def add(self, symbol: str, source: Source) -> str:
        """Put an instrument that `search` found in the watchlist. Returns our name for it."""
        async with self._adding:  # a double click asks twice
            return await self._add(symbol, source)

    async def _add(self, symbol: str, source: Source) -> str:
        new = next((s for s in self._offered if (s.symbol, s.source) == (symbol, source)), None)
        if new is None:
            raise UnknownSymbol
        db = self._database.pool
        if source != "yahoo":
            # Some shares have a name that is already ours, such as GOLD for Barrick Gold.
            await db.execute(
                "INSERT INTO instruments (symbol, name, asset_class, price_decimals,"
                " broker_symbol, feed, sort_order) SELECT CASE WHEN EXISTS (SELECT FROM instruments"
                "  WHERE symbol = $1 OR $1 = ANY(aliases)) THEN $1 || '.' || upper($3)"
                "  ELSE $1 END, $2, $3, $4, $1, $5, (SELECT max(sort_order) + 1 FROM instruments)"
                " ON CONFLICT (feed, broker_symbol) DO NOTHING",
                symbol,
                new.name,
                new.asset_class,
                new.price_decimals,
                source,
            )
        row = await db.fetchrow(
            "UPDATE instruments SET in_watchlist = true WHERE feed = $2 AND"
            " CASE feed WHEN 'yahoo' THEN yfinance_symbol ELSE broker_symbol END = $1"
            " RETURNING *",
            symbol,
            source,
        )
        if row["symbol"] in self._order:
            return row["symbol"]
        self._known.setdefault((source, symbol), [row["symbol"], *row["aliases"]])
        await self._loaders[source].add(db, self._follow(row))
        await self._loaders["yahoo"].add(db, await self._older_history(row["symbol"]))
        return row["symbol"]

    # ------------------------------------------------------------ what is not in the watchlist
    async def look(self, symbol: str) -> Look:
        """The price and candles of any instrument of the main broker."""
        async with self._looking:  # one question at a time
            self._looked_at = time.monotonic()
            at, old = self._looks.get(symbol, (0.0, None))
            if old and time.monotonic() - at < LOOK_AGAIN:
                return old
            link, clock = self._main.look_link, self._main.clock
            if not link.connected:
                await link.connect()
            seconds, bid, ask, change, added = await link.call("look", symbol, timeout=LOOK_TIMEOUT)
            if added:
                self._put_there.add(symbol)
            now = utc_to_server(datetime.now(UTC), clock) + 24 * 3600

            async def candles(timeframe: str, had: list[Candle], count: int) -> list[Candle]:
                """All at first, and then only what can have changed."""
                for attempt in range(3):  # MT5 says "nothing" while it is downloading
                    if attempt:
                        await asyncio.sleep(1)
                    most = 3 if had else count
                    rows = await link.call(
                        "candles_before", symbol, timeframe, now, most, timeout=LOOK_TIMEOUT
                    )
                    if rows:
                        break
                new = [Candle(server_to_utc(r[0], clock), *r[1:]) for r in rows]
                return [c for c in had if not new or c.ts < new[0].ts] + new

            look = Look(
                server_to_utc(seconds, clock) if seconds else None,
                bid or None,
                ask or None,
                change if seconds else None,
                await candles("1d", old.days if old else [], LOOK_DAYS),
                await candles("15m", old.minutes if old else [], 100),
            )
            self._looks[symbol] = time.monotonic(), look
            return look

    async def days(self, symbol: str, count: int) -> list[tuple[date, Candle]]:
        """The newest daily candles of any instrument of the main broker, without today's."""
        async with self._looking:
            self._looked_at = time.monotonic()
            link, clock = self._main.look_link, self._main.clock
            if not link.connected:
                await link.connect()
            *_, added = await link.call("look", symbol, timeout=LOOK_TIMEOUT)
            try:
                end = utc_to_server(datetime.now(UTC), clock)
                end -= end % (24 * 3600)  # when the broker's day began
                for attempt in range(3):  # MT5 says "nothing" while it is downloading
                    if attempt:
                        await asyncio.sleep(1)
                    rows = await link.call(
                        "candles_before", symbol, "1d", end, count, timeout=LOOK_TIMEOUT
                    )
                    if rows:
                        break
            finally:
                if added and link.connected:
                    await link.call("forget", [symbol], timeout=LOOK_TIMEOUT)
            return [
                (
                    datetime.fromtimestamp(r[0], UTC).date(),
                    Candle(server_to_utc(r[0], clock), *r[1:]),
                )
                for r in rows
            ]

    async def _forget_loop(self) -> None:
        while True:
            await asyncio.sleep(10)
            quiet = time.monotonic() - self._looked_at > LOOK_ENDS
            if quiet and (self._looks or self._main.look_link.connected):
                await self.stop_looking()

    async def stop_looking(self) -> None:
        """Takes out of Market Watch what was only put there to look at it."""
        async with self._looking:
            link = self._main.look_link
            gone = self._put_there - self._names[self._main.id].keys() - DXY_POWERS.keys()
            self._looks.clear()
            self._put_there.clear()
            try:
                if link.connected and gone:
                    await link.call("forget", sorted(gone), timeout=LOOK_TIMEOUT)
            except (Mt5Unavailable, Mt5RequestFailed) as exc:
                log.info("Market Watch was not tidied: %s", exc)
            await link.stop()

    async def remove(self, name: str) -> None:
        """Take an instrument out of the watchlist. Its candles stay in the database."""
        db = self._database.pool
        await db.execute("UPDATE instruments SET in_watchlist = false WHERE symbol = $1", name)
        for source, loader in self._loaders.items():
            loader.remove(name)
            loader.remove(name + OLDER_HISTORY)
            self._names[source] = {k: v for k, v in self._names[source].items() if v != name}
        self._order = [x for x in self._order if x != name]
        self._quotes.pop(name, None)
        if self.first == name:
            self.first = None

    # ------------------------------------------------------------ the brokers
    async def _select(self, broker: Broker) -> None:
        """MT5 only sends prices of symbols in its Market Watch."""
        wanted, broker.unselected = broker.unselected, set()
        try:
            found = await broker.quote_link.call("select", sorted(wanted), timeout=MT5_TIMEOUT)
        except BaseException:
            broker.unselected |= wanted
            raise
        log.info("%s: %d of %d symbols selected", broker.name, len(found), len(wanted))
        await self._database.pool.execute(
            "UPDATE instruments SET symbol_verified_at = now()"
            " WHERE feed = $2 AND broker_symbol = ANY($1) AND symbol_verified_at IS NULL",
            found,
            broker.id,
        )

    async def _quotes_loop(self, broker: Broker) -> None:
        """Only quotes, on their own connection, so that they never wait for our own downloads."""
        link, program = broker.quote_link, broker.program
        while True:
            try:
                if not link.connected:
                    message = await link.connect()
                    broker.unselected |= {s.symbol for s in self._loaders[broker.id].series}
                    if broker is self._main:
                        broker.unselected |= DXY_POWERS.keys()
                    await self._select(broker)
                    if broker is self._main and not self._can_search:
                        rows = await link.call("symbols", timeout=MT5_TIMEOUT)
                        self._offered += [_broker_symbol(broker.id, *r) for r in rows]
                        self._can_search = True
                    broker.status = SourceStatus(state="ok", message=message)
                    log.info("%s connected", broker.name)
                if broker.unselected:
                    await self._select(broker)
                started = time.monotonic()
                await self._read_quotes(broker)
                pause = HIDDEN_SECONDS if self.unseen else MT5_QUOTE_SECONDS
                await asyncio.sleep(max(0, started + pause - time.monotonic()))
            except Mt5RequestFailed as exc:
                log.warning("%s did not give quotes (%s)", broker.name, exc)
                await asyncio.sleep(5)
            except Mt5Unavailable as exc:
                if broker.ended:
                    await asyncio.Event().wait()  # until the app cancels it
                now = time.monotonic()
                if exc.state == "closed" and now < broker.open_until and not program.opened:
                    log.info("opening MetaTrader 5 of %s", broker.name)
                    broker.status = SourceStatus(
                        state="connecting", message="Opening MetaTrader 5."
                    )
                    await asyncio.to_thread(program.open)
                    broker.opening_until = now + OPENING_TAKES
                    continue
                if exc.state != "closed" and now < broker.opening_until:
                    await asyncio.sleep(2)
                    continue
                if str(exc) != broker.status.message:
                    log.warning("%s: %s", broker.name, exc)
                broker.status = SourceStatus(state=exc.state, message=str(exc))
                await asyncio.sleep({"closed": 3, "busy": 30, "error": 10}[exc.state])

    async def _read_quotes(self, broker: Broker) -> None:
        wanted = dict.fromkeys(self._names[broker.id])
        dollar_index = broker is self._main and DXY in self._order
        if dollar_index:
            wanted |= dict.fromkeys(DXY_POWERS)
        rows = await broker.quote_link.call("quotes", list(wanted), timeout=MT5_TIMEOUT)
        quotes = [
            Quote(
                symbol=name,
                source=broker.id,
                bid=bid,
                ask=ask,
                change_pct=change,
                time=server_to_utc(seconds, broker.clock),
            )
            for symbol, seconds, bid, ask, change in rows
            # It may have been removed while MT5 was answering.
            if (name := self._names[broker.id].get(symbol))
        ]
        if dollar_index and (quote := _dollar_index(rows, broker.clock)) and DXY in self._order:
            quotes.append(quote)
        for quote in quotes:
            if quote != self._quotes.get(quote.symbol):
                self._quotes[quote.symbol] = quote
                self.version += 1

    async def _history_loop(self, broker: Broker) -> None:
        loader = self._loaders[broker.id]
        await loader.restore(self._database.pool)
        while True:
            if broker.status.state != "ok" or broker.unselected:
                loader.current = None
                await asyncio.sleep(0.1)
                continue
            try:
                if not broker.history_link.connected:
                    await broker.history_link.connect()
                broker.request_started = time.monotonic()
                try:
                    worked = await loader.step(self._database.pool, paused=self._only_newest)
                finally:
                    broker.request_started = None
                if not worked:
                    await asyncio.sleep(0.5)
            except Mt5Unavailable as exc:
                if broker.ended:
                    await asyncio.Event().wait()
                log.warning("%s, history: %s", broker.name, exc)
                loader.current = None
                await asyncio.sleep({"closed": 3, "busy": 30, "error": 10}[exc.state])

    # ------------------------------------------------------------ Yahoo Finance
    def _dollar_index_is_live(self) -> bool:
        quote = self._quotes.get(DXY)
        return bool(quote) and quote.source == "calculated" and self._main.status.state == "ok"

    async def _yahoo_loop(self) -> None:
        loader = self._loaders["yahoo"]
        await loader.restore(self._database.pool)
        next_quotes = 0.0
        while True:
            try:
                if time.monotonic() >= next_quotes:
                    for symbol, name in list(self._names["yahoo"].items()):
                        if name == DXY and self._dollar_index_is_live():
                            continue
                        q = await self._yahoo.quote(symbol)
                        if symbol not in self._names["yahoo"]:
                            continue
                        self._quotes[name] = Quote(
                            symbol=name,
                            source="yahoo",
                            bid=q.price,
                            ask=None,
                            change_pct=None,  # see _changes
                            time=q.ts,
                        )
                    self._yahoo_status = SourceStatus(
                        state="ok", message="Yahoo Finance, about 10 minutes late."
                    )
                    next_quotes = time.monotonic() + YAHOO_QUOTE_SECONDS
                await loader.step(self._database.pool, paused=self._only_newest)
                await asyncio.sleep(1)  # a polite pace: at most about one request per second
            except YahooRefused as exc:
                log.warning("Yahoo gave no quote for %s", exc)
                await asyncio.sleep(YAHOO_QUOTE_SECONDS)
            except YahooUnavailable as exc:
                if str(exc) != self._yahoo_status.message:
                    log.warning("%s", exc)
                self._yahoo_status = SourceStatus(state="error", message=str(exc))
                await asyncio.sleep(600 if exc.limited else 30)


def _source_symbol(row: asyncpg.Record) -> str:
    return row["yfinance_symbol"] if row["feed"] == "yahoo" else row["broker_symbol"]


def _dollar_index(rows: list[list], clock: ServerClock) -> Quote | None:
    """The index from live currency quotes, or None when one of the six is missing."""
    found = {symbol: rest for symbol, *rest in rows if symbol in DXY_POWERS}
    if len(found) < len(DXY_POWERS) or not all(bid and ask for _, bid, ask, _ in found.values()):
        return None

    def index(rates: dict[str, float]) -> float:
        return DXY_FACTOR * math.prod(rates[s] ** power for s, power in DXY_POWERS.items())

    now = index({s: (bid + ask) / 2 for s, (_, bid, ask, _) in found.items()})
    # MT5 gives each change since yesterday's close, for the bid price.
    today = index({s: bid for s, (_, bid, _, _) in found.items()})
    yesterday = index({s: bid / (1 + change / 100) for s, (_, bid, _, change) in found.items()})
    return Quote(
        symbol=DXY,
        source="calculated",
        bid=round(now, 3),
        ask=None,
        change_pct=round((today / yesterday - 1) * 100, 4),
        time=server_to_utc(max(seconds for seconds, *_ in found.values()), clock),
    )
