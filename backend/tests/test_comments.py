import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from macro_terminal import ai, news, stories
from macro_terminal.ai_models import GEMMA, JOBS, LIGHT, MODELS
from macro_terminal.ai_use import USE, Busy, LimitReached, Rank, Refused, Unreadable, day_of
from macro_terminal.comments import (
    Comment,
    Commenter,
    LaterCommenter,
    TopCommenter,
    ask,
    is_urdu,
)
from macro_terminal.news_sources import Item


def ai_day():
    return day_of(datetime.now(UTC))


WHY = "فیڈ نے شرح سود بڑھا دی ہے۔"


def reply(comments, link=None):
    text = json.dumps({"news": comments})
    steps = [
        {"type": "thought", "signature": "x"},
        *([{"type": "url_context_result", "result": [{"status": link}]}] if link else []),
        {"type": "model_output", "content": [{"type": "text", "text": text}]},
    ]
    return httpx.Response(200, json={"status": "completed", "steps": steps})


def answering(seen, bad=(), link="success", asked=None):
    """Gemini, which cannot read a request that has one of the bad words in it."""

    def handler(request):
        body = json.loads(request.content)
        items = json.loads(body["input"])["news"]
        links = [i["url"] for i in items if "url" in i]
        assert ("tools" in body) == bool(links)
        if asked is not None:
            asked.extend(links)
        seen.append([i["text"].split("\n")[0] for i in items])
        if any(word in i["text"] for word in bad for i in items):
            return httpx.Response(400, json={"error": {"code": "invalid_request"}})
        return reply(
            [
                {
                    "id": i["id"],
                    "comment": WHY,
                    "markets": [
                        {"symbol": m["symbol"], "comment": f"{m['symbol']} {WHY}"}
                        for m in i["markets"]
                    ],
                }
                for i in items
            ],
            link if links else None,
        )

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setattr(ai.credentials, "read", lambda _p: {"api_key": "secret-key"})


GOOGLE = "https://news.google.com/rss/articles/"  # these links are never opened


async def rated(database, moods, age=timedelta(), url=GOOGLE, source="fxstreet", text=None):
    """News items with the rating for gold, stored and rated."""
    collector = news.News(database, ())
    items = [
        Item(title, url + title, datetime.now(UTC) - age - timedelta(seconds=n), "A", body=text)
        for n, title in enumerate(moods)
    ]
    await collector.store(source, items)
    for title, mood in moods.items():
        await database.pool.execute(
            "UPDATE news_instruments SET sentiment = $2"
            " WHERE news_id = (SELECT id FROM news WHERE title = $1)",
            title,
            mood,
        )
        await database.pool.execute(
            "UPDATE news SET rated_at = now(), fetched_at = now(),"
            " rated_from = CASE WHEN whole THEN 'article' ELSE 'headline' END WHERE title = $1",
            title,
        )
    return collector


async def test_only_news_with_a_clear_effect_is_explained_and_only_once(database, key):
    collector = await rated(database, {"Gold falls": -0.5, "Gold is yellow": 0.1})
    commenter, seen = Commenter(database, collector), []
    async with answering(seen) as client:
        await commenter.step(client)
        await commenter.step(client)
        await Commenter(database, collector).step(client)  # after a restart
    assert seen == [["Gold falls"]]
    assert commenter.status().state == "ok"
    found = {h.title: h for h in await news.headlines(database.pool)}
    gold = found["Gold falls"]
    assert gold.comment == WHY
    assert gold.comments[gold.symbols.index("GOLD")] == f"GOLD {WHY}"
    assert found["Gold is yellow"].comment is None
    assert (
        await database.pool.fetchval("SELECT comment_model FROM news WHERE id=$1", gold.id)
        == (LIGHT[0])
    )


async def test_new_news_first_and_older_news_by_another_model(database, key):
    old = ["rubies", "opals", "pearls", "amber", "ivory", "quartz", "topaz"]
    await rated(database, {f"Gold beats {n}": -0.5 for n in old}, timedelta(hours=30))
    await rated(database, {"Gold falls long ago": -0.5}, timedelta(days=3))
    collector = await rated(database, {"Gold jumps": 0.5})
    seen, commenter, later = [], Commenter(database, collector), LaterCommenter(database, collector)
    async with answering(seen) as client:
        await commenter.step(client)
        await commenter.step(client)
        assert seen == [["Gold jumps"]]
        for _ in range(9):
            await later.step(client)
    assert [len(s) for s in seen] == [1] * 8  # Gemma takes them one by one, and not the oldest
    rows = await database.pool.fetch("SELECT comment_model, count(*) FROM news GROUP BY 1")
    assert dict(map(tuple, rows)) == {GEMMA: 7, LIGHT[0]: 1, None: 1}


