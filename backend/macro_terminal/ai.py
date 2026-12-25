"""What the free AI models have in common: a key, a limit, and work in the background."""

import asyncio
import json
import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import asyncpg
import httpx

from macro_terminal import credentials
from macro_terminal.ai_models import PLAN, Model
from macro_terminal.ai_use import USE, Busy, LimitReached, Rank, Refused, State, Unreadable
from macro_terminal.credentials import PROVIDERS
from macro_terminal.database import Database, DatabaseUnavailable
from macro_terminal.news import News, SourceStatus
from macro_terminal.news_sources import AGENT

log = logging.getLogger(__name__)

FIRST_WAIT, LONGEST_WAIT = 30.0, 3600.0  # seconds after an error
INTERACTIONS = "https://generativelanguage.googleapis.com/v1beta/interactions"
LETTERS = 3.2  # for one token, at least: Urdu needs more tokens than English
ARTICLE = 6000  # tokens of a link that is opened, more or less
BREAK = "The free models have a break. It goes on by itself."
# When Google does not say how long to wait. At busy times several requests in a row can fail.
MINUTE_LIMIT, DAY_LIMIT, BUSY = 90.0, 3600.0, 45.0
DATABASE_ERRORS = (DatabaseUnavailable, asyncpg.PostgresError, asyncpg.InterfaceError, OSError)


def _seconds(response: httpx.Response) -> float:
    wait = response.headers.get("retry-after", "")
    return float(wait) if wait.isdigit() else 0


def text_of(answer: dict[str, Any]) -> str:
    """What a model of Google has written."""
    return "".join(
        part.get("text", "")
        for step in answer.get("steps", [])
        if step.get("type") == "model_output"
        for part in step.get("content", [])
        if part.get("type", "text") == "text"
    )


async def ask_google(
    client: httpx.AsyncClient,
    key: str,
    model: Model,
    job: str,
    rank: Rank,
    body: dict[str, Any],
    *,
    url: str = INTERACTIONS,
    longest: float | None = None,
) -> dict[str, Any]:
    """The answer of a model of Google AI Studio, when it is its turn."""
    headers = {"x-goog-api-key": key}
    return await _ask(client, model, job, rank, url, headers, body, _check_google, longest)


async def ask_zen(
    client: httpx.AsyncClient,
    key: str,
    model: Model,
    job: str,
    rank: Rank,
    body: dict[str, Any],
    *,
    url: str,
) -> dict[str, Any]:
    """The same for OpenCode Zen."""
    headers = {"Authorization": f"Bearer {key}"}
    return await _ask(client, model, job, rank, url, headers, body, _check_zen, None)


async def _ask(
    client: httpx.AsyncClient,
    model: Model,
    job: str,
    rank: Rank,
    url: str,
    headers: dict[str, str],
    body: dict[str, Any],
    check: Callable[[httpx.Response], None],
    longest: float | None,
) -> dict[str, Any]:
    guess = len(json.dumps(body, ensure_ascii=False)) / LETTERS + ARTICLE * ("tools" in body)
    place = await USE.turn(model, rank, int(guess))
    state: State | None = "stopped"
    a_day = wait = None
    try:
        response = await client.post(
            url,
            headers=headers,
            json={"model": model.id, **body},
            timeout=longest or model.longest,
        )
        state = "error"
        check(response)
        answer = response.json()
        state = "ok"
    except httpx.ConnectError, httpx.ConnectTimeout:
        state = None
        raise
    except httpx.TimeoutException:
        # With a link it is probably the website that is slow, and not the model.
        state = "stopped" if "tools" in body else "busy"
        raise
    except LimitReached as exc:
        state = "limit" if exc.day else "busy"
        named = re.search(r"limit: ?(\d+)", response.text) if exc.day else None
        a_day = int(named[1]) if named else None
        wait = None if exc.day else exc.wait
        raise
    except Busy:
        state = "busy"
        raise
    except Exception:
        state = "error"
        raise
    finally:
        if state is None:
            USE.not_sent(model)
        else:
            USE.answer(model, job, state, a_day=a_day, wait=wait)
    if used := answer.get("usage", {}).get("total_input_tokens"):
        place[1] = float(used)
    return answer


