"""Links each news item to the instruments of the broker, whether they are in the watchlist or not.

Only rules, no model. The broker has more than 9,000 instruments, so an item is compared only with
those of which it has the first word of a name. That takes a few milliseconds instead of seconds.
Here only the headline counts: a wrong symbol is worse than a missing one.
"""

import asyncio
import re
from collections import defaultdict
from collections.abc import Callable, Iterable
from datetime import UTC, datetime, timedelta
from typing import NamedTuple, Protocol

import asyncpg
from pydantic import BaseModel

from . import news_names, news_tags, stories
from .database import Database, DatabaseUnavailable
from .news import News
from .news_names import AMERICAN
from .news_tags import WEIGHTS, Known

SECONDS = 2.0
AT_ONCE = 100  # items
MOST = 6  # instruments of one item
SAME_STORY = timedelta(hours=24)  # between two websites that tell it
WORD = re.compile(r"\w+")
# The one that people trade, of all that follow the same market.
BEST = {
    "GOLD": "XAUUSD", "SILVER": "XAGUSD", "BRENT": "XBRUSD", "WTI": "XTIUSD", "XNGUSD": "XNGUSD",
    "US100": "USTEC", "US500": "US500", "US30": "US30", "DXY": "DXY", "US10Y": "UST10Y",
}  # fmt: skip
MONTHS = "FGHJKMNQUVXZ"  # the letters of futures
OLD = {"MVRS.NAS"}  # Meta is META since 2022, and the broker still has the older name too


class Offer(Protocol):
    @property
    def symbol(self) -> str: ...
    @property
    def name(self) -> str: ...
    @property
    def asset_class(self) -> str: ...


class Market(NamedTuple):
    """One thing to trade, which the broker can have under several names."""

    best: Known
    kind: str
    same: list[str]
    group: list[Known]  # each with the names that the broker gives it


def _group(i: Known) -> tuple:
    if i.rules in WEIGHTS:
        return ("rules", i.rules)
    if i.currencies:
        return ("fx", *i.currencies)
    n = i.names
    if i.asset_class in ("stock", "fund"):
        return ("share", *(sorted({w.casefold() for w in (*n.words, *n.doubtful)}) or [n.ticker]))
    return (i.asset_class, news_names.root(i.symbol))


def _order(i: Known) -> tuple:
    """The best known one first: from America, without longer hours, and the newest future."""
    exchange = i.symbol.partition(".")[2]
    longer = exchange.endswith("-24") or "24_7" in i.symbol
    place = AMERICAN.index(e) if (e := exchange.removesuffix("-24")) in AMERICAN else len(AMERICAN)
    future = re.search(rf"_([{MONTHS}])(\d+)", i.symbol)
    month = (-int(future[2]), -MONTHS.index(future[1])) if future else (0, 0)
    return (
        news_names.root(i.symbol) != BEST.get(i.rules),
        i.symbol in OLD,
        place,
        longer,
        month,
        i.symbol,
    )


def _join(groups: dict[tuple, list[Known]]) -> None:
    """The broker calls TSLA.NAS "Tesla Inc" and TSLA.NAS-24 "Tesla Motors"."""
    of: dict[str, tuple] = {}
    for key in [k for k in groups if k[0] == "share"]:
        for symbol in {i.symbol.removesuffix("-24") for i in groups[key]}:
            other = of.setdefault(symbol, key)
            if other != key and key in groups and other in groups:
                groups[other] += groups.pop(key)
                of |= {i.symbol.removesuffix("-24"): other for i in groups[other]}


