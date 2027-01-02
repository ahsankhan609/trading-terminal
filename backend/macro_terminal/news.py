"""Collects news from all sources, stores each item once and tags the instruments it is about."""

import asyncio
import contextlib
import hashlib
import logging
import re
from collections import OrderedDict
from datetime import UTC, date, datetime, timedelta
from typing import Literal

import asyncpg
import httpx
from pydantic import BaseModel

from . import credentials, news_sources, news_tags
from .article_page import FEWEST
from .credentials import PROVIDERS
from .database import Database, DatabaseUnavailable
from .news_sources import SOURCES, Item, Pages, Source, SourceFailed
from .news_tags import Known, Tag

log = logging.getLogger(__name__)

OLDEST = timedelta(days=30)  # older items of a feed are not news any more
TAG_AGAIN = timedelta(days=60)  # stored news that is searched for an instrument that was added
LONGEST_WAIT = 900.0  # seconds after errors
REMEMBERED = 20_000  # items that are known to be stored
AT_ONCE = 3  # instruments in one question to Google, which allows few of them
MOST_PAGES = 200
CRYPTO_DAYS = "google:crypto"  # days of crypto news that Google was asked about
SEEN = "google:seen"  # until when nothing of the watchlist is missing
SLEPT = timedelta(hours=2)  # without a question to Google. It is asked about the last 3 hours
MOST_NEW = 100  # items that are counted as new
FULL_TEXT = {s.id for s in SOURCES if s.full_text}
SUMMARY = 200  # letters that say more than a headline
CRYPTO_ID = 0  # in place of an instrument, because crypto news is kept without one
COMPANY_SECONDS = 300  # between two questions about one company
COMPANY_DAYS = 7  # that are loaded for a company that was added
RETRY_SECONDS = 30  # after a connection that failed, and then twice as long each time
OFF_SECONDS = 5  # how soon a source that is switched on again starts


class SourceStatus(BaseModel):
    id: str
    name: str
    about: str
    state: Literal["off", "waiting", "ok", "no_key", "error"] = "waiting"
    message: str = ""
    checked_at: datetime | None = None


class Headline(BaseModel):
    id: int
    published_at: datetime
    title: str
    publisher: str | None
    source: str
    url: str | None
    urgent: bool
    read: bool
    crypto: bool
    sentiment: float | None
    ingested_at: datetime
    impact: float | None  # from 0 to 1: whether it moves whole markets
    event_mood: float | None  # how good the event is, from FinBERT, and not what prices do
    symbols: list[str]  # the instruments of the watchlist it is about, the most important first
    direct: list[bool]  # for each of them: False when the news only moves its price
    moods: list[float | None]  # the sentiment for each of them, from -1 to +1
    comment: str | None  # why it moves the prices, in Urdu
    comment_source: Literal["article", "summary", "headline"] | None  # what was read for it
    comment_model: str | None  # that wrote it
    comment_from: str | None  # another website with the same story, for which it was written
    rating_model: str | None
    comments: list[str | None]  # the same in one sentence for each of the symbols
    others: list[str]  # instruments of the broker that are not in the watchlist
    other_names: list[str]
    general: bool  # it is about none of the broker's instruments
    told_by: int  # how many other websites have the same story
    text: Literal["article", "summary", "headline"]  # what is known of it
    rated_from: Literal["article", "summary", "headline"] | None
    saved: bool
    # The last price before the news, and its time, for each of the symbols. See news_prices.py.
    prices: list[float | None] = []
    price_times: list[datetime | None] = []


class Teller(BaseModel):
    """Another website with the same story."""

    id: int
    published_at: datetime
    title: str
    publisher: str | None
    url: str | None


class Story(Headline):
    body: str | None
    author: str | None
    found_through: str | None  # such as Yahoo, which only links to the website
    text_from: str | None  # another website with the same story, whose text this is
    readable: bool  # its page was not tried yet
    note: str | None  # of the user
    tellers: list[Teller]


# What "All news" can be limited to, with the asset classes that belong to it.
KINDS: dict[str, list[str]] = {
    "shares": ["stock", "fund"],
    "currencies": ["fx"],
    "metals": ["metal"],
    "energy": ["energy"],
    "indices": ["index"],
    "others": ["rate", "other"],  # bonds and farm goods
    "crypto": [],
    "general": [],
    "known": [],  # everything that is not general
}
Kind = Literal[
    "shares", "currencies", "metals", "energy", "indices", "others", "crypto", "general", "known"
]


