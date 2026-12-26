"""Where news comes from. Every source gives items of the same form.

Checked on 2026-12-24:
- CryptoSlate refuses a second page within about 20 seconds.
- Google News only gives headlines, for personal use in a feed reader. A question every 10 seconds
  was refused after about 20, so it is asked once a minute.
- The free plan of Marketaux allows 100 requests a day, with 3 items each. Finnhub allows 60 a
  minute.
- Tried on 25 December 2026, but not used: Yahoo Finance and The Motley Fool do not allow programs,
  and the articles of CNBC, MarketWatch, BBC and RTTNews could not be opened by the AI model.
- MarketWatch's old feed stopped in June 2025. Stocktwits asks for a robot check, so it is not used.
"""

import re
import xml.etree.ElementTree as ET
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

AGENT = "Mozilla/5.0 (compatible; personal feed reader)"
LONGEST_TEXT = 50_000
LONGEST_URL = 2000  # the database cannot index much more
BLOCKS = {"p", "div", "br", "li", "ul", "ol", "tr", "table", "blockquote", "section"} | {
    f"h{n}" for n in range(1, 7)
}
IGNORED = {"script", "style", "figure", "iframe", "noscript", "svg"}


@dataclass(frozen=True)
class Item:
    title: str
    url: str
    published_at: datetime
    publisher: str
    author: str | None = None
    body: str | None = None
    sentiment: float | None = None
    tickers: frozenset[str] = frozenset()
    crypto: bool = False  # the source says so
    raw: dict = field(default_factory=dict)


class SourceFailed(Exception):
    """The message is written for the user. `wait` is in seconds, for a limit that was reached."""

    def __init__(self, message: str, wait: float | None = None) -> None:
        super().__init__(message)
        self.wait = wait


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._ignored = 0

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in IGNORED:
            self._ignored += 1
        elif tag in BLOCKS:
            self.parts.append("\n• " if tag == "li" else "\n\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in IGNORED:
            self._ignored = max(0, self._ignored - 1)
        elif tag in BLOCKS and tag != "br":
            self.parts.append("\n" if tag == "li" else "\n\n")

    def handle_data(self, data: str) -> None:
        if not self._ignored:
            self.parts.append(re.sub(r"\s+", " ", data))


def plain_text(html: str | None) -> str | None:
    """The text of a piece of HTML, with an empty line between paragraphs."""
    if not html:
        return None
    parser = _Text()
    parser.feed(html)
    parser.close()
    text = "".join(parser.parts).replace("\xa0", " ")
    text = re.sub(r"•\s+", "• ", re.sub(r" *\n *", "\n", re.sub(r"[ \t]+", " ", text)))
    return re.sub(r"\n{3,}", "\n\n", text).strip()[:LONGEST_TEXT] or None


# WordPress adds this below every article.
FOOTER = re.compile(r"\s*The post .{1,300} (?:appeared first|first appeared) on .{1,80}$", re.S)


def _one_line(text: str | None) -> str:
    return re.sub(r"\s+", " ", plain_text(text) or "")


def clean_url(url: str) -> str:
    """Without the parts that only say where the reader came from."""
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https"):
        return ""
    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.startswith("utm_") and k != "feed_item_type"
    ]
    return urlunsplit(parts._replace(query=urlencode(query), fragment=""))


def read_time(text: str | None) -> datetime | None:
    text = (text or "").strip()
    for parse in (parsedate_to_datetime, datetime.fromisoformat):
        try:
            found = parse(text)
        except ValueError, TypeError, IndexError:
            continue
        return (found if found.tzinfo else found.replace(tzinfo=UTC)).astimezone(UTC)
    return None


def _name(element: ET.Element) -> str:
    return element.tag.rpartition("}")[2]


def read_feed(content: bytes, publisher: str, now: datetime) -> list[Item]:
    """The items of an RSS or RDF feed. Those that are not complete are left out."""
    try:
        root = ET.fromstring(content)  # noqa: S314 - expat stops entity bombs, and loads nothing
    except ET.ParseError:
        raise SourceFailed("The answer could not be read.") from None
    items = []
    for entry in (e for e in root.iter() if _name(e) == "item"):
        parts: dict[str, str] = {}
        categories, raw = [], {}
        for child in entry:
            text = (child.text or "").strip()
            if _name(child) == "source" and child.get("url"):
                raw["site"] = child.get("url")
            if _name(child) == "category":
                categories.append(text)
            elif text:
                parts.setdefault(_name(child), text)
        title = re.sub(r"^\d{4}-\d\d-\d\d - ", "", _one_line(parts.get("title")))
        url = clean_url(parts.get("link") or "")
        if not title or not url or len(url) > LONGEST_URL:
            continue
        time = read_time(parts.get("pubDate") or parts.get("date")) or now
        body = plain_text(parts.get("encoded") or parts.get("description"))
        body = FOOTER.sub("", body or "") or None
        if body and body.rstrip(".") == title.rstrip("."):
            body = None
        author = parts.get("creator") or parts.get("author")
        by_reuters = author == "Reuters"
        items.append(
            Item(
                title=title,
                url=url,
                published_at=min(time, now),
                publisher=parts.get("source") or ("Reuters" if by_reuters else publisher),
                author=None if by_reuters or author == publisher else author,
                body=body,
                tickers=frozenset(c.upper() for c in categories if re.fullmatch(r"[a-z.]{1,6}", c)),
                raw=raw | ({"categories": categories} if categories else {}),
            )
        )
    return items