def _check_google(response: httpx.Response) -> None:
    """Raises for every answer of Google AI Studio that is not a result."""
    text = response.text
    match response.status_code:
        case 200:
            return
        case 401 | 403:
            raise Refused("Google refused the API key.", LONGEST_WAIT)
        case 400 if "API_KEY_INVALID" in text or "API key" in text:
            raise Refused("Google refused the API key.", LONGEST_WAIT)
        case 400 | 422:
            raise Unreadable("Google could not read an item.")
        case 404:
            raise Refused("Google does not offer the free model any more.", LONGEST_WAIT)
        case 402 | 429:
            day = response.status_code == 402 or re.search("quota_exceeded|per ?day", text, re.I)
            asked = _seconds(response)
            raise LimitReached(
                "Google's free limit is reached. It goes on later by itself.",
                max(DAY_LIMIT, asked) if day else asked + 2 if asked else MINUTE_LIMIT,
                day=bool(day),
            )
        case 503:
            raise Busy(
                "Google's free model is busy. It goes on by itself.",
                max(BUSY, _seconds(response)),
            )
    raise Refused(f"Google answered with error {response.status_code}.")


def _check_zen(response: httpx.Response) -> None:
    match response.status_code:
        case 200:
            return
        case 401 | 403:
            raise Refused("OpenCode Zen refused the API key.", LONGEST_WAIT)
        case 402 | 404 | 410:
            raise Refused("OpenCode Zen does not offer the free model any more.", LONGEST_WAIT)
        case 400 | 422:
            raise Unreadable("OpenCode Zen could not read an item.")
        case 429:
            raise LimitReached(
                "OpenCode Zen's free limit is reached. It goes on later by itself.",
                _seconds(response) or FIRST_WAIT * 10,
            )
    raise Refused(f"OpenCode Zen answered with error {response.status_code}.")


# Orders news about one instrument first. The number is that of the parameter with its symbol.
ABOUT = (
    " EXISTS (SELECT FROM news_instruments t JOIN instruments i ON i.id = t.instrument_id"
    " WHERE t.news_id = n.id AND i.symbol = ${}) DESC,"
)