def title_key(title: str, published_at: datetime) -> str:
    """The same for one headline from several sources on one day."""
    words = re.sub(r"[\W_]+", " ", title.casefold()).strip()
    return hashlib.sha256(f"{published_at:%Y-%m-%d} {words}".encode()).hexdigest()


def _query(group: list[Known]) -> str:
    """What Google is asked about these instruments."""
    asked = (
        news_tags.CRYPTO_QUERY if i.id == CRYPTO_ID else news_tags.google_query(i) for i in group
    )
    return " OR ".join(q for q in asked if q)


def _item_key(source: str, item: Item) -> str:
    about = " ".join(sorted(item.tickers))
    return hashlib.sha256(f"{source} {item.url} {item.title} {about}".encode()).hexdigest()


class News:
    def __init__(self, database: Database, sources: tuple[Source, ...] = SOURCES) -> None:
        self._database = database
        self._sources = sources
        self._status = {s.id: SourceStatus(id=s.id, name=s.name, about=s.about) for s in sources}
        self._crypto_sources = {s.id for s in sources if s.crypto}
        self._seen: OrderedDict[str, None] = OrderedDict()
        self._storing = asyncio.Lock()
        self._turn = 0  # of the instruments that Google is asked about
        self._asked: set[int] = set()
        self._older_next = False  # Google is asked about new and about older news in turn
        self._asked_at: datetime | None = None  # the last question to Google that was answered
        self._missed: list[date] | None = None  # days without the app. None until they are known
        self._missed_turn = 0
        self._began = datetime.now(UTC)
        self._away = 0  # days since the app was at work before
        self._woke = asyncio.Event()  # the laptop slept, or was off
        self._companies: dict[str, float] = {}  # when each one was asked about
        self.off: set[str] = set()  # sources that are switched off in the settings
        self.version = 0  # goes up when there is something new to show
        self.paused = False
        self.older_paused = False
        self._next: dict[str, datetime] = {}  # when each source is asked again
        self._limited: set[str] = set()  # sources that said how long to wait
        self._hurry = asyncio.Event()

    @property
    def next_check(self) -> datetime | None:
        return min((t for s, t in self._next.items() if s not in self.off), default=None)

    def check_now(self) -> None:
        """Ask all sources now, except those that said how long to wait."""
        self._hurry.set()
        self._hurry = asyncio.Event()

    async def _rest(self, source: Source, seconds: float) -> None:
        self._next[source.id] = datetime.now(UTC) + timedelta(seconds=seconds)
        if source.id in self._limited:
            await asyncio.sleep(seconds)
            return
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._hurry.wait(), seconds)

    async def older_progress(self) -> tuple[int, int]:
        """How many of the sources with older news are complete."""
        wanted = [s.id for s in self._sources if isinstance(s.read, Pages) and s.id not in self.off]
        if any(s.read is None for s in self._sources) and "google" not in self.off:
            wanted += [CRYPTO_DAYS, SEEN]
        done = await self._database.pool.fetchval(
            "SELECT count(*) FROM news_history WHERE done AND source = ANY($1::text[])", wanted
        )
        return done, len(wanted)

    def status(self) -> list[SourceStatus]:
        return [
            s.model_copy(update={"state": "off", "message": ""}) if s.id in self.off else s
            for s in self._status.values()
        ]

    async def run(self) -> None:
        """Run until cancelled."""
        async with (
            httpx.AsyncClient(
                timeout=20,
                follow_redirects=True,
                headers={"User-Agent": news_sources.AGENT},
            ) as client,
            asyncio.TaskGroup() as group,
        ):
            group.create_task(self._tag_loop())
            group.create_task(self._company_loop(client))
            for source in self._sources:
                group.create_task(self._loop(source, client))
                if isinstance(source.read, Pages):
                    group.create_task(self._older_always(source, source.read, client))

    async def _loop(self, source: Source, client: httpx.AsyncClient) -> None:
        failures = 0
        while True:
            if source.id in self.off or self.paused:
                await asyncio.sleep(OFF_SECONDS)
                continue
            status = self._status[source.id]
            wait = source.every
            try:
                self._database.pool  # noqa: B018 - without a database there is nowhere to put it
                items = await self._read(source, client)
                if items is None:
                    status.state, status.message = "no_key", "Add its API key in Settings."
                    wait = OFF_SECONDS
                else:
                    await self.store(source.id, items)
                    status.state, status.message = "ok", ""
                    status.checked_at = datetime.now(UTC)
                failures = 0
                self._limited.discard(source.id)
            except DatabaseUnavailable, asyncpg.PostgresError, asyncpg.InterfaceError, OSError:
                wait = 2  # the database supervisor reports and repairs this
            except SourceFailed as exc:
                failures += 1
                status.state, status.message = "error", str(exc)
                wait = exc.wait or min(LONGEST_WAIT, source.every * 2**failures)
                if exc.wait:
                    self._limited.add(source.id)
            except httpx.HTTPError:  # its own message can have an API key in it
                failures += 1
                status.state, status.message = "error", "The source does not answer."
                wait = min(LONGEST_WAIT, RETRY_SECONDS * 2 ** (failures - 1))
            except Exception as exc:
                failures += 1
                # Only the kind of error, because its text can have an API key in it.
                log.error("news source %s failed: %s", source.id, type(exc).__name__)
                status.state, status.message = "error", "The answer could not be read."
                wait = min(LONGEST_WAIT, source.every * 2**failures)
            await self._rest(source, wait)

    async def _read(self, source: Source, client: httpx.AsyncClient) -> list[Item] | None:
        """None when the API key is missing."""
        if source.read is None:
            return await self._ask_google(client)
        key = ""
        if source.key is not None:
            saved = await asyncio.to_thread(credentials.read, PROVIDERS[source.key])
            if saved is None:
                return None
            key = saved["api_key"]
        return await source.read(client, key)

    async def _ask_google(self, client: httpx.AsyncClient) -> list[Item]:
        """A few instruments at a time, so that all have their turn every few minutes."""
        now = datetime.now(UTC)
        if self._missed is None or (self._asked_at and now - self._asked_at > SLEPT):
            await self._look_back(now)
        if (
            self._older_next
            and not self.older_paused
            and (await self._ask_for_missed(client) or await self._ask_for_older_crypto(client))
        ):
            self._older_next = False
            self._asked_at = datetime.now(UTC)
            return []
        self._older_next = True
        crypto = Known(CRYPTO_ID, "", "", "crypto")
        instruments = [crypto, *await self.watched()]
        if self._turn * AT_ONCE >= len(instruments):  # some were removed
            self._turn = 0
        new = [i for i in instruments if i.id not in self._asked][:AT_ONCE]
        start = self._turn * AT_ONCE
        group = new or instruments[start : start + AT_ONCE]
        query = _query(group)
        period = "when:1d" if new else "when:3h"
        items = await news_sources.google(client, query, period) if query else []
        self._asked.update(i.id for i in group)
        self._asked_at = datetime.now(UTC)
        if not new:
            last = start + AT_ONCE >= len(instruments)
            self._turn = 0 if last else self._turn + 1
            if last and not self._missed:  # all of them had their turn
                await self._set_history(SEEN, now, done=True)
        return [i for i in items if not news_tags.is_junk(i.title)]

    # ------------------------------------------------------ news by company
    async def _company_loop(self, client: httpx.AsyncClient) -> None:
        """Finnhub knows by the ticker which company a story is about, whatever it is called."""
        while True:
            wait = 2.0  # so that a company that was added has news at once
            try:
                saved = await asyncio.to_thread(credentials.read, PROVIDERS["finnhub"])
                if saved is not None and "finnhub" not in self.off and not self.paused:
                    await self._ask_about_company(client, saved["api_key"])
            except DatabaseUnavailable, asyncpg.PostgresError, asyncpg.InterfaceError, OSError:
                pass
            except Exception as exc:  # only its kind, because its text can have the key in it
                log.warning("news by company: %s", type(exc).__name__)
                wait = 60
            await asyncio.sleep(wait)

    async def _ask_about_company(self, client: httpx.AsyncClient, key: str) -> None:
        now = asyncio.get_running_loop().time()
        for i in await self.watched():
            ticker = i.us_ticker
            if ticker is None or now - self._companies.get(ticker, -COMPANY_SECONDS) < (
                COMPANY_SECONDS
            ):
                continue
            new = ticker not in self._companies
            self._companies[ticker] = now
            items = await news_sources.finnhub_company(
                client, key, ticker, max(COMPANY_DAYS, self._away) if new else 1
            )
            # It also lists stories in which the company is not named at all.
            await self.store(
                "finnhub", [n for n in items if news_tags.names_it(i, n.title, n.body)]
            )
            return  # the next company in the next round

    # ---------------------------------------------------------- older news
    async def _look_back(self, now: datetime) -> None:
        """Finds the days on which the app was not there, at its start and after a long sleep."""
        row = await self._history(SEEN)
        since = row["back_to"] if row else None
        if since is None:  # from before this was written down
            since = await self._database.pool.fetchval(
                "SELECT max(ingested_at) FROM news WHERE source_api = 'google'"
            )
        since = max(since or now, now - OLDEST + timedelta(days=1))
        # The last 24 hours are asked for anyway, when an instrument has its first turn.
        yesterday = (now - timedelta(days=1)).date()
        self._away = (now.date() - since.date()).days
        self._missed = [
            yesterday - timedelta(days=n) for n in range((yesterday - since.date()).days + 1)
        ]
        self._missed_turn, self._began = 0, now
        self._asked.clear()
        self._companies.clear()
        if self._asked_at:  # it was at work before
            woke, self._woke = self._woke, asyncio.Event()
            woke.set()
        if self._missed:
            log.info("news of %d missed days are loaded", len(self._missed))
        await self._set_history(SEEN, since, done=not self._missed)

    async def _ask_for_missed(self, client: httpx.AsyncClient) -> bool:
        """One day of a few instruments, the newest day first. False when no day is missing."""
        if not self._missed:
            return False
        groups = self._groups([Known(CRYPTO_ID, "", "", "crypto"), *await self.watched()])
        if self._missed_turn < len(groups) and (query := _query(groups[self._missed_turn])):
            day = self._missed[0]
            items = await news_sources.google(
                client, query, f"after:{day} before:{day + timedelta(days=1)}"
            )
            await self.store("google", [i for i in items if not news_tags.is_junk(i.title)])
        self._missed_turn += 1
        if self._missed_turn >= len(groups):
            self._missed.pop(0)
            self._missed_turn = 0
            if not self._missed:  # only now, so that a restart meanwhile begins again
                await self._set_history(SEEN, self._began, done=True)
        return True

    @staticmethod
    def _groups(instruments: list[Known]) -> list[list[Known]]:
        return [instruments[n : n + AT_ONCE] for n in range(0, len(instruments), AT_ONCE)]

    async def _older_always(self, source: Source, pages: Pages, client: httpx.AsyncClient) -> None:
        while True:
            woke = self._woke
            await self._older_loop(source, pages, client)
            await woke.wait()

    async def _ask_for_older_crypto(self, client: httpx.AsyncClient) -> bool:
        """One more day back. False when all days are there."""
        row = await self._history(CRYPTO_DAYS)
        first = (datetime.now(UTC) - OLDEST).date() + timedelta(days=1)
        day: date = (row["back_to"].date() if row else datetime.now(UTC).date()) - timedelta(days=1)
        if day < first or (row and row["done"]):
            return False
        items = await news_sources.google(
            client, news_tags.CRYPTO_QUERY, f"after:{day} before:{day + timedelta(days=1)}"
        )
        await self.store("google", [i for i in items if not news_tags.is_junk(i.title)])
        back_to = datetime(day.year, day.month, day.day, tzinfo=UTC)
        await self._set_history(CRYPTO_DAYS, back_to, done=day <= first)
        return True

    async def _older_loop(self, source: Source, pages: Pages, client: httpx.AsyncClient) -> None:
        """Loads the last 30 days once, and later only what was missed while the app was closed."""
        number = 2  # the newest page comes by itself
        failures = 0
        while True:
            try:
                if source.id in self.off or self.older_paused:
                    await asyncio.sleep(OFF_SECONDS)
                    continue
                if await self._older_page(source, pages, client, number):
                    return
                number += 1
                failures = 0
                await asyncio.sleep(pages.pause)
            except DatabaseUnavailable, asyncpg.PostgresError, asyncpg.InterfaceError, OSError:
                await asyncio.sleep(2)
            except Exception as exc:
                failures += 1
                log.warning("older news of %s: %s", source.id, type(exc).__name__)
                await asyncio.sleep(min(LONGEST_WAIT, 15 * 2**failures))

    async def _older_page(
        self, source: Source, pages: Pages, client: httpx.AsyncClient, number: int
    ) -> bool:
        """True when nothing older is missing."""
        row = await self._history(source.id)
        items = await pages.page(client, number)
        end = datetime.now(UTC) - OLDEST
        last = min(items, key=lambda i: i.published_at, default=None)
        oldest = last.published_at if last else end
        known = last is not None and await self._database.pool.fetchval(
            "SELECT EXISTS (SELECT FROM news WHERE url = $1)", last.url
        )
        await self.store(source.id, items)
        done = last is None or oldest <= end or number >= MOST_PAGES
        if row and row["done"]:  # only what was missed since then
            return done or known
        await self._set_history(source.id, oldest, done=done)
        return done

    async def _history(self, source: str) -> asyncpg.Record | None:
        return await self._database.pool.fetchrow(
            "SELECT back_to, done FROM news_history WHERE source = $1", source
        )

    async def _set_history(self, source: str, back_to: datetime, *, done: bool) -> None:
        await self._database.pool.execute(
            "INSERT INTO news_history (source, back_to, done) VALUES ($1, $2, $3)"
            " ON CONFLICT (source) DO UPDATE SET back_to = excluded.back_to, done = excluded.done",
            source,
            back_to,
            done,
        )

    async def watched(self) -> list[Known]:
        rows = await self._database.pool.fetch(
            f"SELECT {KNOWN} FROM instruments WHERE in_watchlist ORDER BY sort_order"  # noqa: S608
        )
        return [_known(r) for r in rows]

    # ------------------------------------------------------------ storing
    async def store(self, source: str, items: list[Item]) -> int:
        """Returns how many were new."""
        oldest = datetime.now(UTC) - OLDEST
        fresh = [
            (key, item)
            for item in items
            if item.published_at > oldest and (key := _item_key(source, item)) not in self._seen
        ]
        if not fresh:
            return 0
        instruments = await self.watched()
        added = changed = 0
        async with self._storing, self._database.pool.acquire() as db:
            for _, item in fresh:
                async with db.transaction():
                    result = await self._store_one(db, source, item, instruments)
                added += result == "new"
                changed += result is not None
        for key, _ in fresh:
            self._seen[key] = None
        while len(self._seen) > REMEMBERED:
            self._seen.popitem(last=False)
        if changed:
            self.version += 1
        return added

    async def _store_one(
        self, db: asyncpg.Connection, source: str, item: Item, instruments: list[Known]
    ) -> str | None:
        crypto = (
            item.crypto
            or source in self._crypto_sources
            or news_tags.is_crypto(item.title, item.body)
        )
        tags = news_tags.tag(item.title, item.body, set(item.tickers), instruments, source, crypto)
        if source == "google" and not tags and not crypto:
            return None  # a search result that has nothing to do with the instruments
        key = title_key(item.title, item.published_at)
        old = await db.fetchrow(
            "SELECT id, body, source_api, sentiment, crypto, whole FROM news"
            " WHERE content_hash = $1 OR url = $2 ORDER BY (content_hash = $1) DESC LIMIT 1",
            key,
            item.url,
        )
        whole = source in FULL_TEXT and len(item.body or "") >= FEWEST
        if old is None:
            news_id = await db.fetchval(
                "INSERT INTO news (published_at, title, body, url, publisher, author,"
                " source_api, content_hash, sentiment, urgent, raw, crypto, whole, fetched_at)"
                " VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13,"
                " CASE WHEN $13 THEN now() END) RETURNING id",
                item.published_at,
                item.title,
                item.body,
                item.url,
                item.publisher,
                item.author,
                source,
                key,
                item.sentiment,
                news_tags.is_urgent(item.title, source),
                item.raw or None,
                crypto,
                whole,
            )
        else:
            # The same story from a better source: one with more text, or not only a search result.
            news_id = old["id"]
            longer = len(item.body or "") > len(old["body"] or "") and (whole or not old["whole"])
            rated = old["sentiment"] is None and item.sentiment is not None
            direct = old["source_api"] == "google" and source != "google"  # a link that opens
            if not longer and not rated and not direct and (old["crypto"] or not crypto):
                if item.tickers:  # this source knows better which company it is about
                    await save_tags(db, news_id, tags)
                return None
            await db.execute(
                "UPDATE news SET body = CASE WHEN $2 THEN $3 ELSE body END,"
                " sentiment = coalesce(sentiment, $4), crypto = crypto OR $5,"
                " whole = whole OR ($2 AND $6) WHERE id = $1",
                news_id,
                longer,
                item.body,
                item.sentiment,
                crypto,
                whole,
            )
            if direct:
                await db.execute(
                    "UPDATE news SET url = $2, publisher = $3, author = $4, source_api = $5,"
                    " commented_at = NULL, comment_of = NULL,"  # now the article can be read
                    " fetched_at = CASE WHEN whole THEN now() END"
                    " WHERE id = $1 AND NOT EXISTS (SELECT FROM news WHERE url = $2)",
                    news_id,
                    item.url,
                    item.publisher,
                    item.author,
                    source,
                )
        await save_tags(db, news_id, tags)
        return "new" if old is None else "better"

    async def _tag_loop(self) -> None:
        """Finds the stored news about an instrument that was added."""
        while True:
            try:
                await self.tag_added()
            except DatabaseUnavailable, asyncpg.PostgresError, asyncpg.InterfaceError, OSError:
                pass
            await asyncio.sleep(2)

    async def tag_added(self) -> None:
        db = self._database.pool
        rows = await db.fetch(
            f"SELECT {KNOWN} FROM instruments"  # noqa: S608
            " WHERE in_watchlist AND news_tagged_at IS NULL"
        )
        if not rows:
            return
        added = [_known(r) for r in rows]
        stories = await db.fetch(
            "SELECT id, title, body, source_api, crypto FROM news WHERE published_at > $1",
            datetime.now(UTC) - TAG_AGAIN,
        )
        for news_id, title, body, source, crypto in stories:
            if tags := news_tags.tag(title, body, set(), added, source, crypto):
                await save_tags(db, news_id, tags)
            await asyncio.sleep(0)  # prices go on meanwhile
        await db.execute(
            "UPDATE instruments SET news_tagged_at = now() WHERE id = ANY($1::smallint[])",
            [i.id for i in added],
        )
        self.version += 1