class Index:
    def __init__(self, offers: Iterable[Offer]) -> None:
        groups: dict[tuple, list[Known]] = defaultdict(list)
        for n, o in enumerate(offers):
            i = Known(n, o.symbol, o.name, o.asset_class)
            groups[_group(i)].append(i)
        _join(groups)
        self._by_word: dict[str, list[Market]] = defaultdict(list)
        self._always: list[Market] = []  # these are found by topics
        for key, group in groups.items():
            group.sort(key=_order)
            best = group[0]
            own = [best.rules] if key[0] == "rules" else []  # our name for it, such as DXY
            # Bonds are "other" at the broker, and only our own one is a rate.
            market = Market(best, best.asset_class, [*own, *(i.symbol for i in group)], group)
            if key[0] in ("rules", "fx"):
                if best.asset_class not in ("stock", "fund"):
                    self._always.append(market)
                continue
            words = [
                w
                for i in group
                for w in (*i.names.words, *i.names.exact, *i.names.doubtful, i.names.ticker)
            ]
            for first in {found[0].casefold() for w in words if (found := WORD.findall(w))}:
                self._by_word[first].append(market)

    def find(self, title: str, *, crypto: bool) -> list[Market]:
        """What the headline is about, in the order in which it says it."""
        return [m for _, m in self.spans(title, crypto=crypto)[:MOST]]

    def spans(self, title: str, *, crypto: bool) -> list[tuple[tuple[int, int], Market]]:
        """The same, with the place of each name, from and to."""
        topics = news_tags.headline_topics(title)
        found = [
            (span, m)
            for m in self._always
            if (span := news_tags.in_headline(m.best, title, topics, crypto)) is not None
        ]
        taken = {span[0] for span, _ in found}
        words = {w.casefold() for w in WORD.findall(title)}
        some = {m.best.symbol: m for w in words for m in self._by_word.get(w, ())}
        named = []
        for m in some.values():
            spans = [news_tags.in_headline(i, title, topics, crypto) for i in m.group]
            if spans := [s for s in spans if s is not None]:
                named.append((min(spans, key=lambda s: (s[0], -s[1])), m))
        # "Archer Aviation" is not also Archer Ltd, and "WTI" is the oil and not W&T Offshore.
        for span, m in sorted(named, key=lambda x: (x[0][0], -x[0][1], _order(x[1].best))):
            if span[0] not in taken:
                taken.add(span[0])
                found.append((span, m))
        found.sort(key=lambda x: (x[0][0], x[1].best.symbol))
        return found


class _Told(NamedTuple):
    id: int
    at: datetime
    words: set[str]
    about: frozenset[str]


class Linker:
    """Works through the items that were not compared yet, also those from before an update."""

    def __init__(
        self, database: Database, collector: News, offers: Callable[[], list[Offer]]
    ) -> None:
        self._database = database
        self._collector = collector
        self._offers = offers
        self._index: Index | None = None
        self._size = 0  # of the broker's list, from which the index was made
        self._told: list[_Told] | None = None  # the stories of the last days

    @property
    def index(self) -> Index | None:
        """None until the broker's list is there."""
        return self._index

    async def run(self) -> None:
        """Run until cancelled."""
        while True:
            done = 0
            try:
                done = await self.work()
            except DatabaseUnavailable, asyncpg.PostgresError, asyncpg.InterfaceError, OSError:
                self._told = None  # what was not saved is read again
            await asyncio.sleep(0.1 if done == AT_ONCE else SECONDS)

    async def work(self) -> int:
        """Returns how many items were compared."""
        offers = self._offers()  # empty until the broker has been connected once
        if not offers:
            return 0
        if len(offers) != self._size:
            self._index, self._size = await asyncio.to_thread(Index, offers), len(offers)
        db = self._database.pool
        rows = await db.fetch(
            "SELECT id, title, crypto, published_at FROM news WHERE linked_at IS NULL"
            " ORDER BY id LIMIT $1",
            AT_ONCE,
        )
        if not rows:
            return 0
        told = await self._stories(min(r["published_at"] for r in rows))
        found: list[tuple[int, list[Market], int | None]] = []
        for row in rows:
            junk = news_tags.is_junk(row["title"])
            markets = [] if junk else self._index.find(row["title"], crypto=row["crypto"])
            about = frozenset([m.best.symbol for m in markets] + ["crypto"] * row["crypto"])
            words = stories.words(row["title"])
            first = next(
                (
                    t.id
                    for t in told
                    if abs(t.at - row["published_at"]) <= SAME_STORY
                    and t.about == about
                    and stories.alike_words(t.words, words)
                ),
                None,
            )
            found.append((row["id"], markets, first))
            if first is None:
                told.append(_Told(row["id"], row["published_at"], words, about))
            await asyncio.sleep(0)  # prices go on meanwhile
        async with db.acquire() as connection, connection.transaction():
            await _save(connection, found)
        self._collector.version += 1
        return len(rows)

    async def _stories(self, oldest: datetime) -> list[_Told]:
        """The first item of each story that one of the new items may tell again."""
        since = min(oldest, datetime.now(UTC)) - SAME_STORY
        if self._told is not None and self._since <= since:
            self._told = [t for t in self._told if t.at >= since]
            self._since = since
            return self._told
        rows = await self._database.pool.fetch(
            "SELECT id, published_at, title, crypto,"
            " ARRAY(SELECT symbol FROM news_links WHERE news_id = n.id) AS symbols FROM news n"
            " WHERE linked_at IS NOT NULL AND story IS NULL AND published_at >= $1 ORDER BY id",
            since,
        )
        self._told, self._since = [], since
        for r in rows:
            about = frozenset([*r["symbols"], *(["crypto"] if r["crypto"] else [])])
            self._told.append(_Told(r["id"], r["published_at"], stories.words(r["title"]), about))
            if len(self._told) % 200 == 0:
                await asyncio.sleep(0)
        return self._told


