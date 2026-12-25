"""What each news item means for each instrument, by free models that answer with numbers.

Gemini Decision 2 of Google AI Studio is asked first, and Jev at OpenCode Zen while it is not there.
Both take the same questions, and may be used with the API key alone. Zen's free chat models may
only be used inside OpenCode, so this does not touch them.
Compared on 25 December 2026 for 76 instruments in 40 items: a correlation of 0.94, and never an
opposite arrow. Google allows 200 requests a minute, 50,000 tokens a minute (one item has about 400)
and 10,000 requests a day. Jev stopped after about 1,000 requests in two hours, for a good hour, and
is there "for a limited time". So the news has to work without them.
"""

import asyncio
import re
from datetime import UTC, datetime, timedelta

import asyncpg
import httpx

from macro_terminal.ai import ABOUT, Model, Unreadable, Worker, check_google, check_zen
from macro_terminal.news import OLDEST

ID = "sentiment"  # among the news sources that can be switched off
JEV_URL = "https://opencode.ai/inference/systemone/v1/systemone"
GOOGLE_URL = "https://generativelanguage.googleapis.com/v1beta/decisions"
GOOGLE = Model("gemini-decision-2", "google_ai", old_at_once=3, after_limit=6 * 3600)
JEV = Model("jev-1.13-free", "opencode_zen", old_seconds=30, after_limit=6 * 3600)
AT_ONCE = 3
PAUSE = 2.5  # seconds between two groups, which keeps far below the tokens per minute
MOST_INSTRUMENTS = 8  # in one request
MOST_TEXT = 1500  # characters: the start says what it is about
NEW = timedelta(hours=6)

# The impact of news that is urgent whatever our own rules say, and of news that is not.
# Tried with 100 items: "Fed raises rates" has 0.92 from Google, "Bitcoin breaking $50k risks more"
# 0.13. Both models put interest rates and inflation data first.
URGENT, NOT_URGENT = 0.5, 0.2

PRICE = ["It falls a lot", "It falls", "No clear effect", "It rises", "It rises a lot"]
OVERALL = {
    "type": "score",
    "instructions": "How good is this news for the price of the market or company it is about?",
    "criteria": ["Very bad", "Bad", "Neutral", "Good", "Very good"],
}
IMPACT = {
    "type": "noul",
    "instructions": "Is this breaking news that moves whole markets at once,"
    " such as a central bank decision or US inflation data?",
}


def subject(symbol: str, name: str, asset_class: str) -> str:
    """The instrument in words that a model understands."""
    name = re.sub(r"\s*(?:24/5 )?CFD$|\s*\(USD\)$", "", name).strip()
    match asset_class:
        case "rate":
            return f"{name} (the yield itself, not the price of the bond)"
        case "stock":
            return f"{name} stock"
        case "fx":
            return f"{symbol} ({re.sub(r' (?:/|vs) ', ' against ', name)})"
        case "index" if "dollar" not in name.lower():
            return f"the {name} stock index"
    return name


def questions(subjects: dict[int, str]) -> dict[str, dict]:
    about = {
        f"i{n}": {
            "type": "score",
            "instructions": f"What does this news mean for the price of {words}?",
            "criteria": PRICE,
        }
        for n, words in subjects.items()
    }
    return {"overall": OVERALL, "impact": IMPACT, **about}


def _mood(answer: dict) -> float:
    """From 0 to 4 in the answer, from -1 to +1 here."""
    return max(-1.0, min(1.0, float(answer["score"]) / 2 - 1))


async def ask(
    client: httpx.AsyncClient, model: Model, key: str, text: str, subjects: dict[int, str]
) -> dict:
    """Returns the answers by question."""
    about = {"model": model.id, "questions": questions(subjects)}
    if model is GOOGLE:
        response = await client.post(
            GOOGLE_URL, headers={"x-goog-api-key": key}, json=about | {"input": text}
        )
        check_google(response)
    else:
        response = await client.post(
            JEV_URL, headers={"Authorization": f"Bearer {key}"}, json=about | {"state": text}
        )
        check_zen(response)
    return response.json()["answers"]