KNOWN = "id, symbol, name, asset_class, news_names"


def _known(row: asyncpg.Record) -> Known:
    return Known(**{**row, "news_names": tuple(row["news_names"])})


async def save_tags(
    db: asyncpg.Pool | asyncpg.Connection, news_id: int, tags: dict[int, Tag]
) -> None:
    await db.executemany(
        "INSERT INTO news_instruments (news_id, instrument_id, relevance, direct)"
        " VALUES ($1, $2, $3, $4) ON CONFLICT (news_id, instrument_id) DO UPDATE"
        " SET relevance = greatest(news_instruments.relevance, excluded.relevance),"
        " direct = news_instruments.direct OR excluded.direct",
        [(news_id, instrument, *tag) for instrument, tag in tags.items()],
    )


class SearchNames(BaseModel):
    found_by: list[str]  # by our own rules
    own: list[str]  # that the user added


async def search_names(pool: asyncpg.Pool, symbol: str) -> SearchNames | None:
    row = await pool.fetchrow(
        f"SELECT {KNOWN} FROM instruments WHERE symbol = $1",  # noqa: S608
        symbol,
    )
    if row is None:
        return None
    return SearchNames(found_by=_known(row).found_by, own=row["news_names"])


async def set_search_names(pool: asyncpg.Pool, symbol: str, names: list[str]) -> None:
    """The stored news is then searched again."""
    async with pool.acquire() as db, db.transaction():
        old = await db.fetchrow(
            "SELECT id, news_names FROM instruments WHERE symbol = $1 FOR UPDATE", symbol
        )
        await db.execute(
            "UPDATE instruments SET news_names = $2, news_tagged_at = NULL WHERE id = $1",
            old["id"],
            names,
        )
        if set(old["news_names"]) - set(names):
            await db.execute("DELETE FROM news_instruments WHERE instrument_id = $1", old["id"])


