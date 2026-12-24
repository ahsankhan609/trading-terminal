import asyncio
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import httpx
import pytest

from macro_terminal import news, news_tags
from macro_terminal.news_sources import (
    Feeds,
    Item,
    Pages,
    Source,
    SourceFailed,
    clean_url,
    finnhub,
    google,
    marketaux,
    plain_text,
    read_feed,
)
from macro_terminal.news_tags import Known, google_query, is_crypto, is_junk, is_urgent, tag

NOW = datetime(2026, 12, 24, 17, tzinfo=UTC)
WATCHLIST = [
    Known(n, symbol, name, kind)
    for n, (symbol, name, kind) in enumerate(
        [
            ("GOLD", "Gold", "metal"),
            ("SILVER", "Silver", "metal"),
            ("BRENT", "Brent crude oil", "energy"),
            ("US100", "US Tech 100", "index"),
            ("US500", "US 500", "index"),
            ("DXY", "US dollar index", "index"),
            ("US10Y", "US 10-year yield", "rate"),
            ("EURUSD", "Euro / US dollar", "fx"),
            ("USDJPY", "US dollar / Yen", "fx"),
            ("EURJPY", "Euro / Yen", "fx"),
            ("AUDUSD", "Australian Dollar vs US Dollar", "fx"),
            ("NVDA", "NVIDIA Corp (NVDA.NAS)", "stock"),
            ("BTCUSD", "Bitcoin vs US Dollar", "crypto"),
        ]
    )
]


def symbols(title, body=None, tickers=(), source=""):
    found = tag(title, body, set(tickers), WATCHLIST, source, is_crypto(title, body))
    return {WATCHLIST[i].symbol for i in found}


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Gold Price Forecast: XAU/USD holds $3,600", {"GOLD"}),
        ("Team wins gold medal in relay", set()),
        ("Oil slides after Iran remarks", {"BRENT"}),
        ("Olive oil prices rise", set()),
        ("Australian dollar jumps after jobs data", {"AUDUSD"}),
        ("New Zealand dollar slips", set()),
        ("Dollar holds firm on sticky inflation", {"DXY"}),
        ("Bank of Japan weighs next rate hike", {"USDJPY", "EURJPY"}),
        ("EUR/USD steady near 1.07", {"EURUSD"}),
        ("Wall Street Journal wins award", set()),
        ("S&P 500 closes at a record", {"US500", "US100"}),
        ("Firm receives Nasdaq deficiency notice", set()),
        ("He is fed up with euro 2028 tickets", set()),
        ("Treasury yields climb", {"US10Y"}),
        ("NVIDIA unveils a new chip", {"NVDA"}),
        ("Another setback for Nvidia's chips", {"NVDA"}),
        ("Bitcoin nears $50K", {"BTCUSD"}),
        ("BTC slips below $48,000", {"BTCUSD"}),
        ("Bitcoin Price Forecast: BTC-USD at $49,404", {"BTCUSD"}),
    ],
)
def test_the_headline_says_which_instruments(title, expected):
    assert symbols(title) == expected


