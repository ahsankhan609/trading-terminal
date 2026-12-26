"""Reading whole articles, and what is made of them. No website is asked."""

import asyncio
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from macro_terminal import ai, article_links, articles, news, news_sources, reading
from macro_terminal.article_page import read_page
from macro_terminal.articles import Reader, never_opens
from macro_terminal.news_links import Index
from macro_terminal.news_sources import Item
from macro_terminal.prices import Offered
from macro_terminal.reading import Watched, key_numbers, marks
from macro_terminal.sentiment import Rater

NOW = datetime.now(UTC)
LONG = "Meta reported sales of $64.6 billion, which is 26% more than a year ago. " * 4


def page_of(text=LONG, *, author="Ann Lee", site="Test Site", head="", extra=""):
    data = {"@type": "NewsArticle", "author": {"@type": "Person", "name": author}}
    return (
        f'<html><head><meta property="og:site_name" content="{site}">'
        f'<script type="application/ld+json">{json.dumps(data)}</script>{head}</head><body>'
        "<nav><p>Home, markets and a long menu that nobody wants to read here.</p></nav>"
        f"<article><h2>Key Takeaways</h2><ul><li>{text}</li></ul><p>{text}</p>{extra}</article>"
        "<footer><p>All rights reserved by a company with a long name.</p></footer></body></html>"
    )


# ------------------------------------------------------------------ the page
def test_only_the_article_is_read():
    page = read_page(page_of(extra="<p>Subscribe to our newsletter for more.</p>"))
    assert (page.author, page.site, page.closed) == ("Ann Lee", "Test Site", False)
    parts = page.text.split("\n\n")
    assert parts[0] == "Key Takeaways", "not joined with the first point"
    assert parts[1].startswith("• Meta")
    assert len(parts) == 3
    assert "menu" not in page.text
    assert "rights" not in page.text


def test_a_page_without_an_article():
    assert read_page("<html><body><p>Please enable JavaScript.</p></body></html>").text is None
    assert read_page("").text is None


def test_a_site_in_front_of_the_author_is_left_out():
    page = read_page(page_of(author="Test Site by Ann Lee"))
    assert page.author == "Ann Lee"


# ------------------------------------------------------------------ the reader
class Web:
    """Websites that answer from a list: a page, a code, an address to go to, or an error."""

    def __init__(self, pages, robots=""):
        self.pages, self.robots, self.asked = pages, robots, []

    def __call__(self, request):
        url = str(request.url)
        if url.endswith("/robots.txt"):
            return httpx.Response(200, text=self.robots)
        self.asked.append(url)
        answer = self.pages.get(url, 404)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, int):
            return httpx.Response(answer)
        if answer.startswith("http"):
            return httpx.Response(302, headers={"location": answer})
        if answer.startswith(("<urlset", "<rss")):
            return httpx.Response(200, text=answer, headers={"content-type": "text/xml"})
        return httpx.Response(200, html=answer)


@pytest.fixture
def quick(monkeypatch):
    for name in (
        "OLD_GAP",
        "QUEUE_SECONDS",
        "PAUSE",
        "OLD_PAUSE",
        "LINK_PAUSE",
        "BUSY",
        "SHARE_SECONDS",
    ):
        monkeypatch.setattr(articles, name, 0.0)


async def read_all(database, items, web, source="finnhub", steps=12):
    collector = news.News(database, ())
    await collector.store(source, items)
    reader = Reader(database, collector)

    async def public(_):
        return True

    reader._is_public = public
    async with httpx.AsyncClient(transport=httpx.MockTransport(web)) as client:
        for _ in range(steps):
            await reader.step(client)
    return reader


def item(title, url, publisher="Yahoo", body="A short summary.", age=timedelta()):
    return Item(title, url, NOW - age, publisher, body=body)


async def rows(database):
    found = await database.pool.fetch("SELECT * FROM news ORDER BY id")
    return {r["title"]: r for r in found}


async def test_an_article_is_read_through_the_link_of_finnhub(database, quick):
    web = Web(
        {"https://finnhub.io/api/news?id=1": "https://site.com/a", "https://site.com/a": page_of()}
    )
    await read_all(database, [item("Meta sells more", "https://finnhub.io/api/news?id=1")], web)
    row = (await rows(database))["Meta sells more"]
    assert row["whole"]
    assert row["fetched_at"]
    assert "$64.6 billion" in row["body"]
    assert (row["publisher"], row["found_through"]) == ("Test Site", "Yahoo")
    assert (row["author"], row["url"]) == ("Ann Lee", "https://site.com/a")
    story = await reading.article(database.pool, None, row["id"])
    assert (story.text, story.readable, story.found_through) == ("article", False, "Yahoo")
    assert story.facts
    assert await news.headlines(database.pool, news.Filter(full_text=True))


