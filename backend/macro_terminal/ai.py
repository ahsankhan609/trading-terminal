"""What the free AI models have in common: a key, a limit, and work in the background."""

import asyncio
import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import asyncpg
import httpx

from macro_terminal import credentials
from macro_terminal.credentials import PROVIDERS
from macro_terminal.database import Database, DatabaseUnavailable
from macro_terminal.news import News, SourceStatus
from macro_terminal.news_sources import AGENT

log = logging.getLogger(__name__)

FIRST_WAIT, LONGEST_WAIT = 30.0, 3600.0  # seconds after an error
LONG_LIMIT = 600.0  # seconds: a limit that lasts longer is not one per minute
# When Google does not say how long to wait. At busy times several requests in a row can fail.
MINUTE_LIMIT, DAY_LIMIT, BUSY = 90.0, 3600.0, 45.0
DATABASE_ERRORS = (DatabaseUnavailable, asyncpg.PostgresError, asyncpg.InterfaceError, OSError)


class Refused(Exception):
    """The message is shown to the user, and never has the key in it."""

    def __init__(self, message: str, wait: float | None = None) -> None:
        super().__init__(message)
        self.wait = wait


class LimitReached(Refused):
    pass


class Unreadable(Refused):
    """One of the items in the request is the reason, not the model, the key or the connection."""


@dataclass(frozen=True)
class Model:
    id: str
    provider: str  # whose key it needs
    old_seconds: float = 0  # between two groups of stored items
    old_at_once: int = 1
    after_limit: float = 0  # seconds without stored items, so that new ones do not reach it again


def _seconds(response: httpx.Response) -> float:
    wait = response.headers.get("retry-after", "")
    return float(wait) if wait.isdigit() else 0


def check_google(response: httpx.Response) -> None:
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
            )
        case 503:
            raise Refused(
                "Google's free model is busy. It goes on by itself.",
                max(BUSY, _seconds(response)),
            )
    raise Refused(f"Google answered with error {response.status_code}.")


def check_zen(response: httpx.Response) -> None:
    """The same for OpenCode Zen."""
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
    models: tuple[Model, ...]
    pause: float  # seconds between two groups
    task_name: str
    column: str  # of the news table, with the time when this was done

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
        keys = await self._keys()
        choices = [(m, k) for m, k in zip(self.models, keys, strict=True) if k is not None]
        if not choices:
            self._status.state = "no_key"
            name = PROVIDERS[self.models[0].provider].name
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
                if isinstance(exc, LimitReached) or (isinstance(exc, Refused) and exc.wait == BUSY):
                    self._limits.add(model.id)
                else:
                    self._limits.discard(model.id)
                self._paused[model.id, key] = (clock() + wait, message)
                if isinstance(exc, LimitReached) and wait > LONG_LIMIT:
                    self._old_at[model.id] = clock() + model.after_limit
            else:
                self._failures[model.id] = 0
                self._limits.discard(model.id)
                self._status.state, self._status.message = "ok", ""
                return self.pause
        pauses = [self._paused[m.id, k] for m, k in choices]
        self._status.state, self._status.message = "error", pauses[0][1]
        wait = max(self.pause, min(until for until, _ in pauses) - clock())
        self.goes_on_at = datetime.now(UTC) + timedelta(seconds=wait)
        return wait

    def _reason(self, model: Model, exc: Exception) -> tuple[str, float]:
        """What to tell the user, and how many seconds to leave the model alone."""
        self._failures[model.id] = self._failures.get(model.id, 0) + 1
        wait = min(LONGEST_WAIT, FIRST_WAIT * 2 ** (self._failures[model.id] - 1))
        if isinstance(exc, Refused):
            return str(exc), exc.wait or wait
        if isinstance(exc, httpx.HTTPError):
            return f"{PROVIDERS[model.provider].name} does not answer.", wait
        # Only the kind of error, because its text can have the key in it.
        log.error("%s by %s failed: %s", self.id, model.id, type(exc).__name__)
        return "The answer could not be read.", wait

    async def _sleep(self, seconds: float) -> None:
        """A key that is saved again, or switching it off and on, ends a long wait."""
        before = await self._keys() if seconds > FIRST_WAIT else None
        end = asyncio.get_running_loop().time() + seconds
        while (left := end - asyncio.get_running_loop().time()) > 0:
            await asyncio.sleep(min(left, 5))
            if seconds > FIRST_WAIT and (
                self.id in self._collector.off or await self._keys() != before
            ):
                return

    async def _keys(self) -> list[str | None]:
        """One for each of the models."""

        def read() -> list[str | None]:
            saved = {p: credentials.read(PROVIDERS[p]) for p in {m.provider for m in self.models}}
            return [(saved[m.provider] or {}).get("api_key") for m in self.models]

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
