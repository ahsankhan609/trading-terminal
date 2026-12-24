"""What each news item means for each instrument, by the free Jev model at OpenCode Zen.

Jev is made to answer questions about a text with a number, and may be used with the API key alone.
Zen's free chat models may only be used inside OpenCode, so this does not touch them.
Checked on 24 December 2026: ten questions in one request take 1 to 2 seconds and cost nothing.
The free model is there "for a limited time", so the news has to work without it.
Its limit was reached after about 1,000 requests in two hours, for a good hour. So new stories about
the watchlist go first, and stored ones follow slowly.
"""

import asyncio
import logging
import re
from datetime import UTC, datetime, timedelta

import asyncpg
import httpx

from macro_terminal import credentials
from macro_terminal.credentials import PROVIDERS
from macro_terminal.database import Database, DatabaseUnavailable
from macro_terminal.news import OLDEST, News, SourceStatus
from macro_terminal.news_sources import AGENT

log = logging.getLogger(__name__)

ID = "sentiment"  # among the news sources that can be switched off
URL = "https://opencode.ai/inference/systemone/v1/systemone"
MODEL = "jev-1.13-free"
AT_ONCE = 3
PAUSE = 2.0  # seconds between two groups
OLD_SECONDS = 30.0  # between two stored items
AFTER_LIMIT = 6 * 3600.0  # seconds without stored items, so that new ones do not reach it again
MOST_INSTRUMENTS = 8  # in one request
MOST_TEXT = 1500  # characters: the start says what it is about
FIRST_WAIT, LONGEST_WAIT = 30.0, 3600.0  # seconds after an error
NEW = timedelta(hours=6)

# The impact of news that is urgent whatever our own rules say, and of news that is not.
# Tried with 66 headlines: "Fed raises rates" has 0.89, "Bitcoin breaking $50k risks more" 0.07.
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


class Refused(Exception):
    """The message is shown to the user, and never has the key in it."""

    def __init__(self, message: str, wait: float | None = None) -> None:
        super().__init__(message)
        self.wait = wait


class LimitReached(Refused):
    pass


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


async def ask(client: httpx.AsyncClient, key: str, text: str, subjects: dict[int, str]) -> dict:
    """Returns the answers by question."""
    response = await client.post(
        URL,
        headers={"Authorization": f"Bearer {key}"},
        json={"model": MODEL, "state": text, "questions": questions(subjects)},
    )
    match response.status_code:
        case 200:
            return response.json()["answers"]
        case 401 | 403:
            raise Refused("OpenCode Zen refused the API key.", LONGEST_WAIT)
        case 402 | 404 | 410:
            raise Refused("The free model is not offered any more.", LONGEST_WAIT)
        case 429:
            wait = response.headers.get("retry-after", "")
            raise LimitReached(
                "The free limit is reached. It goes on later by itself.",
                float(wait) if wait.isdigit() else FIRST_WAIT * 10,
            )
    raise Refused(f"OpenCode Zen answered with error {response.status_code}.")