def _check(response: httpx.Response) -> None:
    status = response.status_code
    if status in (401, 403):
        raise SourceFailed("The source refused the request.", wait=1800)
    if status in (402, 429):
        raise SourceFailed("The limit of requests is reached. It tries again later.", wait=3600)
    if status != 200:
        raise SourceFailed(f"The source answered with an error (HTTP {status}).")


class Feeds:
    """RSS feeds of one publisher. One that did not change is not downloaded again."""

    def __init__(self, publisher: str, *urls: str) -> None:
        self.publisher = publisher
        self.urls = urls
        self._versions: dict[str, dict[str, str]] = {}

    async def __call__(self, client: httpx.AsyncClient, _key: str) -> list[Item]:
        items = []
        for url in self.urls:
            response = await client.get(url, headers=self._versions.get(url))
            if response.status_code == 304:
                continue
            _check(response)
            items += read_feed(response.content, self.publisher, datetime.now(UTC))
            known = {
                "If-None-Match": response.headers.get("etag"),
                "If-Modified-Since": response.headers.get("last-modified"),
            }
            self._versions[url] = {k: v for k, v in known.items() if v}
        return items


class Pages(Feeds):
    """A feed whose older items are on its next pages."""

    def __init__(self, publisher: str, url: str, pause: float = 3) -> None:
        """`pause` is the seconds between two pages."""
        super().__init__(publisher, url)
        self.pause = pause

    async def page(self, client: httpx.AsyncClient, number: int) -> list[Item]:
        """Nothing when there are no older ones."""
        response = await client.get(self.urls[0], params={"paged": number})
        if response.status_code == 404:
            return []
        _check(response)
        return read_feed(response.content, self.publisher, datetime.now(UTC))


async def google(client: httpx.AsyncClient, query: str, period: str) -> list[Item]:
    """`period` is such as when:3h, or after:2026-12-01 before:2026-12-02."""
    response = await client.get(
        "https://news.google.com/rss/search",
        params={"q": f"({query}) {period}", "hl": "en-US", "gl": "US", "ceid": "US:en"},
    )
    _check(response)
    items = []
    for item in read_feed(response.content, "Google News", datetime.now(UTC)):
        # The headline ends with the publisher, and the text only repeats it.
        title = item.title.removesuffix(f" - {item.publisher}").removesuffix(" By Investing.com")
        publisher = item.publisher.removeprefix("www.")
        items.append(Item(title, item.url, item.published_at, publisher, raw=item.raw))
    return items


def _json(response: httpx.Response) -> object:
    _check(response)
    try:
        return response.json()
    except ValueError:
        raise SourceFailed("The answer could not be read.") from None


async def finnhub(client: httpx.AsyncClient, key: str) -> list[Item]:
    items = []
    for category in ("general", "forex", "crypto"):
        response = await client.get(
            "https://finnhub.io/api/v1/news",
            params={"category": category},
            headers={"X-Finnhub-Token": key},
        )
        items += _finnhub_items(_json(response), crypto=category == "crypto")
    return items


async def finnhub_company(
    client: httpx.AsyncClient, key: str, ticker: str, days: int
) -> list[Item]:
    """What Finnhub has about one American company: up to 250, the newest first."""
    today = datetime.now(UTC).date()
    response = await client.get(
        "https://finnhub.io/api/v1/company-news",
        params={
            "symbol": ticker,
            "from": str(today - timedelta(days=days)),
            "to": str(today + timedelta(days=1)),
        },
        headers={"X-Finnhub-Token": key},
    )
    return _finnhub_items(_json(response), tickers=frozenset({ticker}))


def _repaired(summary: str | None) -> str | None:
    """Finnhub's summaries lost their line ends, and some have a space inside of a number."""
    if not summary:
        return summary
    summary = re.sub(r"^(Key (?:Takeaways|Points|Highlights))[:\s]*(?=[A-Z0-9])", r"\1: ", summary)
    return re.sub(r"(?<=\d\.) (?=\d+(?:%| ?(?:trillion|billion|million)\b))", "", summary)