async def test_what_is_forbidden_is_not_read(database, quick):
    web = Web(
        {
            "https://finnhub.io/api/news?id=2": "https://finance.yahoo.com/a",
            "https://site.com/private/a": page_of(),
        },
        robots="User-agent: *\nDisallow: /private/",
    )
    items = [
        item("One", "https://finnhub.io/api/news?id=2"),
        item("Two", "https://site.com/private/a"),
        item("Three", "https://www.fool.com/a"),
        item("Four", "https://news.google.com/rss/articles/a"),
    ]
    await read_all(database, items, web)
    assert web.asked == ["https://finnhub.io/api/news?id=2"]
    found = await rows(database)
    assert all(r["fetched_at"] and not r["whole"] for r in found.values())
    assert found["One"]["body"] == "A short summary."
    assert never_opens("uk.finance.yahoo.com")
    assert not never_opens("notyahoo.com")


SITEMAP = """<urlset><url><loc>https://paper.com/a</loc><news:news>
<news:title><![CDATA[Gold&#8217;s price &amp; profit rise]]></news:title></news:news></url>
<url><loc>https://paper.com/none</loc></url></urlset>"""
FEED = """<rss><channel><title>Paper</title><item><title>Gold – it falls</title>
<link>https://paper.com/b</link></item></channel></rss>"""


def test_lists_of_a_website():
    assert article_links.read_list(SITEMAP) == {"gold s price profit rise": "https://paper.com/a"}
    assert article_links.read_list(FEED) == {"gold it falls": "https://paper.com/b"}
    assert article_links.key("Gold's price & profit rise") == "gold s price profit rise"
    many = "<sitemapindex><sitemap><loc>https://p.com/{}.xml</loc></sitemap></sitemapindex>"
    assert article_links.inner(many.format("news-1")) == ["https://p.com/news-1.xml"]
    assert article_links.inner(many.format("pages")) == []
    page = '<link rel="alternate" type="application/rss+xml" href="/feed/">'
    assert article_links.feeds(page, "https://p.com/en") == ["https://p.com/feed/"]


def hidden(title, *, site="https://paper.com", age=timedelta(hours=1)):
    link = f"https://news.google.com/rss/articles/{title}".replace(" ", "")
    return Item(title, link, NOW - age, "Paper", raw={"site": site})


async def test_links_hidden_by_google_are_found(database, quick):
    web = Web(
        {
            "https://paper.com": '<link type="application/rss+xml" href="/feed">',
            "https://paper.com/news.xml": SITEMAP,
            "https://paper.com/feed": FEED,
            "https://paper.com/a": page_of(),
            "https://paper.com/b": page_of(site="Another name"),
        },
        robots="User-agent: *\nAllow: /\nSitemap: https://paper.com/news.xml",
    )
    items = [
        hidden("Gold's price & profit rise"),
        hidden("Gold - it falls"),
        hidden("Gold is not in the lists"),
        hidden("Gold was long ago", age=timedelta(days=4)),
        hidden("Gold on a closed website", site="https://finance.yahoo.com"),
        hidden("Gold in a moment", age=timedelta(minutes=1)),
    ]
    await read_all(database, items, web, source="google")
    found = await rows(database)
    assert [t for t, r in found.items() if r["whole"]] == [items[0].title, items[1].title]
    assert found["Gold - it falls"]["url"] == "https://paper.com/b"
    assert found["Gold - it falls"]["publisher"] == "Paper"
    waits = [t for t, r in found.items() if r["fetched_at"] is None]
    assert waits == ["Gold in a moment"], "it can come into the list later"
    assert len(web.asked) == 5, "the lists are kept for a while"
    # Google finds it again.
    collector = news.News(database, ())
    assert await collector.store("google", [items[0]]) == 0
    assert (await rows(database))[items[0].title]["url"] == "https://paper.com/a"


async def test_websites_without_lists_are_not_asked_again(database, quick):
    web = Web({"https://paper.com": page_of()})
    await read_all(database, [hidden("Gold one"), hidden("Gold two")], web, source="google")
    assert web.asked == ["https://paper.com"]
    assert all(r["fetched_at"] for r in (await rows(database)).values())


@pytest.mark.parametrize("charset", ["utf-8", "utf8mb4", '""'])
async def test_a_page_with_an_unknown_encoding_is_read(charset):
    headers = {"content-type": f"text/html; charset={charset}"}
    request = httpx.Request("GET", "https://a.test/1")
    response = httpx.Response(200, content="5 € more".encode(), headers=headers, request=request)
    reader = Reader(None, None)
    assert await reader._content(articles._Site(), response, ("html",)) == "5 € more"


async def test_the_own_network_is_never_asked():
    assert not await articles._is_public("127.0.0.1")
    assert not await articles._is_public("192.168.1.1")
    assert not await articles._is_public("localhost")


