"""Reads the whole article of a news item from its website, where programs may do that.

One page at a time for each website, with a pause, and only what its robots.txt allows. Websites
that refuse are left alone for a day. No AI is needed.
Measured on 26 December 2026 with 97 links of the last five days, without Google News: 60 could be
read. Yahoo Finance and The Motley Fool forbid programs in their terms, and Nasdaq and CoinDesk
refuse them. Google News does not say where its links lead: `article_links` finds some of them.
What cannot be read uses the text of another website with the same story, if there is one.
"""

import asyncio
import ipaddress
import logging
import re
import socket
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import asyncpg
import httpx

from . import article_links, news_sources, news_tags
from .article_page import Page, read_page
from .database import Database, DatabaseUnavailable
from .news import OLDEST, News, SourceStatus, save_tags
from .news_sources import clean_url

log = logging.getLogger(__name__)

ID = "articles"  # among the news sources that can be switched off
AT_ONCE = 4  # websites
PAUSE, OLD_PAUSE = 2.0, 6.0  # seconds between two pages of one website
LINK_PAUSE = 1.0  # the same for a website that only sends on to another one, as Finnhub does
NEW = timedelta(hours=6)
WAIT = timedelta(minutes=1)  # that the rating of new news waits for its text
LONGEST_PAGE = 4_000_000  # bytes
MOST_REDIRECTS = 5
REFUSALS = 3  # in a row, until a website is left alone
CLOSED = 24 * 3600.0  # seconds
# Seconds after no answer or "too many requests", twice as long each time.
BUSY, BUSIEST = 60.0, 3600.0
TROUBLES = 6  # in a row, until it counts as a refusal
TRIES = 3  # for one article
OLD_GAP = 1.0  # seconds between two old articles, whatever the website: prices go first
QUEUE_SECONDS = 3.0
SHARE_SECONDS = 5.0
SHOW_SECONDS = 10.0  # the windows load the news again, so not after every old article
ROBOT = "personal feed reader"
# Their terms forbid programs, they need a subscription, or they only show a check for robots.
NEVER = (
    "news.google.com", "yahoo.com", "fool.com", "fxstreet.com", "investing.com",
    "seekingalpha.com", "stocktwits.com", "finviz.com", "bloomberg.com", "wsj.com", "ft.com",
    "reuters.com", "marketwatch.com", "barrons.com", "tradingview.com",
)  # fmt: skip
LISTED = 15 * 60.0  # seconds that the list of the newest articles of a website is used
LISTED_LATE = timedelta(minutes=15)  # an article can come into the list after Google has it
IN_LISTS = timedelta(days=2)  # they hold only the newest
GOOGLE = "news.google.com"
GO_BETWEENS = {"finnhub", "marketaux"}  # they name the website that told them, not always its own


@dataclass
class _Site:
    ready_at: float = 0
    closed_until: float = 0
    busy: bool = False
    sent_on: bool = False  # its last answer was the address of another website
    refusals: int = 0  # in a row
    troubles: int = 0  # the same: no answer, or too busy
    robots: RobotFileParser | None = None
    robots_until: float = 0
    lists: list[str] | None = None  # where it names its newest articles
    lists_until: float = 0
    titles: dict[str, str] = field(default_factory=dict)  # their addresses
    titles_at: datetime | None = None
    titles_until: float = 0


@dataclass
class _Found:
    page: Page = field(default_factory=Page)
    url: str = ""
    again: bool = False  # it can be tried later


class Refused(Exception):
    """The website does not want this page to be read."""


class Later(Exception):
    """It is busy, or the laptop is offline."""


def host_of(url: str | None) -> str:
    return re.sub(r"^www\d?\.", "", urlsplit(url or "").hostname or "")


def _host(row: asyncpg.Record) -> str:
    """The website that has to be asked for this item."""
    host = host_of(row["url"])
    return host_of(row["site"]) if host == GOOGLE and row["site"] else host


def never_opens(host: str) -> bool:
    return not host or any(host == n or host.endswith(f".{n}") for n in NEVER)


async def _is_public(host: str) -> bool:
    """A link in the news must not lead into the user's own network."""
    try:
        found = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError:
        return False
    return all(ipaddress.ip_address(a[4][0]).is_global for a in found)


def _same(a: str, b: str) -> bool:
    a, b = (re.sub(r"[\W_]|com$", "", x.casefold()) for x in (a, b))
    return bool(a) and bool(b) and (a in b or b in a)