@pytest.mark.parametrize(
    ("symbol", "name", "kind", "title", "expected"),
    [
        ("GOOG.NAS-24", "Alphabet Inc C  24/5 CFD", "stock", "Google wins in court", True),
        ("META.NAS-24", "Meta Platforms Inc 24/5 CFD", "stock", "Meta cuts jobs", True),
        ("GTLB.NAS-24", "GITLAB INC-CL A 24/5 CFD", "stock", "GitLab jumps", True),
        ("MCD.NYSE", "McDonald's Corp CFD", "stock", "McDonald’s sales rise", True),
        ("T.NYSE", "AT&T Inc CFD", "stock", "AT&T raises its dividend", True),
        ("TSM.NYSE-24", "Taiwan Semiconductor Mfg. Co. Ltd. 24/5 CFD", "stock", "TSMC up", True),
        ("TSM.NYSE-24", "Taiwan Semiconductor Mfg. Co. Ltd. 24/5 CFD", "stock", "Taiwan votes", 0),
        ("AAPL.NAS", "Apple Inc CFD", "stock", "An apple a day", False),
        ("V.NYSE", "Visa Inc CFD", "stock", "Visa rules for students change", False),
        ("V.NYSE", "Visa Inc CFD", "stock", "Visa stock hits a record", True),
        ("F.NYSE", "Ford Motor Co CFD", "stock", "Buy these two (NYSE: F) now", True),
        ("STRV.NAS", "Strive Inc CFD", "stock", "Strive for less, says a coach", False),
        ("STRV.NAS", "Strive Inc CFD", "stock", "Strive shares jump", True),
        ("SOXX.NAS", "iShares Semiconductor ETF CFD", "stock", "iShares bitcoin fund grows", False),
        ("USB.NYSE", "US Bancorp CFD", "stock", "US stocks rise", False),
        ("NEARUSD", "NEAR Protocol (USD)", "crypto", "Bitcoin is near its high", False),
        ("NEARUSD", "NEAR Protocol (USD)", "crypto", "Bitcoin and NEAR rally", True),
        ("1000xSHIB", "Shiba Inu (USD)", "crypto", "Crypto: Shiba Inu burns tokens", True),
        ("XAUJPY", "Gold vs Japanese Yen", "metal", "Gold falls", True),
        ("WTI_H7", "US Crude Oil -March 27 CFD", "energy", "Oil slides", True),
        ("UST10Y_H7", "US T-Note 10 YR-March 27 CFD", "other", "Treasury yields climb", True),
        ("Coffee_H7", "Coffee C -March 27 CFD", "other", "Arabica at a record", True),
        ("DE40", "Germany 40 Index", "index", "DAX closes higher", True),
        ("USDMXN", "US Dollar vs Mexican Peso", "fx", "Mexican peso slides", True),
        ("SPY.US", "SPDR S&P 500 ETF Trust CFD", "stock", "S&P 500 at a record", True),
        ("Boom1000", "Boom1000", "other", "House prices boom", False),
    ],
)
def test_names_that_newspapers_use(symbol, name, kind, title, expected):
    known = [Known(1, symbol, name, kind)]
    assert bool(tag(title, None, set(), known, "", is_crypto(title, None))) == bool(expected)


def test_names_that_the_user_added():
    known = [Known(1, "GOLD", "Gold", "metal", ("Barrick", "GLD"))]
    assert tag("Barrick opens a mine", None, set(), known)
    assert tag("GLD sees inflows", None, set(), known)
    assert tag("Gold falls", None, set(), known)
    assert not tag("Team wins the cup", None, set(), known)
    assert '"Barrick"' in google_query(known[0])
    assert known[0].found_by == ["gold", "bullion", "XAU"]


def test_a_word_in_the_text_counts_only_when_it_comes_back():
    assert symbols("Markets today", "Gold rose.") == set()
    assert symbols("Markets today", "Gold rose. Gold is up. More gold.") == {"GOLD"}


def test_tickers_find_shares():
    assert symbols("Chip maker rises", tickers=["NVDA"]) == {"NVDA"}
    assert symbols("Chip maker (NASDAQ: NVDA) rises") == {"NVDA"}


def test_a_central_bank_is_tagged_only_when_it_is_about_policy():
    assert symbols("Monetary policy decisions", source="ecb") == {"EURUSD", "EURJPY"}
    assert symbols("Bank of Japan Accounts (December 10)", source="boj") == set()


@pytest.mark.parametrize(
    ("title", "source", "urgent"),
    [
        ("Fed raises rates by 25 basis points", "", True),
        ("US CPI rises 3.4% in November", "", True),
        ("Inflation gauge closely watched by Fed rises 3.4% year over year", "", True),
        ("Will the Fed raise rates by 25 basis points?", "", False),
        ("US CPI preview: 3.4% expected", "", False),
        ("Mortgage rates fall to 6.9%", "", False),
        ("Federal Reserve issues FOMC statement", "fed", True),
        ("Monetary policy decisions", "ecb", True),
        ("Philip R. Lane: The December 2026 monetary policy decision", "ecb", False),
    ],
)
def test_urgent(title, source, urgent):
    assert is_urgent(title, source) is urgent


def test_junk():
    assert is_junk("Gold Rate Today in Nagaur : 22 & 24 Carat")
    assert is_junk("VANTAGE:XAUUSD Chart Image by someone")
    assert is_junk("XRP price at Dec 24, 2026 at 1pm EST Crypto Prediction Market")
    assert not is_junk("Gold falls as the dollar gains")


def test_google_queries():
    queries = {i.symbol: google_query(i) for i in WATCHLIST}
    assert queries["EURUSD"] == '"EUR/USD" OR EURUSD OR ECB'
    assert queries["NVDA"] == '"NVIDIA stock" OR "NVIDIA shares"'
    assert queries["BTCUSD"] == '"Bitcoin"'


def test_html_becomes_text():
    html = "<p>One&nbsp;&amp;\n two.</p><script>bad()</script><ul><li><p>A</p></li><li>B</li></ul>"
    assert plain_text(html) == "One & two.\n\n• A\n\n• B"
    assert plain_text("<p> </p>") is None