def _finnhub_items(
    answer: object, *, crypto: bool = False, tickers: frozenset[str] = frozenset()
) -> list[Item]:
    items = []
    for a in answer:
        title, url = _one_line(a.get("headline")), clean_url(a.get("url") or "")
        if title and url and len(url) <= LONGEST_URL:
            publisher = a.get("source") or "Finnhub"
            if title.endswith(" - Reuters"):
                title, publisher = title.removesuffix(" - Reuters"), "Reuters"
            items.append(
                Item(
                    title=title,
                    url=url,
                    published_at=datetime.fromtimestamp(a["datetime"], UTC),
                    publisher="investingLive" if publisher == "Forexlive" else publisher,
                    body=_repaired(plain_text(a.get("summary"))),
                    tickers=tickers,
                    crypto=crypto,
                    raw={"id": a.get("id"), "category": a.get("category")},
                )
            )
    return items


async def marketaux(client: httpx.AsyncClient, key: str) -> list[Item]:
    # Without "sort" it starts with the best match, which can be years old.
    response = await client.get(
        "https://api.marketaux.com/v1/news/all",
        params={
            "language": "en",
            "limit": 3,
            "sort": "published_at",
            "search": 'gold | oil | dollar | "federal reserve" | "S&P 500" | nasdaq | yen | euro',
            "api_token": key,
        },
    )
    items = []
    for a in _json(response).get("data", []):
        title, url = _one_line(a.get("title")), clean_url(a.get("url") or "")
        time = read_time(a.get("published_at"))
        if not title or not url or len(url) > LONGEST_URL or time is None:
            continue
        entities = a.get("entities") or []
        scores = [e["sentiment_score"] for e in entities if e.get("sentiment_score") is not None]
        items.append(
            Item(
                title=title,
                url=url,
                published_at=time,
                publisher=a.get("source") or "Marketaux",
                body=plain_text(a.get("description") or a.get("snippet")),
                sentiment=max(-1.0, min(1.0, sum(scores) / len(scores))) if scores else None,
                tickers=frozenset(e["symbol"] for e in entities if e.get("type") == "equity"),
                raw={"uuid": a.get("uuid"), "entities": entities},
            )
        )
    return items


@dataclass(frozen=True)
class Source:
    id: str
    name: str
    about: str
    every: float  # seconds
    read: Callable[[httpx.AsyncClient, str], Awaitable[list[Item]]] | None  # None: Google
    key: str | None = None  # the provider whose API key it needs
    crypto: bool = False  # all its news is about cryptocurrencies
    full_text: bool = False  # it gives whole articles