class Reader:
    def __init__(self, database: Database, collector: News) -> None:
        self._database = database
        self._collector = collector
        self._sites: defaultdict[str, _Site] = defaultdict(_Site)
        self._tries: defaultdict[int, int] = defaultdict(int)
        self._busy: set[int] = set()
        self._queue: list[asyncpg.Record] = []
        self._queued_at = 0.0
        self._old_at = 0.0  # when the next old article can be read
        self._later: dict[int, float] = {}  # until the website lists its newest articles again
        self._shared_at = -SHARE_SECONDS
        self._shown_at = 0.0
        self._unshown = False
        self._is_public = _is_public  # replaced in the tests

    async def run(self) -> None:
        """Run until cancelled."""
        async with self._client() as client, asyncio.TaskGroup() as group:
            for _ in range(AT_ONCE):
                group.create_task(self._loop(client))

    @staticmethod
    def _client() -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=15, headers={"User-Agent": news_sources.AGENT})

    async def _loop(self, client: httpx.AsyncClient) -> None:
        while True:
            worked = False
            try:
                if ID not in self._collector.off and not self._collector.paused:
                    worked = await self.step(client)
            except DatabaseUnavailable, asyncpg.PostgresError, asyncpg.InterfaceError, OSError:
                pass
            except Exception as exc:
                log.warning("reading an article: %s", type(exc).__name__)
            await asyncio.sleep(0.05 if worked else 1)

    async def step(self, client: httpx.AsyncClient) -> bool:
        """Read one page. False when there is nothing to do now."""
        await self._share()
        row = await self._next()
        if row is None:
            return False
        await self._read(client, row)
        return True

    async def now(self, news_id: int) -> None:
        """Somebody has opened it."""
        row = await self._database.pool.fetchrow(
            f"{FIELDS} WHERE id = $1 AND fetched_at IS NULL",  # noqa: S608
            news_id,
        )
        if row is None or news_id in self._busy or self._is_hopeless(row):
            return
        async with self._client() as client:
            await self._read(client, row)
        self._show(now=True)

    async def status(self) -> SourceStatus:
        waiting = await self._database.pool.fetchval(
            "SELECT count(*) FROM news WHERE fetched_at IS NULL AND published_at > $1",
            datetime.now(UTC) - OLDEST,
        )
        off = ID in self._collector.off
        return SourceStatus(
            id=ID,
            name="Full articles",
            about="Reads the whole article on websites that let programs do that. Without AI",
            state="off" if off else "ok",
            message="" if off or not waiting else f"{waiting:,} still to read",
        )

    # ------------------------------------------------------------ choosing
    def _is_closed(self, host: str) -> bool:
        return never_opens(host) or self._sites[host].closed_until > time.monotonic()

    def _is_hopeless(self, row: asyncpg.Record) -> bool:
        host = _host(row)
        if self._is_closed(host):
            return True
        if host_of(row["url"]) != GOOGLE:
            return False
        site = self._sites[host]
        listless = site.lists == [] and site.lists_until > time.monotonic()
        return listless or datetime.now(UTC) - row["published_at"] > IN_LISTS

    async def _next(self) -> asyncpg.Record | None:
        if time.monotonic() - self._queued_at >= QUEUE_SECONDS:
            await self._load_queue()
        now = time.monotonic()
        for row in self._queue:
            old = datetime.now(UTC) - row["published_at"] > NEW
            if old and self._old_at > now:
                return None  # the rest is older
            site = self._sites[_host(row)]
            if row["id"] not in self._busy and not site.busy and site.ready_at <= now:
                self._queue.remove(row)
                if old:
                    self._old_at = now + OLD_GAP
                return row
        return None

    async def _load_queue(self) -> None:
        self._queued_at = now = time.monotonic()
        self._later = {i: until for i, until in self._later.items() if until > now}
        rows = await self._database.pool.fetch(
            f"{FIELDS} WHERE fetched_at IS NULL AND published_at > $1"  # noqa: S608
            " AND NOT id = ANY($2::bigint[]) ORDER BY published_at DESC LIMIT 400",
            datetime.now(UTC) - OLDEST,
            [*self._busy, *self._later],
        )
        hopeless = {r["id"] for r in rows if self._is_hopeless(r) or news_tags.is_junk(r["title"])}
        if hopeless:
            await self._give_up(list(hopeless))
        self._queue = [r for r in rows if r["id"] not in hopeless]

    async def _give_up(self, ids: list[int]) -> None:
        await self._database.pool.execute(
            "UPDATE news SET fetched_at = now() WHERE id = ANY($1::bigint[])", ids
        )

    # ------------------------------------------------------------- reading
    async def _read(self, client: httpx.AsyncClient, row: asyncpg.Record) -> None:
        news_id, site, url = row["id"], self._sites[_host(row)], row["url"]
        self._busy.add(news_id)
        site.busy = True
        try:
            if host_of(url) == GOOGLE:
                url = await self._find(client, site, row)
                if url is None:
                    return
            found = await self._open(client, url)
            self._tries[news_id] += 1
            if found.again and self._tries[news_id] < TRIES:
                return
            await self._save(row, found)
            self._tries.pop(news_id, None)
        finally:
            site.busy = False
            old = datetime.now(UTC) - row["published_at"] > NEW
            pause = LINK_PAUSE if site.sent_on else OLD_PAUSE if old else PAUSE
            site.ready_at = max(site.ready_at, time.monotonic() + pause)
            self._busy.discard(news_id)

    async def _open(self, client: httpx.AsyncClient, url: str) -> _Found:
        try:
            content, url = await self._load(client, url)
        except Refused:
            return _Found()
        except Later:
            return _Found(again=True)
        return _Found(await asyncio.to_thread(read_page, content), url)

    async def _load(
        self, client: httpx.AsyncClient, url: str, kinds: tuple[str, ...] = ("html",)
    ) -> tuple[str, str]:
        """What a page says, and its address after it was sent on."""
        for _ in range(MOST_REDIRECTS):
            host = host_of(url)
            if self._is_closed(host) or urlsplit(url).scheme not in ("http", "https"):
                raise Refused
            site = self._sites[host]
            try:
                if not await self._allows(client, site, url):
                    raise Refused
                await self._wait_for(site)
                async with client.stream("GET", url) as response:
                    site.sent_on = False
                    if response.is_redirect:
                        url = urljoin(url, response.headers.get("location", ""))
                        site.sent_on = host_of(url) != host
                        continue
                    content = await self._content(site, response, kinds)
            except httpx.HTTPError, ValueError:  # also when the laptop is offline
                self._trouble(site, host)
                raise Later from None
            site.refusals = site.troubles = 0
            return content, url
        raise Refused

    # ---------------------------------------------- links that Google hides
    async def _find(
        self, client: httpx.AsyncClient, site: _Site, row: asyncpg.Record
    ) -> str | None:
        """The address of the article, from the lists of its website. None when it is not there."""
        news_id = row["id"]
        try:
            if site.titles_until <= time.monotonic():
                await self._load_lists(client, site, row["site"])
        except Later:
            self._tries[news_id] += 1
            if self._tries[news_id] >= TRIES:
                await self._give_up([news_id])
            return None
        url = site.titles.get(article_links.key(row["title"]))
        if url is None and site.lists and site.titles_at < row["published_at"] + LISTED_LATE:
            self._later[news_id] = site.titles_until
        elif url is None:
            await self._give_up([news_id])
        return url

    async def _load_lists(self, client: httpx.AsyncClient, site: _Site, home: str) -> None:
        if site.lists is None or site.lists_until <= time.monotonic():
            site.lists = await self._lists(client, site, home)
            site.lists_until = time.monotonic() + CLOSED
        titles = {}
        for address in site.lists:
            text = await self._list(client, address)
            titles |= await asyncio.to_thread(article_links.read_list, text)
        site.titles, site.titles_at = titles, datetime.now(UTC)
        site.titles_until = time.monotonic() + LISTED

    async def _lists(self, client: httpx.AsyncClient, site: _Site, home: str) -> list[str]:
        try:
            page, home = await self._load(client, home)
        except Refused:
            page = ""
        if site.robots is None:
            return []
        found, others = article_links.news_sitemaps(site.robots)
        if not found:
            for address in others:
                found += article_links.inner(await self._list(client, address))
        return list(dict.fromkeys(found + article_links.feeds(page, home)))

    async def _list(self, client: httpx.AsyncClient, address: str) -> str:
        try:
            return (await self._load(client, address, ("xml", "rss", "text/plain")))[0]
        except Refused:
            return ""

    @staticmethod
    async def _wait_for(site: _Site) -> None:
        """Links of others can lead to a website that was just asked."""
        now = time.monotonic()
        at = max(now, site.ready_at)
        site.ready_at = at + PAUSE
        await asyncio.sleep(at - now)

    async def _content(self, site: _Site, response: httpx.Response, kinds: tuple[str, ...]) -> str:
        host, status = host_of(str(response.url)), response.status_code
        if status == 429 or status >= 500:
            self._trouble(site, host, refused=status == 429)
            raise Later
        if status in (401, 402, 403):
            site.refusals += 1
            if site.refusals >= REFUSALS:
                self._close(site, host)
            raise Refused
        kind = response.headers.get("content-type", kinds[0])
        if status != 200 or not any(k in kind for k in kinds):
            raise Refused
        parts, size = [], 0
        async for part in response.aiter_bytes():
            parts.append(part)
            size += len(part)
            if size > LONGEST_PAGE:
                raise Refused
        content = b"".join(parts)
        try:
            return content.decode(response.charset_encoding or "utf-8", "replace")
        except LookupError:  # the website names an encoding that does not exist
            return content.decode("utf-8", "replace")

    def _trouble(self, site: _Site, host: str, *, refused: bool = False) -> None:
        site.troubles += 1
        site.ready_at = time.monotonic() + min(BUSIEST, BUSY * 2 ** (site.troubles - 1))
        if refused and site.troubles >= TROUBLES:
            self._close(site, host)

    @staticmethod
    def _close(site: _Site, host: str) -> None:
        site.refusals = site.troubles = 0
        site.closed_until = time.monotonic() + CLOSED
        log.info("%s does not let programs read its articles", host)

    async def _allows(self, client: httpx.AsyncClient, site: _Site, url: str) -> bool:
        if site.robots is None or site.robots_until < time.monotonic():
            parts = urlsplit(url)
            if not await self._is_public(parts.hostname or ""):
                raise Refused
            robots = RobotFileParser()
            response = await client.get(
                f"{parts.scheme}://{parts.netloc}/robots.txt", follow_redirects=True
            )
            if response.status_code in (401, 403) or response.status_code >= 500:
                robots.disallow_all = True
            elif response.status_code >= 400:
                robots.allow_all = True
            else:
                robots.parse(response.text.splitlines())
                robots.modified()  # or an empty file would forbid everything
            site.robots, site.robots_until = robots, time.monotonic() + CLOSED
        return site.robots.can_fetch(ROBOT, url)

    # -------------------------------------------------------------- saving
    async def _save(self, row: asyncpg.Record, found: _Found) -> None:
        page, news_id = found.page, row["id"]
        db = self._database.pool
        better = page.text is not None and len(page.text) > row["letters"]
        if not better and not page.author:
            await self._give_up([news_id])
            return
        publisher, through = row["publisher"], None
        if row["source_api"] in GO_BETWEENS and page.site:
            known = publisher or ""
            if not _same(known, page.site) and not _same(known, host_of(found.url)):
                through = known or None
            publisher = page.site
        url = clean_url(found.url)
        async with db.acquire() as connection, connection.transaction():
            await connection.execute(
                "UPDATE news SET fetched_at = now(), body = coalesce($2, body), whole = $3,"
                " author = coalesce(author, $4), publisher = $5, found_through = $6,"
                " url = CASE WHEN $7 <> '' AND NOT EXISTS (SELECT FROM news WHERE url = $7)"
                "  THEN $7 ELSE url END WHERE id = $1",
                news_id,
                page.text if better else None,
                better and not page.closed,
                page.author,
                publisher,
                through,
                url if len(url) <= news_sources.LONGEST_URL else "",
            )
            if better:  # the article can name more instruments than the headline
                tags = news_tags.tag(
                    row["title"],
                    page.text,
                    set(),
                    await self._collector.watched(),
                    row["source_api"],
                    row["crypto"],
                )
                await save_tags(connection, news_id, tags)
        self._show(now=datetime.now(UTC) - row["published_at"] < NEW)

    def _show(self, *, now: bool = False) -> None:
        self._unshown = True
        if now or time.monotonic() - self._shown_at >= SHOW_SECONDS:
            self._shown_at, self._unshown = time.monotonic(), False
            self._collector.version += 1

    async def _share(self) -> None:
        """Gives the text of one website to the others with the same story."""
        if time.monotonic() - self._shared_at < SHARE_SECONDS:
            return
        self._shared_at = time.monotonic()
        changed = await self._database.pool.execute(
            "WITH told AS (SELECT id, story FROM news WHERE story IS NOT NULL"
            "  UNION SELECT story, story FROM news WHERE story IS NOT NULL),"
            " texts AS (SELECT DISTINCT ON (told.story) told.story, n.id"
            "  FROM told JOIN news n USING (id) WHERE n.whole"
            "  ORDER BY told.story, length(n.body) DESC)"
            " UPDATE news n SET text_of = texts.id FROM told JOIN texts USING (story)"
            " WHERE n.id = told.id AND NOT n.whole AND n.text_of IS NULL"
            " AND n.fetched_at IS NOT NULL"
        )
        if changed != "UPDATE 0" or self._unshown:
            self._show()


FIELDS = (
    "SELECT id, title, coalesce(length(body), 0) AS letters, url, publisher, source_api,"
    " crypto, published_at, raw->>'site' AS site FROM news"
)