def test_urls():
    assert clean_url("https://a.com/x?id=1&utm_source=feed#c") == "https://a.com/x?id=1"
    assert clean_url("javascript:alert(1)") == ""


RSS = b"""<?xml version="1.0"?><rss xmlns:dc="http://purl.org/dc/elements/1.1/"><channel>
<item><title><![CDATA[S&P 500 up]]></title><link>https://a.com/1</link>
<pubDate>Thu, 24 Dec 2026 16:00:00 +0100</pubDate><dc:creator>Jo</dc:creator>
<category>aapl</category><description>&lt;p&gt;Text.&lt;/p&gt;</description></item>
<item><title>Later</title><link>https://a.com/2</link><pubDate>2027-01-01 10:00:00</pubDate>
<author>Reuters</author><description>Later.</description></item>
<item><title>No link</title></item></channel></rss>"""


def test_a_feed_is_read():
    first, second = read_feed(RSS, "A", NOW)
    assert (first.title, first.body, first.author) == ("S&P 500 up", "Text.", "Jo")
    assert first.published_at == datetime(2026, 12, 24, 15, tzinfo=UTC)
    assert first.tickers == {"AAPL"}
    # A time in the future is a mistake, and a text that only repeats the headline is none.
    assert (second.published_at, second.publisher, second.body) == (NOW, "Reuters", None)
    with pytest.raises(SourceFailed):
        read_feed(b"<html><p>", "A", NOW)


def client(answer):
    return httpx.AsyncClient(transport=httpx.MockTransport(answer))


async def test_a_feed_that_did_not_change_is_not_read_again():
    def answer(request):
        if request.headers.get("If-None-Match") == "v1":
            return httpx.Response(304)
        return httpx.Response(200, content=RSS, headers={"ETag": "v1"})

    read = Feeds("A", "https://a.com/feed")
    async with client(answer) as c:
        assert len(await read(c, "")) == 2
        assert await read(c, "") == []


async def test_google_headlines_lose_the_publisher():
    feed = (
        b"<rss><item><title>Gold falls - Reuters</title><link>https://n.com/1</link>"
        b"<source>Reuters</source><description>Gold falls Reuters</description></item></rss>"
    )
    async with client(lambda _: httpx.Response(200, content=feed)) as c:
        [item] = await google(c, "gold", "3h")
    assert (item.title, item.publisher, item.body) == ("Gold falls", "Reuters", None)