async def test_a_website_that_refuses_is_left_alone(database, quick):
    pages = {f"https://shut.com/{n}": 403 for n in range(6)}
    web = Web(pages)
    await read_all(database, [item(f"News {n}", url) for n, url in enumerate(pages)], web)
    assert len(web.asked) == articles.REFUSALS
    assert all(r["fetched_at"] for r in (await rows(database)).values())


async def test_without_internet_nothing_is_given_up_at_once(database, quick):
    pages = {f"https://site.com/{n}": httpx.ConnectError("offline") for n in range(4)}
    web = Web(pages)
    reader = await read_all(
        database, [item(f"News {n}", url) for n, url in enumerate(pages)], web, steps=2
    )
    assert not any(r["fetched_at"] for r in (await rows(database)).values())
    assert reader._sites["site.com"].closed_until == 0
    web.pages = dict.fromkeys(pages, page_of())
    async with httpx.AsyncClient(transport=httpx.MockTransport(web)) as client:
        for _ in range(4):
            await reader.step(client)
    assert all(r["whole"] for r in (await rows(database)).values())


async def test_websites_are_asked_one_page_at_a_time(database):
    web = Web({f"https://site.com/{n}": page_of() for n in range(3)})
    items = [item(f"News {n}", f"https://site.com/{n}") for n in range(3)]
    await read_all(database, items, web, steps=5)
    assert len(web.asked) == 1, "the next one waits for its turn"


async def test_a_page_behind_a_payment_is_not_a_whole_article(database, quick):
    data = '{"@type": "NewsArticle", "isAccessibleForFree": false}'
    head = f'<script type="application/ld+json">{data}</script>'
    web = Web({"https://site.com/a": page_of(head=head)})
    await read_all(database, [item("Meta sells more", "https://site.com/a")], web)
    row = (await rows(database))["Meta sells more"]
    assert row["body"].startswith("Key Takeaways")
    assert not row["whole"]


async def test_the_same_story_gives_its_text(database, quick):
    items = [
        item("Meta sells more", "https://news.google.com/a", "Paper", body=None),
        item("Meta sells more than before", "https://site.com/a"),
    ]
    collector = news.News(database, ())
    await collector.store("finnhub", items)
    await database.pool.execute(
        "UPDATE news SET story = (SELECT min(id) FROM news) WHERE id > (SELECT min(id) FROM news)"
    )
    await read_all(database, [], Web({"https://site.com/a": page_of()}))
    found = await rows(database)
    first = await reading.article(database.pool, None, found["Meta sells more"]["id"])
    assert first.text == "article"
    assert first.text_from == "Test Site"
    assert "$64.6 billion" in first.body
    assert not found["Meta sells more"]["whole"]


async def test_an_opened_item_is_read_at_once(database, quick, monkeypatch):
    web = Web({"https://site.com/a": page_of()})
    reader = await read_all(database, [item("Meta sells more", "https://site.com/a")], web, steps=0)
    client = httpx.AsyncClient(transport=httpx.MockTransport(web))
    monkeypatch.setattr(reader, "_client", lambda: client)
    [row] = (await rows(database)).values()
    await reader.now(row["id"])
    await reader.now(row["id"])
    assert web.asked == ["https://site.com/a"]


async def test_saved_news_keeps_its_note(database):
    collector = news.News(database, ())
    await collector.store("fxstreet", [item("Gold rises", "https://a.com/1")])
    [first] = await news.headlines(database.pool)
    await news.keep(database.pool, first.id, saved=True, note=" Look at this again ")
    [kept] = await news.headlines(database.pool, news.Filter(saved=True))
    assert kept.saved
    assert (await news.story(database.pool, first.id)).note == "Look at this again"
    await news.keep(database.pool, first.id, saved=False, note=None)
    assert await news.headlines(database.pool, news.Filter(saved=True)) == []
    assert (await news.story(database.pool, first.id)).note, "it is not thrown away"


# ------------------------------------------------------------------ rating it
async def test_rating_waits_for_the_article_and_urgent_news_is_rated_twice(database, monkeypatch):
    monkeypatch.setattr(ai.credentials, "read", lambda _p: {"api_key": "secret-key"})
    collector = news.News(database, ())
    await collector.store(
        "fxstreet",
        [
            item("Gold rises again", "https://a.com/1"),
            item("BREAKING: Fed raises rates", "https://a.com/2"),
        ],
    )
    seen = []

    def model(request):
        body = json.loads(request.content)
        seen.append(body.get("input") or body["state"])
        answers = {
            name: {"noul": 0.9} if q["type"] == "noul" else {"score": 3}
            for name, q in body["questions"].items()
        }
        return httpx.Response(200, json={"answers": answers})

    rater = Rater(database, collector)
    async with httpx.AsyncClient(transport=httpx.MockTransport(model)) as client:
        await rater.step(client)
        assert len(seen) == 1
        assert "BREAKING" in str(seen[0])
        await database.pool.execute(
            "UPDATE news SET whole = true, fetched_at = now(), body = $1", LONG + "The end."
        )
        await rater.step(client)
        await rater.step(client)
    assert len(seen) == 3
    assert all("The end." in str(s) for s in seen[1:])
    assert {r["rated_from"] for r in (await rows(database)).values()} == {"article"}