# ---------------------------------------------------------------- reading
WATCHED = (
    " FROM news_instruments t JOIN instruments i ON i.id = t.instrument_id"
    " WHERE t.news_id = n.id AND i.in_watchlist"
)
IN_ORDER = " ORDER BY t.direct DESC, t.relevance DESC, i.sort_order"
# The broker can have the instrument in the watchlist under another name.
OTHERS = (
    " FROM news_links l JOIN news_symbols s USING (symbol) WHERE l.news_id = n.id"
    " AND NOT EXISTS (SELECT FROM instruments i WHERE i.in_watchlist"
    "   AND (i.symbol = ANY(s.same) OR i.broker_symbol = ANY(s.same)))"
    " ORDER BY l.place"
)
GENERAL = (
    "(n.linked_at IS NOT NULL AND NOT n.crypto"
    " AND NOT EXISTS (SELECT FROM news_links l WHERE l.news_id = n.id)"
    " AND NOT EXISTS (SELECT" + WATCHED + "))"
)
COLUMNS = (
    "n.id, n.published_at, n.title, n.publisher, n.source_api AS source, n.url, n.urgent,"  # noqa: S608
    " n.read_at IS NOT NULL AS read, n.sentiment, n.crypto, n.ingested_at,"
    " n.impact, n.event_mood, n.comment, n.comment_source, n.comment_model, n.rating_model,"
    " (SELECT coalesce(o.publisher, o.title) FROM news o WHERE o.id = n.comment_of)"
    "  AS comment_from,"
    f" ARRAY(SELECT i.symbol{WATCHED}{IN_ORDER}) AS symbols,"
    f" ARRAY(SELECT t.direct{WATCHED}{IN_ORDER}) AS direct,"
    f" ARRAY(SELECT t.sentiment{WATCHED}{IN_ORDER}) AS moods,"
    f" ARRAY(SELECT t.comment{WATCHED}{IN_ORDER}) AS comments,"
    f" ARRAY(SELECT s.symbol{OTHERS}) AS others,"
    f" ARRAY(SELECT s.name{OTHERS}) AS other_names,"
    f" {GENERAL} AS general,"
    " (SELECT count(*)::int FROM news o WHERE o.id <> n.id"
    "  AND (o.id = n.story OR o.story = coalesce(n.story, n.id))) AS told_by,"
    f" CASE WHEN n.whole OR n.text_of IS NOT NULL THEN 'article'"
    f" WHEN length(n.body) >= {SUMMARY} THEN 'summary' ELSE 'headline' END AS text,"
    " n.rated_from, n.saved_at IS NOT NULL AS saved"
)
# The article of an item, or else that of another website with the same story.
TEXT = (
    "CASE WHEN n.whole OR n.text_of IS NULL THEN n.body"
    " ELSE (SELECT o.body FROM news o WHERE o.id = n.text_of) END"
)
WHOLE = "(n.whole OR n.text_of IS NOT NULL)"


