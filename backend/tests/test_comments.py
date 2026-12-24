import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from macro_terminal import ai, news
from macro_terminal.ai import LimitReached, Refused, Unreadable
from macro_terminal.comments import MODELS, Comment, Commenter, ask, is_urdu
from macro_terminal.news_sources import Item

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
        await database.pool.execute("UPDATE news SET rated_at = now() WHERE title = $1", title)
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
    assert await database.pool.fetchval("SELECT comment_model FROM news WHERE id=$1", gold.id) == (
        MODELS[0].id
    )


async def test_new_news_first_and_stored_news_slowly(database, key):
    old = {f"Gold falls {n}": -0.5 for n in range(7)}
    await rated(database, old, timedelta(days=2))
    await rated(database, {"Gold falls long ago": -0.5}, timedelta(days=8))
    collector = await rated(database, {"Gold jumps": 0.5})
    commenter, seen = Commenter(database, collector), []
    async with answering(seen) as client:
        await commenter.step(client)
        assert seen.pop() == ["Gold jumps"]
        await commenter.step(client)
        assert len(seen.pop()) == 5
        await commenter.step(client)
        assert seen == []  # later
        commenter._old_at.clear()
        await commenter.step(client)
        assert len(seen.pop()) == 2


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
        if body["model"] == MODELS[0].id:
            return httpx.Response(503)
        news_id = json.loads(body["input"])["news"][0]["id"]
        return reply([{"id": news_id, "comment": WHY, "markets": []}])

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        await commenter.step(client)
    assert asked == [m.id for m in MODELS]
    assert await database.pool.fetchval("SELECT comment_model FROM news") == MODELS[1].id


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
        (503, "service_unavailable", Refused, 45),
        (500, "api_error", Refused, None),
        (200, '{"steps": []}', Unreadable, None),
    ],
)
async def test_refusals(code, body, kind, wait):
    transport = httpx.MockTransport(lambda _: httpx.Response(code, text=body + " " * 3))
    async with httpx.AsyncClient(transport=transport) as client:
        with pytest.raises(Refused) as error:
            await ask(client, MODELS[0], "secret-key", [])
    assert type(error.value) is kind
    assert error.value.wait == wait
    assert "secret-key" not in str(error.value)


async def test_a_limit_that_says_how_long():
    answer = httpx.Response(429, headers={"retry-after": "7"}, text="15 requests per minute")
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: answer)) as client:
        with pytest.raises(LimitReached) as error:
            await ask(client, MODELS[0], "secret-key", [])
    assert error.value.wait == 9