async def test_the_same_story_needs_one_request(database, monkeypatch):
    monkeypatch.setattr(ai.credentials, "read", lambda _p: {"api_key": "secret-key"})
    collector = news.News(database, ())
    await collector.store(
        "fxstreet",
        [item("Gold rises", "https://a.com/1"), item("Gold rises now", "https://a.com/2")],
    )
    await database.pool.execute(
        "UPDATE news SET fetched_at = now(), whole = title = 'Gold rises', text_of ="
        " CASE WHEN title <> 'Gold rises'"
        "  THEN (SELECT id FROM news WHERE title = 'Gold rises') END,"
        " rated_from = CASE WHEN title = 'Gold rises' THEN 'article' END,"
        " rated_at = CASE WHEN title = 'Gold rises' THEN now() END, sentiment = 0.5, impact = 0.1"
    )
    await database.pool.execute(
        "UPDATE news_instruments SET sentiment = 0.7 WHERE news_id ="
        " (SELECT id FROM news WHERE title = 'Gold rises')"
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: 1 / 0)) as client:
        await Rater(database, collector).step(client)
    other = next(h for h in await news.headlines(database.pool) if h.title == "Gold rises now")
    assert other.rated_from == "article"
    assert dict(zip(other.symbols, other.moods, strict=True))["GOLD"] == pytest.approx(0.7)


# ------------------------------------------------------------------ names and numbers
def offered(symbol, name, kind="stock"):
    return Offered(
        symbol=symbol, label=symbol, source="icmarkets", name=name, asset_class=kind,
        price_decimals=2,
    )  # fmt: skip


INDEX = Index(
    [
        offered("META.NAS", "Meta Platforms Inc CFD"),
        offered("TSLA.NAS", "Tesla Inc CFD"),
        offered("NJR.NYSE", "New Jersey Resources Corp"),
        offered("XAUUSD", "Gold vs US Dollar", "metal"),
    ]
)
MINE = [
    Watched(
        symbol="GOLD",
        broker_symbol="XAUUSD",
        name="Gold",
        asset_class="metal",
        news_names=["bullion"],
    )
]  # noqa: E501


def test_names_are_found_once_in_each_paragraph():
    body = "📈 Tesla and Meta rise. Tesla again.\n\nIn New Jersey, gold and Tesla fall."
    found = marks(INDEX, "Meta stock falls", body, MINE, crypto=False)
    assert [(m.paragraph, m.symbol, m.watched) for m in found] == [
        (-1, "META.NAS", False),
        (0, "TSLA.NAS", False),
        (0, "META.NAS", False),
        (1, "GOLD", True),
        (1, "TSLA.NAS", False),
    ]
    # JavaScript counts the picture as two.
    assert (found[1].start, found[1].end) == (3, 8)


def test_own_names_are_found_without_the_list_of_the_broker():
    [mark] = marks(None, "Bullion and bullion", None, MINE, crypto=False)
    assert (mark.symbol, mark.start) in (("GOLD", 0), ("GOLD", 12))


def test_key_numbers():
    body = (
        "Meta was founded a long time ago in the United States.\n\n"
        "Sales rose 26% to $64.6 billion in the third quarter, the U.S. company said.\n\n"
        "Subscribe for $5 a month to get 20% more of our articles.\n\n"
        "In other words, the 26% to $64.6 billion are a new record for the company."
    )
    assert key_numbers(body) == [
        "Sales rose 26% to $64.6 billion in the third quarter, the U.S. company said."
    ]
    assert key_numbers(None) == []


def test_summaries_of_finnhub_are_repaired():
    [found] = news_sources._finnhub_items(
        [
            {
                "headline": "Meta",
                "url": "https://a.com/1",
                "datetime": 1,
                "summary": "Key TakeawaysAnthropic reached $2. 15 trillion. 12 others did not.",
            }
        ]
    )
    assert found.body == "Key Takeaways: Anthropic reached $2.15 trillion. 12 others did not."


async def test_the_reader_stops_when_it_is_switched_off(database, quick):
    web = Web({"https://site.com/a": page_of()})
    reader = await read_all(database, [item("Meta", "https://site.com/a")], web, steps=0)
    reader._collector.off = {articles.ID}
    task = asyncio.create_task(reader.run())
    await asyncio.sleep(0.2)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert (await reader.status()).state == "off"
    assert not any(r["fetched_at"] for r in (await rows(database)).values())