INVESTING = "https://www.investing.com/rss/"
NASDAQ = "https://www.nasdaq.com/feed/rssoutbound?category="
SOURCES = (
    Source(
        "fed",
        "Federal Reserve",
        "Official announcements and speeches",
        30,
        Feeds(
            "Federal Reserve",
            "https://www.federalreserve.gov/feeds/press_all.xml",
            "https://www.federalreserve.gov/feeds/speeches.xml",
        ),
    ),
    Source(
        "ecb",
        "European Central Bank",
        "Official announcements, speeches and interviews",
        30,
        Feeds("European Central Bank", "https://www.ecb.europa.eu/rss/press.html"),
    ),
    Source(
        "boe",
        "Bank of England",
        "Official announcements",
        30,
        Feeds("Bank of England", "https://www.bankofengland.co.uk/rss/news"),
    ),
    Source(
        "boj",
        "Bank of Japan",
        "Official announcements",
        60,
        Feeds("Bank of Japan", "https://www.boj.or.jp/en/rss/whatsnew.xml"),
    ),
    Source(
        "snb",
        "Swiss National Bank",
        "Official announcements",
        300,
        Feeds("Swiss National Bank", "https://www.snb.ch/public/en/rss/pressrel"),
    ),
    Source(
        "rba",
        "Reserve Bank of Australia",
        "Official announcements",
        300,
        Feeds("Reserve Bank of Australia", "https://www.rba.gov.au/rss/rss-cb-media-releases.xml"),
    ),
    Source(
        "investinglive",
        "investingLive",
        "Currencies and macro, with the full text",
        60,
        Feeds("investingLive", "https://investinglive.com/feed/"),
        full_text=True,
    ),
    Source(
        "investing",
        "Investing.com",
        "Currencies, commodities, economy and crypto, also from Reuters",
        60,
        Feeds(
            "Investing.com",
            INVESTING + "news_1.rss",
            INVESTING + "news_11.rss",
            INVESTING + "news_14.rss",
            INVESTING + "news_95.rss",
            INVESTING + "news_301.rss",
        ),
    ),
    Source(
        "seekingalpha",
        "Seeking Alpha",
        "Market news, a few minutes old",
        60,
        Feeds("Seeking Alpha", "https://seekingalpha.com/market_currents.xml"),
    ),
    Source(
        "benzinga",
        "Benzinga",
        "Shares and indices, with the full text",
        120,
        Feeds("Benzinga", "https://www.benzinga.com/feed"),
        full_text=True,
    ),
    Source(
        "nasdaq",
        "Nasdaq",
        "Shares, currencies and commodities, also from RTTNews, Zacks and Barchart",
        300,
        Feeds(
            "Nasdaq",
            NASDAQ + "Markets",
            NASDAQ + "Stocks",
            NASDAQ + "Commodities",
            NASDAQ + "Currencies",
        ),
    ),
    Source(
        "wallst247",
        "24/7 Wall St.",
        "Shares and companies",
        300,
        Feeds("24/7 Wall St.", "https://247wallst.com/feed/"),
    ),
    Source(
        "fxempire",
        "FXEmpire",
        "Forecasts for commodities, indices and currencies",
        300,
        Feeds("FXEmpire", "https://www.fxempire.com/api/v1/en/articles/rss/news"),
    ),
    Source(
        "actionforex",
        "Action Forex",
        "Analysis of currencies",
        600,
        Feeds("Action Forex", "https://www.actionforex.com/feed/"),
    ),
    Source(
        "mining",
        "Mining.com",
        "Gold, silver and mines, with the full text",
        600,
        Feeds("Mining.com", "https://www.mining.com/feed/"),
        full_text=True,
    ),
    Source(
        "rigzone",
        "Rigzone",
        "Oil and gas",
        600,
        Feeds("Rigzone", "https://www.rigzone.com/news/rss/rigzone_latest.aspx"),
    ),
    Source(
        "fxstreet",
        "FXStreet",
        "Currencies and gold",
        300,
        Feeds("FXStreet", "https://www.fxstreet.com/rss/news"),
    ),
    Source(
        "oilprice",
        "OilPrice.com",
        "Oil and gas",
        300,
        Feeds("OilPrice.com", "https://oilprice.com/rss/main"),
    ),
    Source(
        "eia",
        "EIA",
        "Official US energy data",
        900,
        Feeds("EIA", "https://www.eia.gov/rss/todayinenergy.xml"),
    ),
    Source(
        "cointelegraph",
        "Cointelegraph",
        "Crypto",
        300,
        Feeds("Cointelegraph", "https://cointelegraph.com/rss"),
        crypto=True,
    ),
    Source(
        "theblock",
        "The Block",
        "Crypto markets and companies",
        120,
        Feeds("The Block", "https://www.theblock.co/rss.xml"),
        crypto=True,
    ),
    Source(
        "decrypt",
        "Decrypt",
        "Crypto",
        300,
        Feeds("Decrypt", "https://decrypt.co/feed"),
        crypto=True,
    ),
    Source(
        "beincrypto",
        "BeInCrypto",
        "Crypto, with the full text",
        300,
        Pages("BeInCrypto", "https://beincrypto.com/feed/"),
        crypto=True,
        full_text=True,
    ),
    Source(
        "cryptoslate",
        "CryptoSlate",
        "Crypto",
        600,
        Pages("CryptoSlate", "https://cryptoslate.com/feed/", pause=60),
        crypto=True,
    ),
    Source(
        "bitcoincom",
        "Bitcoin.com News",
        "Crypto",
        300,
        Pages("Bitcoin.com News", "https://news.bitcoin.com/feed/"),
        crypto=True,
    ),
    Source(
        "cryptonews",
        "Cryptonews",
        "Crypto, with the full text",
        600,
        Pages("Cryptonews", "https://cryptonews.com/news/feed/"),
        crypto=True,
        full_text=True,
    ),
    Source(
        "bitcoinmagazine",
        "Bitcoin Magazine",
        "Bitcoin, with the full text",
        600,
        Pages("Bitcoin Magazine", "https://bitcoinmagazine.com/feed"),
        crypto=True,
        full_text=True,
    ),
    Source(
        "sec",
        "SEC",
        "Official US rules and cases for shares and crypto",
        300,
        Feeds("SEC", "https://www.sec.gov/news/pressreleases.rss"),
    ),
    Source(
        "cftc",
        "CFTC",
        "Official US rules and cases for futures and crypto",
        900,
        Feeds("CFTC", "https://www.cftc.gov/RSS/RSSGP/rssgp.xml"),
    ),
    Source(
        "finnhub",
        "Finnhub",
        "Reuters, Bloomberg and CNBC, and CoinDesk for crypto",
        60,
        finnhub,
        key="finnhub",
    ),
    Source("marketaux", "Marketaux", "Few items, with sentiment", 900, marketaux, key="marketaux"),
    Source(
        "google",
        "Google News",
        "Headlines for each instrument in the watchlist, and crypto",
        60,
        None,
    ),
)
