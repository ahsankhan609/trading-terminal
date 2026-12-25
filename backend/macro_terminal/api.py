"""HTTP API for the desktop app."""

import asyncio
import contextlib
import hmac
import os
import time
import traceback
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Annotated, Any
from zoneinfo import available_timezones

import asyncpg
from fastapi import (
    BackgroundTasks,
    Body,
    Depends,
    FastAPI,
    HTTPException,
    Query,
    Request,
    WebSocket,
    WebSocketDisconnect,
    WebSocketException,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.requests import HTTPConnection
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, StringConstraints, ValidationError
from starlette.middleware.base import RequestResponseEndpoint

from . import __doc__ as description
from . import (
    alerts,
    charts,
    comments,
    credentials,
    history,
    indicators,
    layouts,
    logbook,
    mt5,
    news,
    preparation,
    sentiment,
    startup,
    tasks,
)
from .backup import Backup, Cloud, clouds, google_program
from .candles import ICMARKETS_CLOCK
from .config import Config, app_version
from .connection_tests import TestResult, run_test
from .credentials import PROVIDERS, Provider
from .database import Database, DatabaseStatus, DatabaseUnavailable
from .docker_host import DockerHost
from .figures import Figures
from .github import GitHub, UpdateStatus
from .indicators import INDICATORS, Indicator, Series
from .logbook import SLOW, Entry, Logbook
from .prices import HIDDEN, HIDDEN_SECONDS, Broker, Offered, Prices, Source, UnknownSymbol
from .settings import AppSettings, load_settings, save_settings
from .updates import Updates
from .yahoo import Yahoo

ALLOWED_ORIGINS = [
    "http://tauri.localhost",  # the installed app on Windows
    "http://localhost:1420",  # the Vite dev server
]

PUSH_SECONDS = 0.03  # a new price is sent within this time
STATUS_SECONDS = 0.5  # and everything else within this


class CredentialField(BaseModel):
    id: str
    label: str
    secret: bool


class ProviderStatus(BaseModel):
    id: str
    name: str
    purpose: str
    signup_url: str
    enabled: bool
    configured: bool
    broker: bool
    fields: list[CredentialField]


class Instrument(BaseModel):
    symbol: str
    name: str
    asset_class: str
    is_reference: bool
    price_decimals: int
    aliases: list[str]


NewsName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=60)]


class SeriesHistory(BaseModel):
    symbol: str
    timeframe: str
    first_candle: datetime | None
    last_candle: datetime | None
    candles: int | None  # None until the first gap check
    complete: bool
    checked_at: datetime | None
    open: int
    quiet: int
    missing: int
    longest_start: datetime | None
    longest_end: datetime | None


def _provider_status(provider: Provider) -> ProviderStatus:
    return ProviderStatus(
        id=provider.id,
        name=provider.name,
        purpose=provider.purpose,
        signup_url=provider.signup_url,
        enabled=provider.enabled,
        configured=provider.enabled and credentials.read(provider) is not None,
        broker=provider.broker,
        fields=[CredentialField(id=f.id, label=f.label, secret=f.secret) for f in provider.fields],
    )


def _what(request: Request) -> str:
    """The kind of request, such as "PUT /settings": the address itself could hold typed text."""
    route = request.scope.get("route")
    return f"{request.method} {getattr(route, 'path', 'unknown')}"


# These come from the windows by themselves.
UNNOTED = {"POST /tasks/notices", "POST /news/alerts", "POST /log"}


def _with(listed: list[str], name: str, wanted: bool) -> list[str]:
    return sorted({*listed, name} if wanted else set(listed) - {name})


def _enabled_provider(provider_id: str) -> Provider:
    provider = PROVIDERS.get(provider_id)
    if provider is None or not provider.enabled:
        raise HTTPException(404, "Unknown provider.")
    return provider


def brokers_for(config: Config) -> list[Broker]:
    terminal = config.icmarkets_terminal
    return [
        Broker(
            "icmarkets",
            "IC Markets",
            ICMARKETS_CLOCK,
            mt5.Mt5Link(terminal, provider="icmarkets"),
            mt5.Mt5Program(terminal),
        )
    ]