@pytest.mark.parametrize(
    ("a", "b", "same"),
    [
        ("Gold slides as Fed lifts rates again", "Fed lifts rates again: gold slides - CNBC", True),
        (
            "Oil falls 3% after Trump rules out strikes",
            "Oil falls after Trump rules out strikes",
            True,
        ),
        ("Brent oil closes at $90.80 a barrel", "Brent oil closes at $90.65 a barrel", False),
        ("Why Shopify stock is falling today", "Why SanDisk stock is falling today", False),
        ("Gold rises", "Gold rises", False),  # too short to be sure
    ],
)
def test_only_the_same_story_is_alike(a, b, same):
    assert stories.alike(a, b) == stories.alike(b, a) == same


async def test_an_opened_item_is_explained_at_once(database, key):
    collector = await rated(database, {"Gold falls long ago": -0.5}, timedelta(days=3))
    commenter, seen = Commenter(database, collector), []
    news_id = await database.pool.fetchval("SELECT id FROM news")
    async with answering(seen) as client:
        await commenter.now(client, news_id)
        await commenter.now(client, news_id)  # it is there already
        assert seen == [["Gold falls long ago"]]
        await database.pool.execute("UPDATE news SET commented_at = NULL")
        for model in LIGHT:
            USE._used[ai_day(), model] = 500
            assert USE.closed(MODELS[model], Rank.CLICK).day
        await commenter.now(client, news_id)  # by the third model
    assert await database.pool.fetchval("SELECT comment_model FROM news") == GEMMA


async def test_an_opened_item_follows_when_no_model_was_free(database, key):
    collector = await rated(database, {"Gold falls long ago": -0.5}, timedelta(days=3))
    commenter = Commenter(database, collector)
    news_id = await database.pool.fetchval("SELECT id FROM news")
    busy = httpx.MockTransport(lambda _: httpx.Response(503))
    async with httpx.AsyncClient(transport=busy) as client:
        with pytest.raises(Busy):
            await commenter.now(client, news_id)
    USE._rests.clear()
    async with answering(seen := []) as client:
        await commenter.step(client)
        await commenter.step(client)
    assert seen == [["Gold falls long ago"]]


async def test_a_slow_website_does_not_stop_the_model(database, key):
    collector = await rated(database, {"Gold falls": -0.5}, url="https://slow.com/a")
    commenter = Commenter(database, collector)

    def handler(request):
        if "tools" in json.loads(request.content):
            raise httpx.ReadTimeout("slow")
        return reply([])

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        await commenter.step(client)
    assert USE.closed(MODELS[LIGHT[0]], Rank.OLD) is None
    assert USE.used(MODELS[LIGHT[0]]) == 1


async def test_a_story_of_several_websites_is_explained_once(database, key):
    moods = {
        "ECB likely to pause rate hikes and gold falls, Stournaras says": -0.5,
        "ECB likely to pause rate hikes and gold falls, Stournaras says By Reuters": -0.4,
        "ECB likely to pause rate hikes and gold falls, Stournaras says today": 0.5,
    }
    commenter = Commenter(database, await rated(database, moods, url="https://a.com/"))
    seen = []
    async with answering(seen) as client:
        for _ in range(4):
            await commenter.step(client)
    assert len(seen) == 2  # the third one means the opposite for gold
    first, copy, other = await news.headlines(database.pool)
    assert (copy.comment, copy.comments, copy.comment_from) == (first.comment, first.comments, "A")
    assert first.comment_from is None
    assert other.comment_from is None


async def test_an_item_that_cannot_be_read_does_not_stop_the_others(database, key):
    collector = await rated(database, {"Gold falls": -0.5, "Gold BAD": -0.5, "Gold jumps": 0.5})
    commenter, seen = Commenter(database, collector), []
    async with answering(seen, bad=["BAD"]) as client:
        for _ in range(6):
            await commenter.step(client)
    assert seen[1:] == [["Gold falls"], ["Gold BAD"], ["Gold BAD"], ["Gold jumps"]]
    commented = [h.title for h in await news.headlines(database.pool) if h.comment]
    assert sorted(commented) == ["Gold falls", "Gold jumps"]