async def test_google_is_asked_about_a_few_instruments_at_a_time(database):
    asked = []

    def answer(request):
        asked.append(request.url.params["q"])
        return httpx.Response(200, content=b"<rss/>")

    collector = news.News(database)
    count = await database.pool.fetchval("SELECT count(*) FROM instruments WHERE in_watchlist")
    turns = -(-(count + 1) // news.AT_ONCE)  # one more for crypto, which needs no instrument
    collector._ask_for_older_crypto = nothing_older
    async with client(answer) as c:
        for _ in range(2 * turns + 1):
            await collector._ask_google(c)
    assert all(q.endswith("when:1d") for q in asked[:turns])
    again = [q.removesuffix("when:3h") for q in asked[turns:]]
    assert again[:turns] == [q.removesuffix("when:1d") for q in asked[:turns]]
    assert again[turns] == again[0]  # and then from the start
    assert '"Bitcoin"' in asked[0]


async def nothing_older(_client):
    return False


async def test_older_crypto_news_is_loaded_day_by_day(database):
    asked = []

    def answer(request):
        asked.append(request.url.params["q"])
        return httpx.Response(200, content=b"<rss/>")

    collector = news.News(database)
    async with client(answer) as c:
        for _ in range(70):
            await collector._ask_google(c)
    days = [q.split("after:")[1] for q in asked if "after:" in q]
    assert len(days) == len(set(days)) == 29
    assert days == sorted(days, reverse=True)
    # And not again after a restart.
    asked.clear()
    async with client(answer) as c:
        assert not await news.News(database)._ask_for_older_crypto(c)
    assert asked == []


def page_of_feed(first, hours):
    """Ten items, each this many hours older than the one before."""
    items = b""
    for n in range(first, first + 10):
        when = datetime.now(UTC) - timedelta(hours=hours * n + 1)
        items += (
            f"<item><title>Bitcoin story {n}</title><link>https://c.com/{n}</link>"
            f"<pubDate>{format_datetime(when)}</pubDate></item>"
        ).encode()
    return httpx.Response(200, content=b"<rss>" + items + b"</rss>")


async def test_older_pages_are_loaded_once(database):
    asked = []

    def answer(request):
        asked.append(int(request.url.params["paged"]))
        return page_of_feed(asked[-1] * 10 - 10, 24)

    pages = Pages("C", "https://c.com/feed", pause=0)
    source = Source("c", "C", "", 60, pages, crypto=True)

    async def load():
        asked.clear()
        async with client(answer) as c:
            await news.News(database, (source,))._older_loop(source, pages, c)

    await load()
    assert asked == [2, 3, 4]  # 30 days
    assert len(await news.headlines(database.pool, crypto=True)) == 20
    await load()
    assert asked == [2]  # nothing was missed
    await database.pool.execute("DELETE FROM news WHERE published_at > now() - interval '24 days'")
    await load()
    assert asked == [2, 3]  # only what is missing
    assert len(await news.headlines(database.pool, crypto=True)) == 20


async def test_crypto_news_is_kept_without_an_instrument(database):
    collector = news.News(database)
    await collector.store("google", [item("Ethereum rises", "https://a.com/1")])
    await collector.store("theblock", [item("A new fund opens", "https://a.com/2")])
    await collector.store("fed", [item("Gold falls", "https://a.com/3")])
    found = await news.headlines(database.pool, crypto=True)
    assert {h.title for h in found} == {"Ethereum rises", "A new fund opens"}
    assert await news.headlines(database.pool, crypto=True, watchlist=True) == []


def test_crypto_words():
    assert is_crypto("Stablecoin rules are ready", None)
    assert is_crypto("XRP jumps", None)
    assert not is_crypto("Gold falls", None)
    # Coins with names that mean something else.
    dash = [Known(1, "DASHUSD", "Dash vs US Dollar", "crypto")]
    assert not tag("Shoppers dash for gifts", None, set(), dash, "", False)


async def test_finnhub_and_marketaux():
    def answer(request):
        if request.url.host == "finnhub.io":
            assert request.headers["X-Finnhub-Token"] == "key"
            assert request.url.params["category"] in ("general", "forex", "crypto")
            story = {"headline": "Oil dips - Reuters", "url": "https://r.com/1", "datetime": 1.8e9}
            return httpx.Response(200, json=[story])
        entities = [{"symbol": "AAPL", "type": "equity", "sentiment_score": s} for s in (0.2, 0.4)]
        story = {
            "title": "Apple up",
            "url": "https://m.com/1",
            "published_at": "2026-12-24T14:00:00.000000Z",
            "source": "m.com",
            "entities": entities,
        }
        return httpx.Response(200, json={"data": [story]})

    async with client(answer) as c:
        stories = await finnhub(c, "key")
        assert {(s.title, s.publisher) for s in stories} == {("Oil dips", "Reuters")}
        [apple] = await marketaux(c, "key")
    assert apple.sentiment == pytest.approx(0.3)
    assert apple.tickers == {"AAPL"}


def item(title, url, **more):
    return Item(title, url, datetime.now(UTC) - timedelta(minutes=1), "Someone", **more)


async def test_a_story_is_stored_once_with_its_best_text(database):
    collector = news.News(database)
    assert await collector.store("google", [item("Gold falls!", "https://g.com/1")]) == 1
    better = item("Gold falls", "https://a.com/1", body="All of it.", author="Jo", sentiment=-0.5)
    assert await collector.store("investinglive", [better]) == 0
    [found] = await news.headlines(database.pool)
    assert (found.source, found.url, found.sentiment) == ("investinglive", "https://a.com/1", -0.5)
    assert found.symbols == ["GOLD"]
    story = await news.story(database.pool, found.id)
    assert (story.body, story.author) == ("All of it.", "Jo")
    version = collector.version
    assert await collector.store("investinglive", [better]) == 0
    assert collector.version == version


async def test_what_is_not_stored(database):
    collector = news.News(database)
    old = Item("Gold falls", "https://a.com/1", datetime.now(UTC) - timedelta(days=40), "A")
    await collector.store("fed", [old])
    await collector.store("google", [item("Team wins the cup", "https://a.com/2")])
    assert await news.headlines(database.pool) == []
    await collector.store("cointelegraph", [item("Team wins the cup", "https://a.com/2")])
    assert len(await news.headlines(database.pool)) == 1


async def test_filters_and_pages(database):
    collector = news.News(database)
    titles = ["Gold falls", "Oil rises", "A cup is won", "Fed raises rates by 25 basis points"]
    await collector.store("fxstreet", [item(t, f"https://a.com/{n}") for n, t in enumerate(titles)])

    async def found(**filters):
        return {h.title for h in await news.headlines(database.pool, **filters)}

    assert await found(watchlist=True) == {titles[0], titles[1], titles[3]}
    assert await found(symbol="BRENT") == {"Oil rises"}
    assert await found(urgent=True) == {titles[3]}
    assert await found(search="CUP") == {"A cup is won"}
    assert await found(search="%") == set()
    assert await found(source="fed") == set()
    first = await news.headlines(database.pool, limit=3)
    rest = await news.headlines(database.pool, limit=3, before=first[-1].id)
    assert {h.title for h in first + rest} == set(titles)
    assert len(rest) == 1


async def test_an_added_instrument_gets_its_older_news(database):
    collector = news.News(database)
    await collector.store("benzinga", [item("NVIDIA unveils a new chip", "https://a.com/1")])
    await database.pool.execute(
        "INSERT INTO instruments (symbol, name, asset_class, price_decimals, broker_symbol, feed,"
        " sort_order) VALUES ('NVDA', 'NVIDIA Corp', 'stock', 2, 'NVDA.NAS', 'icmarkets', 99)"
    )
    await collector.tag_added()
    [found] = await news.headlines(database.pool, symbol="NVDA")
    assert found.symbols == ["NVDA"]


async def test_company_news_comes_by_ticker(database):
    await database.pool.execute(
        "INSERT INTO instruments (symbol, name, asset_class, price_decimals, broker_symbol, feed,"
        " sort_order) VALUES ('GAP.NYSE', 'Gap Inc CFD', 'stock', 2, 'GAP.NYSE', 'icmarkets', 99)"
    )
    asked = []

    def answer(request):
        asked.append(dict(request.url.params))
        now = datetime.now(UTC).timestamp()
        titles = ["Gap names a new boss", "Most active shares today"]
        return httpx.Response(
            200,
            json=[
                {"headline": t, "url": f"https://f.com/{n}", "datetime": now - 60}
                for n, t in enumerate(titles)
            ],
        )

    collector = news.News(database)
    # The same story was there already, without knowing which company it is about.
    await collector.store("benzinga", [item("Gap names a new boss", "https://b.com/1")])
    assert await news.headlines(database.pool, symbol="GAP.NYSE") == []
    async with client(answer) as c:
        await collector._ask_about_company(c, "key")
        await collector._ask_about_company(c, "key")  # not again so soon
    assert [a["symbol"] for a in asked] == ["GAP"]
    found = await news.headlines(database.pool, symbol="GAP.NYSE")
    assert [h.title for h in found] == ["Gap names a new boss"]


async def test_added_names_find_stored_news(database):
    collector = news.News(database)
    await collector.store("benzinga", [item("Barrick opens a mine", "https://a.com/1")])
    await news.set_search_names(database.pool, "GOLD", ["Barrick"])
    await collector.tag_added()
    assert len(await news.headlines(database.pool, symbol="GOLD")) == 1
    assert (await news.search_names(database.pool, "GOLD")).own == ["Barrick"]
    await news.set_search_names(database.pool, "GOLD", [])
    await collector.tag_added()
    assert await news.headlines(database.pool, symbol="GOLD") == []
    assert await news.search_names(database.pool, "NOTHING") is None


async def test_a_source_that_fails_says_why_without_its_key(database, caplog):
    async def read(_client, _key):
        raise RuntimeError("https://x.com?api_token=secret-key")

    async def limited(_client, _key):
        raise SourceFailed("The limit is reached.", wait=3600)

    async def fine(_client, _key):
        return [item("Gold falls", "https://a.com/1")]

    collector = news.News(
        database,
        (
            Source("broken", "Broken", "", 60, read),
            Source("limited", "Limited", "", 60, limited),
            Source("fine", "Fine", "", 60, fine),
            Source("keyed", "Keyed", "", 60, fine, key="finnhub"),
            Source("silent", "Silent", "", 60, fine),
        ),
    )
    collector.off = {"silent"}
    task = asyncio.create_task(collector.run())
    async with asyncio.timeout(10):
        while any(s.state == "waiting" for s in collector.status()):
            await asyncio.sleep(0.05)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    states = {s.id: (s.state, s.message) for s in collector.status()}
    assert states == {
        "broken": ("error", "The answer could not be read."),
        "limited": ("error", "The limit is reached."),
        "fine": ("ok", ""),
        "keyed": ("no_key", "Add its API key in Settings."),
        "silent": ("off", ""),
    }
    assert "secret-key" not in caplog.text


def test_every_source_has_its_own_id():
    ids = [s.id for s in news.SOURCES]
    assert len(ids) == len(set(ids))
    assert set(news_tags.OFFICIAL) <= set(ids)