def create_app(
    config: Config,
    brokers: list[Broker] | None = None,
    host: DockerHost | None = None,
    book: Logbook | None = None,
) -> FastAPI:
    database = Database(config, host)
    brokers = brokers or brokers_for(config)
    book = book or Logbook()
    prices = Prices(database, brokers, Yahoo())
    collector = news.News(database)
    rater = sentiment.Rater(database, collector)
    commenter = comments.Commenter(database, collector)
    urgent = alerts.Alerts(database)
    github = GitHub()
    backup, updates = Backup(database, config), Updates(database, github)
    company_figures = Figures(database, collector)
    if config.docker:
        database.before_changes = backup.before_update
    work = tasks.Tasks(
        database, prices, collector, [rater, commenter], [company_figures, backup, updates]
    )

    def use(saved: AppSettings) -> None:
        prices.paused = saved.history_paused
        collector.off, urgent.on = set(saved.news_off), saved.alerts
        work.set_paused(set(saved.paused_tasks))
        work.alerts, backup.cloud = saved.alert_problems, saved.backup_cloud

    expected_token = config.api_token.get_secret_value().encode()

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        tasks = [asyncio.create_task(database.supervise())]
        tasks.append(asyncio.create_task(book.run(database, in_use)))
        if config.prices:
            tasks.append(asyncio.create_task(prices.run()))
        if config.news:
            tasks.append(asyncio.create_task(collect_news()))
        yield
        for task in reversed(tasks):
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    def in_use() -> dict[str, Any]:
        """For the line about each minute in the log."""
        snapshot = prices.snapshot()
        return {
            "live_prices": sum(q.state in ("live", "delayed") for q in snapshot.quotes),
            "metatrader": snapshot.brokers[0].state,
            "window": "hidden" if prices.unseen else "shown",
            "tasks": {t.id: t.state for t in work.list},
        }

    async def collect_news() -> None:
        while True:  # the settings say which sources are off, so they are read first
            try:
                use(await load_settings(database.pool))
                break
            except DatabaseUnavailable, asyncpg.PostgresError, asyncpg.InterfaceError, OSError:
                await asyncio.sleep(0.5)
        async with asyncio.TaskGroup() as group:
            group.create_task(collector.run())
            group.create_task(rater.run())
            group.create_task(commenter.run())
            group.create_task(urgent.run())
            group.create_task(work.run())
            group.create_task(company_figures.run())
            if config.docker:  # only one copy of the backend may save the database
                group.create_task(backup.run())
                group.create_task(updates.run())

    def broker_status(broker_id: str, *, log_in: bool) -> TestResult:
        program = next((b.program for b in brokers if b.id == broker_id), None)
        if program is None:
            raise HTTPException(404, "Unknown broker.")
        program.open()
        status = mt5.check(program.terminal, broker_id, log_in=log_in)
        return TestResult(ok=status.ok, message=status.message)

    def require_token(connection: HTTPConnection) -> None:
        # A browser cannot add headers to a WebSocket, except for the list of subprotocols.
        live = connection.scope["type"] == "websocket"
        token = connection.headers.get("sec-websocket-protocol" if live else "x-mt-token", "")
        if not hmac.compare_digest(token.encode(), expected_token):
            if live:
                raise WebSocketException(1008, "Missing or wrong API token.")
            raise HTTPException(401, "Missing or wrong API token.")

    app = FastAPI(
        title="Macro Terminal",
        description=description,
        lifespan=lifespan,
        dependencies=[Depends(require_token)],
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=ALLOWED_ORIGINS,
        allow_methods=["GET", "PUT", "POST", "DELETE"],
        allow_headers=["Content-Type", "X-MT-Token"],
    )

    @app.middleware("http")
    async def take_notes(request: Request, call_next: RequestResponseEndpoint) -> Response:
        """What the user does, without what was typed, and requests that are slow or fail."""
        started = time.monotonic()
        try:
            response = await call_next(request)
        except Exception as exc:
            text = "".join(traceback.format_exception(exc))
            book.note("error", "app", f"{_what(request)} failed", {"traceback": text})
            raise
        took = time.monotonic() - started
        details = {**request.path_params, "status": response.status_code, "seconds": round(took, 2)}
        if changed := getattr(request.state, "changed", None):
            details["changed"] = changed
        if (
            request.method != "GET"
            and request.method != "OPTIONS"
            and _what(request) not in UNNOTED
        ):
            book.note("info", "action", _what(request), details)
        elif took > SLOW:
            book.note("info", "app", f"Slow: {_what(request)}", details)
        return response

    @app.exception_handler(DatabaseUnavailable)
    async def database_unavailable(_: Request, exc: DatabaseUnavailable) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=503)

    @app.get("/health")
    async def health() -> DatabaseStatus:
        return database.status

    @app.get("/startup")
    async def startup_steps() -> list[startup.Step]:
        return startup.steps(database.status, prices.snapshot().brokers, collector.status())

    @app.post("/startup/retry")
    async def retry_startup() -> None:
        database.try_again()
        for broker in brokers:
            await asyncio.to_thread(broker.program.open)

    @app.get("/instruments")
    async def instruments() -> list[Instrument]:
        rows = await database.pool.fetch(
            "SELECT symbol, name, asset_class, is_reference, price_decimals, aliases"
            " FROM instruments WHERE in_watchlist ORDER BY sort_order"
        )
        return [Instrument(**r) for r in rows]

    @app.get("/symbols")
    async def symbols(search: str) -> list[Offered]:
        if not prices.can_search:
            raise HTTPException(
                409, "IC Markets is not connected yet, so its instruments cannot be searched."
            )
        shares = await preparation.loaded(database.pool)
        found = prices.search(search)
        return [s.model_copy(update={"loaded": shares.get((s.source, s.symbol))}) for s in found]

    def put_first(symbol: str) -> bool:
        if not prices.load_first(symbol):
            return False
        rater.first = commenter.first = symbol
        return True

    @app.get("/preparation")
    async def prepared() -> list[preparation.Prepared]:
        return await preparation.overview(database.pool, prices.first)

    @app.post("/preparation/first")
    async def prepare_first(symbol: Annotated[str, Body(embed=True)]) -> None:
        if not put_first(symbol):
            raise HTTPException(404, "This instrument is not in the watchlist.")

    @app.post("/instruments")
    async def add_instrument(
        symbol: Annotated[str, Body()], source: Annotated[Source, Body()]
    ) -> dict[str, str]:
        """`symbol` is the source's name. The answer has ours, which can be different."""
        try:
            added = await prices.add(symbol, source)
        except UnknownSymbol:
            raise HTTPException(404, "This instrument was not found.") from None
        put_first(added)
        book.note("info", "action", f"Added {added} to the watchlist")
        return {"symbol": added}

    @app.delete("/instruments/{symbol:path}")
    async def remove_instrument(symbol: str) -> None:
        await prices.remove(symbol)

    @app.get("/history")
    async def price_history(symbol: str) -> list[SeriesHistory]:
        return [SeriesHistory(**r) for r in await history.overview(database.pool, [symbol])]

    async def instrument(symbol: str) -> asyncpg.Record:
        found = await database.pool.fetchrow(
            "SELECT id, symbol, asset_class FROM instruments WHERE symbol = $1", symbol
        )
        if found is None:
            raise HTTPException(404, "Unknown instrument.")
        return found

    @app.get("/candles")
    async def candles(
        symbol: str,
        timeframe: charts.Timeframe,
        before: datetime | None = None,
        limit: Annotated[int, Query(ge=1, le=5000)] = 1500,
    ) -> charts.Page:
        return await charts.page(database.pool, await instrument(symbol), timeframe, before, limit)

    @app.get("/indicators")
    async def list_indicators() -> list[Indicator]:
        return list(INDICATORS.values())

    @app.get("/indicators/{indicator_id}")
    async def indicator_values(
        request: Request,
        indicator_id: str,
        symbol: str,
        timeframe: charts.Timeframe,
        before: datetime | None = None,
        limit: Annotated[int, Query(ge=1, le=5000)] = 1500,
    ) -> Series:
        """The values for the candles of a page. The inputs are query parameters too."""
        if (indicator := INDICATORS.get(indicator_id)) is None:
            raise HTTPException(404, "Unknown indicator.")
        try:
            inputs = indicators.read_inputs(indicator, dict(request.query_params))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        page = await charts.page(
            database.pool,
            await instrument(symbol),
            timeframe,
            before,
            limit + indicators.warm_up(indicator, timeframe, inputs),
        )
        return await asyncio.to_thread(indicators.calculate, indicator, page.bars, inputs, limit)

    @app.get("/layouts")
    async def list_layouts() -> list[layouts.SavedLayout]:
        return await layouts.load_all(database.pool)

    @app.put("/layouts")
    async def save_layout(layout: layouts.Layout) -> layouts.SavedLayout:
        return await layouts.save(database.pool, layout)

    @app.delete("/layouts/{layout_id}")
    async def delete_layout(layout_id: int) -> None:
        await layouts.delete(database.pool, layout_id)

    @app.get("/news")
    async def list_news(
        watchlist: bool = False,
        symbol: str | None = None,
        source: str | None = None,
        urgent: bool = False,
        crypto: bool = False,
        search: Annotated[str, Query(max_length=100)] = "",
        before: int | None = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> list[news.Headline]:
        return await news.headlines(
            database.pool,
            watchlist=watchlist,
            symbol=symbol,
            source=source,
            urgent=urgent,
            crypto=crypto,
            search=search,
            before=before,
            limit=limit,
        )

    @app.get("/news/sources")
    async def news_sources() -> list[news.SourceStatus]:
        return [*collector.status(), rater.status(), commenter.status()]

    @app.get("/news/names")
    async def news_names(symbol: str) -> news.SearchNames:
        if (names := await news.search_names(database.pool, symbol)) is None:
            raise HTTPException(404, "Unknown instrument.")
        return names

    @app.put("/news/names")
    async def save_news_names(
        symbol: Annotated[str, Body()],
        names: Annotated[list[NewsName], Body(max_length=10)],
    ) -> news.SearchNames:
        await instrument(symbol)
        await news.set_search_names(database.pool, symbol, list(dict.fromkeys(names)))
        return await news_names(symbol)

    @app.post("/news/alerts")
    async def take_alerts() -> list[news.Headline]:
        """The main window shows these. Each one is given only once."""
        return await urgent.take()

    @app.get("/news/{news_id}")
    async def news_story(news_id: int) -> news.Story:
        if (story := await news.story(database.pool, news_id)) is None:
            raise HTTPException(404, "This news item was not found.")
        return story

    @app.post("/news/{news_id}/read")
    async def news_read(news_id: int) -> None:
        await news.mark_read(database.pool, news_id)
        collector.version += 1  # the other windows show it as read too

    @app.websocket("/live")
    async def live(socket: WebSocket) -> None:
        """Send quotes and status whenever they change."""
        await socket.accept(subprotocol=socket.headers["sec-websocket-protocol"])

        hidden = False

        async def push() -> None:
            sent, version, checked = "", -1, 0.0
            while True:
                now = time.monotonic()
                if version != prices.version or now - checked > STATUS_SECONDS:
                    version, checked = prices.version, now
                    snapshot = prices.snapshot()
                    snapshot.news, snapshot.alerts = collector.version, urgent.waiting
                    snapshot.notices, snapshot.work = work.waiting, work.summary
                    snapshot.problem = any(t.state == "error" for t in work.list)
                    message = snapshot.model_dump_json()
                    if message != sent:
                        await socket.send_text(message)
                        sent = message
                await asyncio.sleep(HIDDEN_SECONDS if hidden else PUSH_SECONDS)

        sender = asyncio.create_task(push())
        try:
            while True:  # the app sends the instrument on screen, whose history loads first
                name = await socket.receive_text()
                hidden = name == HIDDEN
                prices.focus(socket, name)
        except WebSocketDisconnect:
            pass
        finally:
            prices.focus(socket, None)
            sender.cancel()
            await asyncio.gather(sender, return_exceptions=True)

    @app.get("/settings")
    async def get_settings() -> AppSettings:
        return await load_settings(database.pool)

    @app.put("/settings")
    async def put_settings(
        request: Request, changes: Annotated[dict[str, Any], Body()]
    ) -> AppSettings:
        request.state.changed = sorted(changes)  # their names are for the log
        try:
            saved = await save_settings(database.pool, changes)
        except ValidationError as exc:
            fields = ", ".join(str(e["loc"][0]) for e in exc.errors())
            raise HTTPException(422, f"Invalid value for: {fields}.") from None
        use(saved)
        return saved

    @app.get("/log")
    async def read_log(
        problems: bool = False,
        area: str | None = None,
        search: Annotated[str, Query(max_length=100)] = "",
        before: int | None = None,
        after: datetime | None = None,
    ) -> list[Entry]:
        return await logbook.entries(
            database.pool, problems=problems, area=area, search=search, before=before, after=after
        )

    @app.get("/log/report")
    async def log_report() -> dict[str, str]:
        snapshot = prices.snapshot()
        state = {
            "version": app_version(),
            "code": await asyncio.to_thread(logbook.code_version),
            "database": database.status.model_dump(),
            "brokers": [b.model_dump() for b in snapshot.brokers],
            "history": snapshot.history.model_dump(),
            "tasks": [t.model_dump(include={"id", "state", "message", "last"}) for t in work.list],
        }
        text = await logbook.report(database.pool, book.cleaner.value(state))
        return {"text": text}

    @app.post("/log")
    async def note_page_error(
        message: Annotated[str, Body(max_length=2000)],
        details: Annotated[str, Body(max_length=8000)] = "",
    ) -> None:
        """Errors of the windows, which nobody would see otherwise."""
        book.note("error", "page", message, {"traceback": details} if details else None)

    @app.get("/tasks")
    async def list_tasks() -> list[tasks.Task]:
        return work.seen()

    @app.get("/tasks/history")
    async def task_history(timezone: str = "UTC") -> tasks.TaskHistory:
        if timezone not in available_timezones():
            raise HTTPException(422, "Unknown time zone.")
        return await work.history(timezone)

    @app.post("/tasks/notices")
    async def take_notices() -> list[tasks.Notice]:
        """The main window lets Windows show them. Each one is given only once."""
        return work.take_notices()

    @app.post("/tasks/{task_id}/run")
    async def run_task(task_id: str) -> None:
        if not work.run_now(task_id):
            raise HTTPException(404, "This task cannot be started by hand.")

    @app.put("/tasks/{task_id}/paused")
    async def pause_task(task_id: str, paused: Annotated[bool, Body()]) -> AppSettings:
        """Some tasks have a setting of their own, which other screens show too."""
        saved = await load_settings(database.pool)
        changes: dict[str, Any]
        if task_id == "history":
            changes = {"history_paused": paused}
        elif task_id in ("sentiment", "comments"):
            changes = {"news_off": _with(saved.news_off, task_id, paused)}
        elif task_id in ("news", "older_news", "figures", "backup", "updates"):
            changes = {"paused_tasks": _with(saved.paused_tasks, task_id, paused)}
        else:
            raise HTTPException(404, "This task cannot be paused.")
        saved = await save_settings(database.pool, changes)
        use(saved)
        with contextlib.suppress(DatabaseUnavailable):
            await work.look()
        return saved

    @app.get("/updates")
    async def newer_versions() -> list[dict[str, str]]:
        return updates.result.get("updates", [])

    @app.get("/updates/program")
    def update_status() -> UpdateStatus:
        return github.status

    @app.post("/updates/program", status_code=202)
    def update_program(background: BackgroundTasks) -> None:
        """Takes minutes. A second click does nothing."""
        background.add_task(github.update)

    @app.get("/clouds")
    def list_clouds() -> list[Cloud]:
        return clouds()

    @app.post("/clouds/google/open")
    def open_google_drive() -> None:
        """Google's own program, where the user signs in. The app never sees that."""
        if (program := google_program()) is None:
            raise HTTPException(404, "Google Drive is not installed on this laptop.")
        os.startfile(program)  # noqa: S606

    # Plain `def` endpoints run in a thread, so Credential Manager never blocks the event loop.
    @app.get("/credentials")
    def list_credentials() -> list[ProviderStatus]:
        return [_provider_status(p) for p in PROVIDERS.values()]

    @app.put("/credentials/{provider_id}")
    def put_credentials(
        provider_id: str, values: Annotated[dict[str, str], Body()]
    ) -> ProviderStatus:
        """Blank or missing fields keep their stored value. Values are never sent back."""
        provider = _enabled_provider(provider_id)
        given = {k: v.strip() for k, v in values.items() if v.strip()}
        known = {f.id for f in provider.fields}
        if given.keys() - known:
            raise HTTPException(422, "Unknown field.")
        if given.keys() != known and credentials.read(provider) is None:
            raise HTTPException(422, "Fill in every field.")
        if provider.broker and not given.get("login", "0").isdecimal():
            raise HTTPException(422, "The account number has only digits.")
        credentials.write(provider, given)
        book.cleaner.learn()  # so that the log never shows the new value
        return _provider_status(provider)

    @app.delete("/credentials/{provider_id}")
    def delete_credentials(provider_id: str) -> ProviderStatus:
        provider = _enabled_provider(provider_id)
        credentials.delete(provider)
        return _provider_status(provider)

    @app.post("/credentials/{provider_id}/test")
    async def test_credentials(provider_id: str) -> TestResult:
        provider = _enabled_provider(provider_id)
        keys = await asyncio.to_thread(credentials.read, provider)
        if keys is None:
            raise HTTPException(409, "Save a key first.")
        if provider.broker:
            return await asyncio.to_thread(broker_status, provider.id, log_in=True)
        return await run_test(provider.id, keys)

    @app.post("/brokers/{broker_id}/check")
    def check_broker(broker_id: str) -> TestResult:
        return broker_status(broker_id, log_in=False)

    return app