async def sources(database):
    rows = await database.pool.fetch("SELECT comment_source FROM news ORDER BY published_at DESC")
    return [r["comment_source"] for r in rows]


@pytest.mark.parametrize(
    ("link", "text", "expected"),
    [
        ("success", None, "article"),
        ("error", None, "headline"),
        ("paywall", "Long summary. " * 20, "summary"),
    ],
)
async def test_the_link_is_read_one_item_at_a_time(database, key, link, text, expected):
    moods = {"Gold falls": -0.5, "Gold jumps": 0.5}
    commenter = Commenter(database, await rated(database, moods, url="https://a.com/", text=text))
    seen, asked = [], []
    async with answering(seen, link=link, asked=asked) as client:
        for _ in range(3):
            await commenter.step(client)
    assert seen == [["Gold falls"], ["Gold jumps"]]
    assert asked == ["https://a.com/Gold falls", "https://a.com/Gold jumps"]
    assert await sources(database) == [expected] * 2


async def test_a_stored_article_needs_no_link(database, key):
    text = "Whole article. " * 500
    collector = await rated(
        database, {"Gold falls": -0.5}, url="https://a.com/", source="benzinga", text=text
    )
    asked = []
    async with answering([], asked=asked) as client:
        await Commenter(database, collector).step(client)
    assert not asked
    assert await sources(database) == ["article"]


async def test_a_website_that_never_opens_is_not_tried_again(database, key):
    moods = {f"Gold falls {n}": -0.5 for n in range(6)}
    commenter = Commenter(database, await rated(database, moods, url="https://closed.com/"))
    seen, asked = [], []
    async with answering(seen, link="error", asked=asked) as client:
        for _ in range(4):
            await commenter.step(client)
    assert len(asked) == 3
    assert len(seen[-1]) == 3  # the others together
    assert await sources(database) == ["headline"] * 6


async def test_a_link_that_takes_too_long_is_left_out(database, key):
    commenter = Commenter(database, await rated(database, {"Gold falls": -0.5}, url="https://a.b/"))
    asked = []

    def handler(request):
        item = json.loads(json.loads(request.content)["input"])["news"][0]
        asked.append("url" in item)
        if "url" in item:
            raise httpx.ReadTimeout("slow")
        return reply([{"id": item["id"], "comment": WHY, "markets": []}])

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        assert await commenter.step(client) == commenter.pause  # the model is not left alone
        await commenter.step(client)
    assert asked == [True, False]
    assert await sources(database) == ["headline"]


async def test_a_direct_link_replaces_the_one_of_google_news(database, key):
    collector = await rated(database, {"Gold falls": -0.5}, source="google")
    commenter, asked = Commenter(database, collector), []
    async with answering([], asked=asked) as client:
        await commenter.step(client)
        assert await sources(database) == ["headline"]
        item = Item("Gold falls", "https://nasdaq.com/1", datetime.now(UTC), "Nasdaq")
        await collector.store("nasdaq", [item])
        await commenter.step(client)
        assert asked == [], "its page is tried first"
        await database.pool.execute("UPDATE news SET fetched_at = now()")
        await commenter.step(client)
    assert asked == ["https://nasdaq.com/1"]
    assert await sources(database) == ["article"]


@pytest.mark.parametrize(
    ("text", "good"),
    [
        (WHY, True),
        ("Fed اور S&P 500 café 5% — “اوپر”", True),
        ("Fed ne sharah-e-sood barha di hai.", False),
        ("کرپ\u09cd\u099f\u09cb مارکیٹ", False),  # Bengali letters inside a word
        ("سونا \u0938\u094b\u0928\u093e", False),
    ],
)
def test_only_urdu_is_kept(text, good):
    assert is_urdu(Comment(id=1, comment=text, markets=[])) is good
    assert is_urdu(Comment(id=1, comment=WHY, markets=[{"symbol": "A", "comment": text}])) is good


async def test_the_second_model_takes_over(database, key):
    commenter = Commenter(database, await rated(database, {"Gold falls": -0.5}))
    asked = []

    def handler(request):
        body = json.loads(request.content)
        asked.append(body["model"])
        if body["model"] == LIGHT[0]:
            return httpx.Response(503)
        news_id = json.loads(body["input"])["news"][0]["id"]
        return reply([{"id": news_id, "comment": WHY, "markets": []}])

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        await commenter.step(client)
    assert asked == list(LIGHT)
    assert await database.pool.fetchval("SELECT comment_model FROM news") == LIGHT[1]