class Filter(BaseModel):
    watchlist: bool = False
    symbol: str | None = None  # of the watchlist
    moves: bool = True  # also news that only moves an instrument of the watchlist
    about: str | None = None  # any instrument, by the broker's name
    kind: Kind | None = None
    source: str | None = None
    urgent: bool = False
    crypto: bool = False
    full_text: bool = False  # the whole article is here
    saved: bool = False  # by the user
    search: str = ""
    ids: list[int] | None = None  # only these items

    def sql(self, n: str, first: int) -> tuple[str, list]:
        """The conditions for the item `n`, and what belongs to the numbers from `first` on."""
        found, values = ["true"], []

        def add(condition: str, *given: object) -> None:
            numbers = [f"${first + len(values) + k}" for k in range(len(given))]
            values.extend(given)
            found.append(condition.format(*numbers))

        tagged = (
            "EXISTS (SELECT FROM news_instruments t JOIN instruments i ON i.id = t.instrument_id"
            f" WHERE t.news_id = {n}.id AND " + ("" if self.moves else "t.direct AND ")
        )
        links = (
            "EXISTS (SELECT FROM news_links l JOIN news_symbols s USING (symbol)"
            f" WHERE l.news_id = {n}.id AND "
        )
        if self.symbol:
            add(tagged + "i.symbol = {})", self.symbol)
        if self.watchlist:
            add(tagged + "i.in_watchlist)")
        if self.about:
            add(links + "{} = ANY(s.same))", self.about)
        if self.kind in ("general", "known"):
            general = GENERAL.replace("n.", f"{n}.")
            add(general if self.kind == "general" else f"NOT {general}")
        elif self.kind == "crypto":
            add(f"{n}.crypto")
        elif self.kind:
            add(
                f"({links}s.asset_class = ANY({{0}}::text[])) OR EXISTS (SELECT FROM"
                " news_instruments t JOIN instruments i ON i.id = t.instrument_id WHERE"
                f" t.news_id = {n}.id AND t.direct AND i.in_watchlist"
                " AND i.asset_class = ANY({0}::text[])))",
                KINDS[self.kind],
            )
        if self.source:
            add(f"{n}.source_api = {{}}", self.source)
        if self.urgent:
            add(f"{n}.urgent")
        if self.crypto:
            add(f"{n}.crypto")
        if self.full_text:
            add(WHOLE.replace("n.", f"{n}."))
        if self.ids is not None:
            add(f"{n}.id = ANY({{}}::bigint[])", self.ids)
        if self.saved:
            add(f"{n}.saved_at IS NOT NULL")
        if text := self.search.strip():
            add(
                f"(strpos(lower({n}.title), lower({{0}})) > 0"
                f" OR strpos(lower({n}.publisher), lower({{0}})) > 0)",
                text,
            )
        return " AND ".join(found), values

    def once(self) -> tuple[str, list]:
        """The same, but of each story only the first item that fits. The numbers start at 1."""
        item, values = self.sql("n", 1)
        first, more = self.sql("f", 1 + len(values))
        same = (
            f"(n.story IS NULL OR NOT EXISTS (SELECT FROM news f WHERE f.id = n.story AND {first}))"
        )
        return f"{item} AND {same}", [*values, *more]


