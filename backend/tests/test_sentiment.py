import asyncio
import json
from datetime import UTC, datetime

import httpx
import pytest

from macro_terminal import news, sentiment
from macro_terminal.alerts import Alerts
from macro_terminal.news_sources import Item
from macro_terminal.sentiment import Rater, Refused, ask, subject


@pytest.mark.parametrize(
    ("symbol", "name", "kind", "expected"),
    [
        ("GOLD", "Gold", "metal", "Gold"),
        ("US10Y", "US 10-year yield", "rate", "the yield itself"),
        ("NVDA.NAS", "NVIDIA Corp CFD", "stock", "NVIDIA Corp stock"),
        ("GOOG.NAS-24", "Alphabet Inc C  24/5 CFD", "stock", "Alphabet Inc C stock"),
        ("USDJPY", "US dollar / Yen", "fx", "USDJPY (US dollar against Yen)"),
        ("USDMXN", "US Dollar vs Mexican Peso", "fx", "US Dollar against Mexican Peso"),
        ("US500", "US 500", "index", "the US 500 stock index"),
        ("DXY", "US dollar index", "index", "US dollar index"),
        ("ETHUSD", "Ethereum (USD)", "crypto", "Ethereum"),
    ],
)
def test_instruments_in_words(symbol, name, kind, expected):
    assert expected in subject(symbol, name, kind)
    assert "CFD" not in subject(symbol, name, kind)


def answering(scores, seen=None):
    """Jev, with a score from 0 to 4 for each word that is in the question."""

    def handler(request):
        body = json.loads(request.content)
        if seen is not None:
            seen.append(body)
        answers = {}
        for name, question in body["questions"].items():
            if question["type"] == "noul":
                answers[name] = {"noul": 0.9}
            else:
                found = [s for word, s in scores.items() if word in question["instructions"]]
                answers[name] = {"score": found[0] if found else 2}
        return httpx.Response(200, json={"answers": answers})

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def stored(database, *titles):
    collector = news.News(database, ())
    now = datetime.now(UTC)
    items = [Item(t, f"https://a.com/{n}", now, "A", body="Text.") for n, t in enumerate(titles)]
    assert await collector.store("fxstreet", items) == len(titles)
    return collector


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setattr(sentiment.credentials, "read", lambda _p: {"api_key": "secret-key"})


async def test_each_instrument_has_its_own_sentiment(database, key):
    collector = await stored(database, "Gold falls as the dollar index jumps", "How to cook rice")
    rater, seen = Rater(database, collector), []
    version = collector.version
    async with answering({"Gold": 1, "dollar index": 3.8}, seen) as client:
        await rater._rate_some(client)
        await rater._rate_some(client)  # nothing is left
    assert len(seen) == 2
    assert collector.version == version + 2
    assert rater.status().state == "ok"
    found = {h.title: h for h in await news.headlines(database.pool)}
    gold = found["Gold falls as the dollar index jumps"]
    moods = dict(zip(gold.symbols, gold.moods, strict=True))
    assert moods["GOLD"] == pytest.approx(-0.5)
    assert moods["DXY"] == pytest.approx(0.9)
    assert gold.impact == pytest.approx(0.9)
    assert found["How to cook rice"].sentiment == 0


async def test_stored_news_waits_for_new_news(database, key):
    collector = await stored(database, "Gold falls", "How to cook rice", "How to cook pasta")
    rater, seen = Rater(database, collector), []

    async def rate():
        await rater._rate_some(client)
        return [body["state"].split("\n")[0] for body in seen]

    async with answering({}, seen) as client:
        assert await rate() == ["Gold falls"]
        assert len(await rate()) == 2  # one of the others
        assert len(await rate()) == 2  # and the next one only later
        rater._old_at = 0
        assert len(await rate()) == 3