async def test_a_model_at_its_limit_is_no_error(database, key):
    commenter = Commenter(database, await rated(database, {"Gold falls": -0.5}))

    def handler(request):
        if json.loads(request.content)["model"] == LIGHT[0]:
            return httpx.Response(429, text="requests per day, limit: 500")
        raise httpx.ReadError("no answer")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        await commenter.step(client)
    assert (commenter.status().state, commenter.status().message) == ("waiting", ai.BREAK)
    assert commenter.waits_for_limit


async def test_top_news_gets_a_better_comment(database, key):
    collector = await rated(database, {"Fed surprises": -0.9, "Gold moves": 0.3})
    await database.pool.execute(
        "UPDATE news SET comment = 'x', comment_model = $1, commented_at = now(),"
        " urgent = title = 'Fed surprises'",
        LIGHT[0],
    )
    commenter, seen = TopCommenter(database, collector), []
    async with answering(seen) as client:
        await commenter.step(client)
        await commenter.step(client)  # it is done now
    assert seen == [["Fed surprises"]]
    rows = await database.pool.fetch("SELECT comment_model FROM news ORDER BY urgent")
    assert [r[0] for r in rows] == [LIGHT[0], JOBS["top"].models[0]]


async def test_half_of_a_strong_model_is_kept_for_the_reports(database, key):
    first, second = JOBS["top"].models
    collector = await rated(database, {"Fed surprises": -0.9})
    await database.pool.execute("UPDATE news SET urgent = true")
    USE._used[ai_day(), first] = 10  # of 20
    async with answering([]) as client:
        await TopCommenter(database, collector).step(client)
    assert await database.pool.fetchval("SELECT comment_model FROM news") == second
    assert USE.closed(MODELS[first], Rank.NEW).day
    assert USE.closed(MODELS[first], Rank.CLICK) is None


async def test_without_a_key(database, monkeypatch):
    monkeypatch.setattr(ai.credentials, "read", lambda _p: None)
    commenter = Commenter(database, await rated(database, {"Gold falls": -0.5}))
    async with answering([]) as client:
        await commenter.step(client)
    assert commenter.status().state == "no_key"
    assert "Google AI Studio" in commenter.status().message


@pytest.mark.parametrize(
    ("code", "body", "kind", "wait"),
    [
        (400, "API_KEY_INVALID", Refused, 3600),
        (400, "invalid_request", Unreadable, None),
        (401, "authentication", Refused, 3600),
        (404, "model_not_found", Refused, 3600),
        (429, "rate_limit_exceeded", LimitReached, 90),
        (429, "quota_exceeded", LimitReached, 3600),
        (429, "limit: 500 requests per day on Free Tier", LimitReached, 3600),
        (503, "service_unavailable", Busy, 45),
        (500, "api_error", Refused, None),
        (200, '{"steps": []}', Unreadable, None),
    ],
)
async def test_refusals(code, body, kind, wait):
    transport = httpx.MockTransport(lambda _: httpx.Response(code, text=body + " " * 3))
    async with httpx.AsyncClient(transport=transport) as client:
        with pytest.raises(Refused) as error:
            await ask(client, MODELS[LIGHT[0]], "secret-key", [])
    assert type(error.value) is kind
    assert error.value.wait == wait
    assert "secret-key" not in str(error.value)


async def test_a_limit_that_says_how_long():
    answer = httpx.Response(429, headers={"retry-after": "7"}, text="15 requests per minute")
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: answer)) as client:
        with pytest.raises(LimitReached) as error:
            await ask(client, MODELS[LIGHT[0]], "secret-key", [])
    assert error.value.wait == 9


async def test_news_outside_the_watchlist_is_explained_only_when_it_is_opened(database, key):
    collector = await rated(database, {"Broadcom beats": 0.7})
    await database.pool.execute("UPDATE news SET sentiment = 0.7, urgent = true")
    commenter, seen = Commenter(database, collector), []
    news_id = await database.pool.fetchval("SELECT id FROM news")
    async with answering(seen) as client:
        await commenter.step(client)
        await TopCommenter(database, collector).step(client)
        assert not seen
        await database.pool.execute("UPDATE news SET urgent = false")
        await commenter.now(client, news_id)
    assert seen == [["Broadcom beats"]]