async def _save(db: asyncpg.Connection, found: list[tuple[int, list[Market], int | None]]) -> None:
    """Together, because each question to the database waits for the other tasks."""
    markets = {m.best.symbol: m for _, about, _ in found for m in about}
    await db.executemany(
        "INSERT INTO news_symbols (symbol, name, asset_class, same) VALUES ($1, $2, $3, $4)"
        " ON CONFLICT (symbol) DO UPDATE SET name = excluded.name,"
        " asset_class = excluded.asset_class, same = excluded.same"
        " WHERE news_symbols.same <> excluded.same OR news_symbols.name <> excluded.name",
        [(m.best.symbol, m.best.name, m.kind, m.same) for m in markets.values()],
    )
    ids = [news_id for news_id, _, _ in found]
    await db.execute("DELETE FROM news_links WHERE news_id = ANY($1::bigint[])", ids)
    await db.executemany(
        "INSERT INTO news_links (news_id, symbol, place) VALUES ($1, $2, $3)",
        [(news_id, m.best.symbol, n) for news_id, about, _ in found for n, m in enumerate(about)],
    )
    await db.executemany(
        "UPDATE news SET linked_at = now(), story = $2 WHERE id = $1",
        [(news_id, story) for news_id, _, story in found],
    )


# ---------------------------------------------------------------- most talked about
class Talked(BaseModel):
    symbol: str
    name: str
    asset_class: str
    today: int  # stories of the last 24 hours
    usual: float  # on one of the days before
    mood: float | None  # of these stories, from -1 to +1


BACK = timedelta(days=14)
FEWEST = 4  # stories, or it is no talk
TIMES = 2.0  # as many as usual
LISTED = 8


async def most_talked(db: asyncpg.Pool) -> list[Talked]:
    """Instruments outside the watchlist with much more news than usual."""
    rows = await db.fetch(
        "WITH days AS (SELECT greatest(1, least(extract(epoch FROM $1::interval) / 86400,"
        "   extract(epoch FROM now() - min(published_at)) / 86400) - 1) AS n FROM news),"
        " counted AS (SELECT l.symbol,"
        "   count(*) FILTER (WHERE n.published_at > now() - interval '1 day')::int AS today,"
        "   count(*) FILTER (WHERE n.published_at <= now() - interval '1 day')"
        "     / (SELECT n FROM days) AS usual,"
        "   avg(n.sentiment) FILTER (WHERE n.published_at > now() - interval '1 day') AS mood"
        "   FROM news n JOIN news_links l ON l.news_id = n.id"
        "   WHERE n.story IS NULL AND n.published_at > now() - $1::interval GROUP BY l.symbol)"
        " SELECT s.symbol, s.name, s.asset_class, c.today, c.usual::float AS usual, c.mood"
        " FROM counted c JOIN news_symbols s USING (symbol)"
        " WHERE c.today >= $2 AND c.today >= $3 * c.usual AND NOT EXISTS ("
        "   SELECT FROM instruments i WHERE i.in_watchlist"
        "   AND (i.symbol = ANY(s.same) OR i.broker_symbol = ANY(s.same)))"
        " ORDER BY c.today - c.usual DESC, s.symbol LIMIT $4",
        BACK,
        FEWEST,
        TIMES,
        LISTED,
    )
    return [Talked(**r) for r in rows]
