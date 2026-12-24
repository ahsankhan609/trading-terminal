import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from macro_terminal import ai, news
from macro_terminal.ai import LimitReached, Refused, Unreadable
from macro_terminal.comments import MODELS, Comment, Commenter, ask, is_urdu
from macro_terminal.news_sources import Item

WHY = "فیڈ نے شرح سود بڑھا دی ہے۔"


def reply(comments):
    text = json.dumps({"news": comments})
    steps = [
        {"type": "thought", "signature": "x"},
        {"type": "model_output", "content": [{"type": "text", "text": text}]},
    ]
    return httpx.Response(200, json={"status": "completed", "steps": steps})


def answering(seen, bad=()):
    """Gemini, which cannot read a request that has one of the bad words in it."""

    def handler(request):
        items = json.loads(json.loads(request.content)["input"])["news"]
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
            ]
        )

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setattr(ai.credentials, "read", lambda _p: {"api_key": "secret-key"})


async def rated(database, moods, age=timedelta()):
    """News items with the rating for gold, stored and rated."""
    collector = news.News(database, ())
    items = [
        Item(title, f"https://a.com/{title}", datetime.now(UTC) - age - timedelta(seconds=n), "A")
        for n, title in enumerate(moods)
    ]
    await collector.store("fxstreet", items)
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
    assert seen[1:] == [["Gold falls"], ["Gold BAD"], ["Gold jumps"]]
    commented = [h.title for h in await news.headlines(database.pool) if h.comment]
    assert sorted(commented) == ["Gold falls", "Gold jumps"]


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