UNRATED = (
    " FROM news n LEFT JOIN LATERAL ("
    "   SELECT count(*) AS tags, count(*) FILTER (WHERE t.sentiment IS NULL) AS unrated"
    "   FROM news_instruments t JOIN instruments i ON i.id = t.instrument_id"
    "   WHERE t.news_id = n.id AND i.in_watchlist) w ON true"
    " WHERE n.published_at > $1 AND (n.rated_at IS NULL OR w.unrated > 0)"
    " AND NOT n.id = ANY($2::bigint[])"
)


class Rater(Worker):
    id = ID
    name = "Sentiment"
    about = "Rates each item for each instrument. Sends its text to Google, or else to OpenCode Zen"
    models = (GOOGLE, JEV)
    pause = PAUSE
    task_name = "Rating news"
    column = "rated_at"

    async def progress(self) -> tuple[int, int]:
        waiting = await self._database.pool.fetchval(
            "SELECT count(*)" + UNRATED,
            datetime.now(UTC) - OLDEST,
            list(self._failed),
        )
        done = await self._database.pool.fetchval(
            "SELECT count(*) FROM news WHERE published_at > $1 AND rated_at IS NOT NULL",
            datetime.now(UTC) - OLDEST,
        )
        return done, waiting

    async def work(self, client: httpx.AsyncClient, model: Model, key: str) -> None:
        rows = await self._next(model)
        results = await asyncio.gather(
            *(self._rate(client, model, key, row) for row in rows), return_exceptions=True
        )
        if None in results:
            self._show()
        # These are left out from now on, and the others are asked about again.
        self._failed |= {
            row["id"]
            for row, result in zip(rows, results, strict=True)
            if isinstance(result, Unreadable)
        }
        errors = [r for r in results if isinstance(r, BaseException)]
        for error in errors:
            if not isinstance(error, Unreadable):
                raise error
        if errors and len(errors) == len(rows):
            raise errors[0]

    async def _next(self, model: Model) -> list[asyncpg.Record]:
        """New ones about the watchlist, or else stored ones, the newest first.

        Also rated items that got another instrument.
        """
        rows = await self._find(datetime.now(UTC) - NEW, AT_ONCE, important=True)
        if not rows and self._old_now(model):
            rows = await self._find(datetime.now(UTC) - OLDEST, model.old_at_once, important=False)
        return rows

    async def _find(self, since: datetime, count: int, *, important: bool) -> list[asyncpg.Record]:
        return await self._database.pool.fetch(
            "SELECT n.id, n.published_at, n.title, n.body, n.rated_at IS NOT NULL AS rated"
            + UNRATED
            + " AND (NOT $4 OR w.tags > 0 OR n.urgent)"
            " ORDER BY" + ABOUT.format(5) + " w.tags > 0 DESC, n.published_at DESC LIMIT $3",
            since,
            list(self._failed),
            count,
            important,
            self.first,
        )

    async def _rate(
        self, client: httpx.AsyncClient, model: Model, key: str, row: asyncpg.Record
    ) -> None:
        db = self._database.pool
        instruments = await db.fetch(
            "SELECT i.id, i.symbol, i.name, i.asset_class FROM news_instruments t"
            " JOIN instruments i ON i.id = t.instrument_id"
            " WHERE t.news_id = $1 AND i.in_watchlist AND t.sentiment IS NULL"
            " ORDER BY t.relevance DESC, i.sort_order LIMIT $2",
            row["id"],
            MOST_INSTRUMENTS,
        )
        text = f"{row['title']}\n\n{(row['body'] or '')[:MOST_TEXT]}".strip()
        subjects = {i["id"]: subject(i["symbol"], i["name"], i["asset_class"]) for i in instruments}
        answers = await ask(client, model, key, text, subjects)
        async with db.acquire() as connection, connection.transaction():
            await connection.execute(
                "UPDATE news SET sentiment = $2, impact = $3::real, rated_at = now(),"
                " rating_model = $6,"
                " urgent = $3::real >= $4::real OR (urgent AND $3::real >= $5::real) WHERE id = $1",
                row["id"],
                _mood(answers["overall"]),
                max(0.0, min(1.0, float(answers["impact"]["noul"]))),
                URGENT,
                NOT_URGENT,
                model.id,
            )
            await connection.executemany(
                "UPDATE news_instruments SET sentiment = $3"
                " WHERE news_id = $1 AND instrument_id = $2",
                [(row["id"], n, _mood(answers[f"i{n}"])) for n in subjects],
            )