async def test_an_instrument_that_comes_later_is_rated_too(database, key):
    collector = await stored(database, "Barrick opens a mine")
    rater = Rater(database, collector)
    async with answering({"Gold": 3}) as client:
        await rater._rate_some(client)
        await news.set_search_names(database.pool, "GOLD", ["Barrick"])
        await collector.tag_added()
        assert (await news.headlines(database.pool, symbol="GOLD"))[0].moods == [None]
        await rater._rate_some(client)
    assert (await news.headlines(database.pool, symbol="GOLD"))[0].moods == [0.5]


async def test_an_item_that_cannot_be_rated_is_left_out(database, key):
    collector = await stored(database, "Gold falls", "Silver falls")
    rater, asked = Rater(database, collector), []

    def handler(request):
        text = json.loads(request.content)["state"]
        asked.append(text)
        if text.startswith("Silver"):
            return httpx.Response(422)
        names = json.loads(request.content)["questions"]
        return httpx.Response(200, json={"answers": dict.fromkeys(names, {"score": 1, "noul": 0})})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        for _ in range(3):
            await rater._rate_some(client)
    assert len(asked) == 2


@pytest.mark.parametrize(
    ("code", "headers", "message", "wait"),
    [
        (401, {}, "refused the API key", 3600),
        (404, {}, "not offered any more", 3600),
        (429, {"retry-after": "120"}, "limit is reached", 120),
        (429, {}, "limit is reached", 300),
        (500, {}, "error 500", None),
    ],
)
async def test_refusals(code, headers, message, wait):
    def handler(_request):
        return httpx.Response(code, headers=headers, text="secret-key")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(Refused, match=message) as caught:
            await ask(client, "secret-key", "Gold falls", {})
    assert caught.value.wait == wait
    assert "secret-key" not in str(caught.value)


async def test_without_a_key_or_when_it_is_off_nothing_is_sent(database, monkeypatch):
    monkeypatch.setattr(sentiment.credentials, "read", lambda _p: None)
    collector = await stored(database, "Gold falls")
    rater, seen = Rater(database, collector), []
    async with answering({}, seen) as client:
        await rater._rate_some(client)
    assert rater.status().state == "no_key"
    collector.off = {"sentiment"}
    assert rater.status().state == "off"
    task = asyncio.create_task(rater.run())
    await asyncio.sleep(0.1)
    task.cancel()
    assert not seen


async def test_the_model_decides_what_is_urgent(database, key):
    collector = await stored(database, "BREAKING: Gold falls", "Fed raises rates", "Gold rises")
    impact = {"BREAKING": 0.05, "Fed": 0.9, "Gold": 0.3}

    def handler(request):
        body = json.loads(request.content)
        found = next(v for word, v in impact.items() if body["state"].startswith(word))
        names = body["questions"]
        answers = dict.fromkeys(names, {"score": 2, "noul": found})
        return httpx.Response(200, json={"answers": answers})

    assert {h.title for h in await news.headlines(database.pool, urgent=True)} == {
        "BREAKING: Gold falls",
    }
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        await Rater(database, collector)._rate_some(client)
    urgent = await news.headlines(database.pool, urgent=True)
    assert [h.title for h in urgent] == ["Fed raises rates"]


async def test_urgent_news_is_shown_once(database):
    await stored(database, "BREAKING: Gold falls", "BREAKING: Fed raises rates", "Gold rises")
    waiting = Alerts(database)
    await waiting.look()
    assert waiting.waiting == 0  # the model can still say that it is not urgent
    await database.pool.execute("UPDATE news SET rated_at = now()")
    await waiting.look()
    assert waiting.waiting == 2
    assert len(await waiting.take()) == 2
    assert await waiting.take() == []

    await database.pool.execute("UPDATE news SET alerted_at = NULL")
    await waiting.look()
    assert waiting.waiting == 0  # not again so soon
    later = Alerts(database)
    later.on = False
    assert await later.take() == []
    later.on = True
    await database.pool.execute("UPDATE news SET published_at = now() - interval '1 hour'")
    assert await later.take() == []  # too old