class Rater:
    def __init__(self, database: Database, collector: News) -> None:
        self._database = database
        self._collector = collector
        self._status = SourceStatus(
            id=ID,
            name="Sentiment",
            about="Rates each item for each instrument. Sends its text to OpenCode Zen",
        )
        self._failed: set[int] = set()  # items that the model could not rate
        self._old_at = 0.0  # when the next stored item may be rated

    def status(self) -> SourceStatus:
        if ID in self._collector.off:
            return self._status.model_copy(update={"state": "off", "message": ""})
        return self._status

    async def run(self) -> None:
        """Run until cancelled."""
        failures = 0
        async with httpx.AsyncClient(timeout=30, headers={"User-Agent": AGENT}) as client:
            while True:
                wait = PAUSE
                try:
                    if ID not in self._collector.off:
                        await self._rate_some(client)
                    failures = 0
                except DatabaseUnavailable, asyncpg.PostgresError, asyncpg.InterfaceError, OSError:
                    pass  # the database supervisor reports and repairs this
                except Exception as exc:
                    failures += 1
                    message, asked = "OpenCode Zen does not answer.", None
                    if isinstance(exc, Refused):
                        message, asked = str(exc), exc.wait
                        if isinstance(exc, LimitReached):
                            self._old_at = asyncio.get_running_loop().time() + AFTER_LIMIT
                    elif not isinstance(exc, httpx.HTTPError):
                        # Only the kind of error, because its text can have the key in it.
                        log.error("sentiment failed: %s", type(exc).__name__)
                        message = "The answer could not be read."
                    self._status.state, self._status.message = "error", message
                    wait = asked or min(LONGEST_WAIT, FIRST_WAIT * 2 ** (failures - 1))
                await self._sleep(wait)

    async def _sleep(self, seconds: float) -> None:
        """A key that is saved again, or switching it off and on, ends a long wait."""
        before = await self._key() if seconds > FIRST_WAIT else None
        end = asyncio.get_running_loop().time() + seconds
        while (left := end - asyncio.get_running_loop().time()) > 0:
            await asyncio.sleep(min(left, 5))
            if seconds > FIRST_WAIT and (ID in self._collector.off or await self._key() != before):
                return

    async def _key(self) -> str | None:
        saved = await asyncio.to_thread(credentials.read, PROVIDERS["opencode_zen"])
        return saved["api_key"] if saved else None

    async def _rate_some(self, client: httpx.AsyncClient) -> None:
        rows = await self._next()
        key = await self._key()
        if key is None:
            self._status.state = "no_key"
            self._status.message = "Add the OpenCode Zen API key in Settings."
            return
        if not rows:
            if self._status.state != "ok":
                self._status.state, self._status.message = "ok", ""
            return
        results = await asyncio.gather(
            *(self._rate(client, key, row) for row in rows), return_exceptions=True
        )
        errors = [r for r in results if isinstance(r, BaseException)]
        if len(errors) == len(rows):
            raise errors[0]
        # The model answers, so it is the text of these items that it cannot read.
        self._failed |= {
            row["id"]
            for row, result in zip(rows, results, strict=True)
            if isinstance(result, Refused) and result.wait is None
        }
        self._status.state, self._status.message = "ok", ""
        self._status.checked_at = datetime.now(UTC)
        self._collector.version += 1

    async def _next(self) -> list[asyncpg.Record]:
        """New ones about the watchlist, or else now and then a stored one, the newest first.

        Also rated items that got another instrument.
        """
        rows = await self._find(datetime.now(UTC) - NEW, AT_ONCE, important=True)
        now = asyncio.get_running_loop().time()
        if not rows and now >= self._old_at:
            self._old_at = now + OLD_SECONDS
            rows = await self._find(datetime.now(UTC) - OLDEST, 1, important=False)
        return rows

    async def _find(self, since: datetime, count: int, *, important: bool) -> list[asyncpg.Record]:
        return await self._database.pool.fetch(
            "SELECT n.id, n.published_at, n.title, n.body, n.rated_at IS NOT NULL AS rated"
            " FROM news n LEFT JOIN LATERAL ("
            "   SELECT count(*) AS tags, count(*) FILTER (WHERE t.sentiment IS NULL) AS unrated"
            "   FROM news_instruments t JOIN instruments i ON i.id = t.instrument_id"
            "   WHERE t.news_id = n.id AND i.in_watchlist) w ON true"
            " WHERE n.published_at > $1 AND (n.rated_at IS NULL OR w.unrated > 0)"
            " AND NOT n.id = ANY($2::bigint[])"
            " AND (NOT $4 OR w.tags > 0 OR n.urgent)"
            " ORDER BY w.tags > 0 DESC, n.published_at DESC LIMIT $3",
            since,
            list(self._failed),
            count,
            important,
        )

    async def _rate(self, client: httpx.AsyncClient, key: str, row: asyncpg.Record) -> None:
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
        answers = await ask(client, key, text, subjects)
        async with db.acquire() as connection, connection.transaction():
            await connection.execute(
                "UPDATE news SET sentiment = $2, impact = $3::real, rated_at = now(),"
                " urgent = $3::real >= $4::real OR (urgent AND $3::real >= $5::real) WHERE id = $1",
                row["id"],
                _mood(answers["overall"]),
                max(0.0, min(1.0, float(answers["impact"]["noul"]))),
                URGENT,
                NOT_URGENT,
            )
            await connection.executemany(
                "UPDATE news_instruments SET sentiment = $3"
                " WHERE news_id = $1 AND instrument_id = $2",
                [(row["id"], n, _mood(answers[f"i{n}"])) for n in subjects],
            )