async def headlines(
    pool: asyncpg.Pool, wanted: Filter | None = None, *, before: int | None = None, limit: int = 50
) -> list[Headline]:
    """The newest first. `before` is the last item of the page before."""
    fits, values = (wanted or Filter()).once()
    page, most = len(values) + 1, len(values) + 2
    rows = await pool.fetch(
        f"SELECT {COLUMNS} FROM news n WHERE {fits}"  # noqa: S608 - only our own words
        f" AND (${page}::bigint IS NULL OR (n.published_at, n.id) <"
        f"   (SELECT published_at, id FROM news WHERE id = ${page}))"
        f" ORDER BY n.published_at DESC, n.id DESC LIMIT ${most}",
        *values,
        before,
        limit,
    )
    return [Headline(**r) for r in rows]


async def count_new(pool: asyncpg.Pool, wanted: Filter, since: datetime) -> int:
    """Items that came after `since` and were not opened, up to MOST_NEW."""
    fits, values = wanted.once()
    time = len(values) + 1
    return await pool.fetchval(
        f"SELECT count(*)::int FROM (SELECT FROM news n WHERE {fits}"  # noqa: S608
        f" AND n.ingested_at > ${time} AND n.published_at > ${time} - interval '1 day'"
        f" AND n.read_at IS NULL LIMIT {MOST_NEW}) x",
        *values,
        since,
    )