class Worker:
    """Asks free models about the news: the first one, or the next one while that is not there.

    It is listed, and can be switched off, as a news source.
    """

    id: str
    name: str
    about: str
    job: str  # in ai_models.py, which says who does it
    pause: float  # seconds between two groups
    task_name: str
    column: str  # of the news table, with the time when this was done
    can_hurry = True  # stored items wait for their turn, and the user can end that

    def __init__(self, database: Database, collector: News) -> None:
        self._database = database
        self._collector = collector
        self._status = SourceStatus(id=self.id, name=self.name, about=self.about)
        self.first: str | None = None  # the instrument whose stored news goes before the others
        self._failed: set[int] = set()  # items that the models could not read
        self._old_at: dict[str, float] = {}  # by model, when stored items may be asked about
        # By model and key, so that a new key is tried at once.
        self._paused: dict[tuple[str, str], tuple[float, str]] = {}  # until when, and why
        self._failures: dict[str, int] = {}
        self._limits: set[str] = set()  # models that wait only because of their limit
        self.goes_on_at: datetime | None = None  # after an error

    async def progress(self) -> tuple[int, int]:
        """How many items are done, and how many are waiting."""
        raise NotImplementedError

    def run_now(self) -> None:
        """Stored items do not wait for their turn. The limits of the models stay as they are."""
        self._old_at.clear()

    async def work(self, client: httpx.AsyncClient, model: Model, key: str) -> None:
        """Ask one model about the next items and store the answers."""
        raise NotImplementedError

    @property
    def models(self) -> tuple[Model, ...]:
        return PLAN.models(self.job)

    @property
    def waits_for_limit(self) -> bool:
        """One of the models goes on by itself, so nothing is wrong."""
        return bool(self._limits)

    def status(self) -> SourceStatus:
        if self.id in self._collector.off:
            return self._status.model_copy(update={"state": "off", "message": ""})
        return self._status

    async def run(self) -> None:
        """Run until cancelled."""
        async with httpx.AsyncClient(timeout=60, headers={"User-Agent": AGENT}) as client:
            while True:
                wait = self.pause
                if self.id not in self._collector.off:
                    try:
                        wait = await self.step(client)
                    except DATABASE_ERRORS:
                        pass  # the database supervisor reports and repairs this
                await self._sleep(wait)

    async def step(self, client: httpx.AsyncClient) -> float:
        """Returns the seconds until the next one."""
        clock = asyncio.get_running_loop().time
        models = self.models
        keys = await self._keys(models)
        choices = [(m, k) for m, k in zip(models, keys, strict=True) if k is not None]
        if not choices:
            self._status.state = "no_key"
            name = PROVIDERS[models[0].provider].name
            self._status.message = f"Add the {name} API key in Settings."
            return self.pause
        for model, key in choices:
            if self._paused.get((model.id, key), (0.0, ""))[0] > clock():
                continue
            try:
                await self.work(client, model, key)
            except Unreadable as exc:  # another model would be asked about the same text
                self._status.state, self._status.message = "error", str(exc)
                return FIRST_WAIT
            except DATABASE_ERRORS:
                raise
            except Exception as exc:
                message, wait = self._reason(model, exc)
                if isinstance(exc, LimitReached | Busy):
                    self._limits.add(model.id)
                else:
                    self._limits.discard(model.id)
                self._paused[model.id, key] = (clock() + wait, message)
            else:
                self._failures[model.id] = 0
                self._limits.discard(model.id)
                self._status.state, self._status.message = "ok", ""
                return self.pause
        pauses = [self._paused[m.id, k] for m, k in choices]
        if all(m.id in self._limits for m, _ in choices):  # which is nothing to worry about
            self._status.state, self._status.message = "waiting", BREAK
        else:
            self._status.state, self._status.message = "error", pauses[0][1]
        wait = max(self.pause, min(until for until, _ in pauses) - clock())
        self.goes_on_at = datetime.now(UTC) + timedelta(seconds=wait)
        return wait

    def _reason(self, model: Model, exc: Exception) -> tuple[str, float]:
        """What to tell the user, and how many seconds to leave the model alone."""
        self._failures[model.id] = self._failures.get(model.id, 0) + 1
        wait = min(LONGEST_WAIT, FIRST_WAIT * 2 ** (self._failures[model.id] - 1))
        if isinstance(exc, Refused):
            # Not until tomorrow at once, because the user can choose another model.
            return str(exc), min(exc.wait or wait, LONGEST_WAIT)
        if isinstance(exc, httpx.HTTPError):
            return f"{PROVIDERS[model.provider].name} does not answer.", wait
        # Only the kind of error, because its text can have the key in it.
        log.error("%s by %s failed: %s", self.id, model.id, type(exc).__name__)
        return "The answer could not be read.", wait

    async def _sleep(self, seconds: float) -> None:
        """A key that is saved again, or switching it off and on, ends a long wait."""
        models = self.models
        before = await self._keys(models) if seconds > FIRST_WAIT else None
        end = asyncio.get_running_loop().time() + seconds
        while (left := end - asyncio.get_running_loop().time()) > 0:
            await asyncio.sleep(min(left, 5))
            if seconds > FIRST_WAIT and (
                self.id in self._collector.off
                or self.models != models
                or await self._keys(models) != before
            ):
                return

    async def _keys(self, models: tuple[Model, ...]) -> list[str | None]:
        """One for each of the models."""

        def read() -> list[str | None]:
            saved = {p: credentials.read(PROVIDERS[p]) for p in {m.provider for m in models}}
            return [(saved[m.provider] or {}).get("api_key") for m in models]

        return await asyncio.to_thread(read)

    def _old_now(self, model: Model) -> bool:
        """Whether it is time for stored items. If so, the next time is set."""
        now = asyncio.get_running_loop().time()
        if now < self._old_at.get(model.id, 0):
            return False
        self._old_at[model.id] = now + model.old_seconds
        return True

    def _show(self) -> None:
        """There are new answers in the database."""
        self._status.checked_at = datetime.now(UTC)
        self._collector.version += 1