async def headlines_by_id(pool: asyncpg.Pool, ids: list[int]) -> list[Headline]:
    rows = await pool.fetch(
        f"SELECT {COLUMNS} FROM news n WHERE n.id = ANY($1::bigint[])"  # noqa: S608
        " ORDER BY n.published_at DESC, n.id DESC",
        ids,
    )
    return [Headline(**r) for r in rows]


async def story(pool: asyncpg.Pool, news_id: int) -> Story | None:
    row = await pool.fetchrow(
        f"SELECT {COLUMNS}, {TEXT} AS body, n.author, n.found_through, n.note,"  # noqa: S608
        " n.fetched_at IS NULL AS readable, coalesce(n.story, n.id) AS first,"
        " CASE WHEN NOT n.whole THEN (SELECT coalesce(o.publisher, o.title) FROM news o"
        "  WHERE o.id = n.text_of) END AS text_from FROM news n WHERE n.id = $1",
        news_id,
    )
    if row is None:
        return None
    tellers = await pool.fetch(
        "SELECT id, published_at, title, publisher, url FROM news"
        " WHERE id <> $1 AND (id = $2 OR story = $2) ORDER BY published_at, id LIMIT 30",
        news_id,
        row["first"],
    )
    return Story(**row, tellers=[Teller(**t) for t in tellers])


async def keep(pool: asyncpg.Pool, news_id: int, *, saved: bool, note: str | None) -> None:
    """Saves an item for later, with a note of the user, which is never deleted by itself."""
    await pool.execute(
        "UPDATE news SET saved_at = CASE WHEN $2 THEN coalesce(saved_at, now()) END,"
        " note = CASE WHEN $2 THEN nullif(trim($3), '') ELSE note END WHERE id = $1",
        news_id,
        saved,
        note,
    )


async def mark_read(pool: asyncpg.Pool, news_id: int) -> None:
    await pool.execute("UPDATE news SET read_at = now() WHERE id = $1 AND read_at IS NULL", news_id)
