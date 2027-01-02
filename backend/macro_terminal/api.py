"""HTTP API for the desktop app."""

import asyncio
import contextlib
import hmac
import secrets
import tempfile
import time
import traceback
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any
from zoneinfo import available_timezones

import asyncpg
import httpx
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
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    Field,
    StringConstraints,
    ValidationError,
)
from starlette.applications import Starlette
from starlette.middleware.base import RequestResponseEndpoint

from . import __doc__ as description
from . import (
    agenda,
    ai_models,
    ai_use,
    alerts,
    analyst,
    analyst_facts,
    articles,
    charts,
    choices,
    closing,
    comments,
    credentials,
    drawings,
    events,
    history,
    indicators,
    instrument_page,
    layouts,
    logbook,
    macro,
    macro_report,
    moods,
    mt5,
    news,
    news_links,
    news_prices,
    preparation,
    rates,
    ratings,
    reading,
    relations,
    review_page,
    sentiment,
    session_page,
    start_screen,
    startup,
    study_page,
    tasks,
    trading_page,
    unfinished,
    volume,
)
from .ai_use import Busy, LimitReached, Refused
from .backup import Backup, BackupFolder
from .bell import Bell, Note, Notification, of_alert, of_news, of_notice
from .calendar import Calendar, folder_of
from .calendar_alerts import CalendarAlerts
from .calendar_sources import CalendarSources
from .candles import ICMARKETS_CLOCK
from .clouds import Cloud
from .config import Config, app_version
from .connection_tests import TestResult, run_test
from .credentials import PROVIDERS, Provider
from .database import Database, DatabaseStatus, DatabaseUnavailable
from .docker_host import DockerHost
from .far import (
    CalendarFiles,
    Far,
    FarGitHub,
    FarLaptop,
    FarLink,
    FarProgram,
    HelperFailed,
    HelperMissing,
)
from .figures import Figures
from .github import GitHub, UpdateStatus
from .indicators import INDICATORS, Indicator, Series
from .laptop import Laptop
from .logbook import SLOW, Entry, Logbook
from .macro_alerts import MacroAlerts
from .macro_sources import MacroSources
from .pages import pages
from .predictions import PastTests, Predictions, Renewal, Workers
from .prices import HIDDEN, HIDDEN_SECONDS, Broker, Offered, Prices, Source, UnknownSymbol
from .restore import Restore, RestoreStatus, end_program
from .settings import AppSettings, load_settings, save_settings
from .study import Study
from .trading import Trading
from .updates import Updates
from .weather import Weather
from .yahoo import Yahoo

ALLOWED_ORIGINS = [
    "http://tauri.localhost",  # the installed app on Windows
    "http://localhost:1420",  # the Vite dev server
]

PUSH_SECONDS = 0.03  # a new price is sent within this time
STATUS_SECONDS = 0.5  # and everything else within this
KEEP_SECONDS = 600  # a calculation of the Macro screen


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
TICKET_SECONDS = 300
GROWS = 8  # a backup is about 6 times as large as a database
SPACE_LEFT = 2**30
UNNOTED = {
    "PUT /choices",
    "POST /bell/seen",
    "POST /log",
    "PUT /drawings",  # with every line that is moved
}


def _with(listed: list[str], name: str, wanted: bool) -> list[str]:
    return sorted({*listed, name} if wanted else set(listed) - {name})


def _enabled_provider(provider_id: str) -> Provider:
    provider = PROVIDERS.get(provider_id)
    if provider is None or not provider.enabled:
        raise HTTPException(404, "Unknown provider.")
    return provider


def brokers_for(config: Config, far: Far | None = None) -> list[Broker]:
    if far:
        link, program = FarLink(far, "icmarkets"), FarProgram(far)
        return [Broker("icmarkets", "IC Markets", ICMARKETS_CLOCK, link, program)]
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


class ProfileQuery(volume.Wanted):
    symbol: str
    start: datetime
    end: datetime | None = None


class DaysQuery(volume.Wanted):
    symbol: str
    days: Annotated[int, Field(ge=1, le=60)] = 10
    newest: bool = False


class CalendarPage(BaseModel):
    events: list[events.Event]
    problem: str  # why it may be old


class MacroPage(BaseModel):
    fed: rates.Fed | None
    figures: list[macro.Summary]
    positions: list[macro.Position]
    countries: list[macro.Country]
    fred: bool  # whether there is a key


class AiJob(BaseModel):
    id: str
    name: str
    about: str
    kind: str
    models: list[str]  # that do it, the first one first
    ours: list[str]  # that do it when nothing else is chosen


class AiPage(BaseModel):
    jobs: list[AiJob]
    models: list[ai_use.ModelUse]
    new_day_at: datetime  # when Google's limits of the day start again
    ratings: list[ratings.Record]


class WantedReport(BaseModel):
    symbols: Annotated[list[str], Field(min_length=1, max_length=macro_report.MOST)]
    how: macro_report.How = "strong"


def known_topic(topic: str) -> str:
    if not analyst.known(topic):
        raise ValueError("There is no report about this.")
    return topic


Topic = Annotated[str, AfterValidator(known_topic)]


class WantedAnalysis(BaseModel):
    topic: Topic
    title: Annotated[str, StringConstraints(max_length=200)] = ""
    how: macro_report.How = "strong"


class AskedAnalyst(BaseModel):
    topic: Topic
    question: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=2, max_length=analyst.LONGEST_QUESTION),
    ]


def create_app(
    config: Config,
    brokers: list[Broker] | None = None,
    host: DockerHost | None = None,
    book: Logbook | None = None,
    far: Far | None = None,
) -> Starlette:
    laptop = FarLaptop(far, config.backups) if far else Laptop()
    database = Database(config, host)
    brokers = brokers or brokers_for(config, far)
    book = book or Logbook()
    yahoo = Yahoo()
    book.laptop = laptop
    prices = Prices(database, brokers, yahoo, laptop)
    trading = Trading(database, brokers[0].trade_link, yahoo)
    collector = news.News(database)
    reader = articles.Reader(database, collector)
    linker = news_links.Linker(database, collector, lambda: prices.offered)
    rater = sentiment.Rater(database, collector)
    commenter = comments.Commenter(database, collector)
    later_commenter = comments.LaterCommenter(database, collector)
    top_commenter = comments.TopCommenter(database, collector)
    rating_check = ratings.RatingCheck(database)
    mood_reader = moods.Moods(database, collector, config.models)
    urgent = alerts.Alerts(database)
    github = FarGitHub(far) if far else GitHub()
    backup, updates = Backup(database, config, laptop=laptop), Updates(database, github, laptop)
    company_figures = Figures(database, collector)
    if far:
        files = CalendarFiles(far, Path(tempfile.gettempdir()) / "calendar")
        calendar = Calendar(database, None, bring=files.bring)
    else:
        folder = folder_of(config.icmarkets_terminal) if config.prices else None
        calendar = Calendar(database, folder)
    calendar_sources = CalendarSources(database)
    calendar_alerts = CalendarAlerts(database)
    macro_sources = MacroSources(database, yahoo)
    macro_alerts, reporter = MacroAlerts(database, macro_sources), macro_report.Reporter()
    explaining = analyst.Analyst()
    study_prices, workers = Study(database, yahoo, prices), Workers(config)
    predicting, past_tests = Predictions(database, workers), PastTests(database, workers)
    renewal = Renewal(database, workers)

    def after_predictions(learned: bool) -> None:
        past_tests.new_models(learned)
        renewal.after_predictions()

    study_prices.then, predicting.then = predicting.prices_are_in, after_predictions
    weather, restore = Weather(database), Restore(config, end_program)
    tickets: dict[str, tuple[Path, float]] = {}  # file, and until when
    opened: set[asyncio.Task] = set()  # articles that are read because somebody opened them
    if config.docker:
        database.before_changes = backup.before_update
    work = tasks.Tasks(
        database,
        prices,
        collector,
        [rater, commenter],
        [
            calendar_sources,
            macro_sources,
            company_figures,
            weather,
            study_prices,
            predicting,
            renewal,
            past_tests,
            rating_check,
            mood_reader,
            backup,
            updates,
        ],
    )

    async def news_notes() -> list[Note]:
        return of_news(await urgent.take())

    async def other_notes() -> list[Note]:
        ready = [*reporter.ready, *explaining.ready]
        reporter.ready, explaining.ready = [], []
        return [*map(of_alert, ready), *map(of_notice, work.take_notices())]

    async def calendar_notes() -> list[Note]:
        return [of_alert(alert) for alert in await calendar_alerts.take()]

    async def macro_notes() -> list[Note]:
        return [of_alert(alert) for alert in await macro_alerts.take()]

    bell = Bell(database, [other_notes, news_notes, calendar_notes, macro_notes, trading.notes])

    def tell_about_backup(message: str) -> None:
        notice = tasks.Notice(
            title="Your weekly backup is ready", message=f"{message}.", about="backup"
        )
        work.tell(notice)

    def tell_about_models(message: str) -> None:
        text = f"{message}. Decide on the Predictions page, under Contest."
        work.tell(tasks.Notice(title="New models are ready", message=text, about="models"))

    renewal.tell = tell_about_models

    def use(saved: AppSettings) -> None:
        prices.paused = saved.history_paused
        ai_models.PLAN.chosen = saved.ai_models
        collector.off, urgent.on = set(saved.news_off), saved.alerts
        urgent.others = saved.alert_others
        calendar_alerts.soon = saved.alert_soon
        calendar_alerts.results = saved.alert_results
        calendar_alerts.morning = saved.alert_morning
        macro_alerts.on = saved.alert_macro
        calendar_alerts.timezone = saved.timezone or "UTC"
        work.set_paused(set(saved.paused_tasks))
        backup.timezone = saved.timezone
        work.alerts, backup.cloud = saved.alert_problems, saved.backup_cloud
        backup.on_saved = tell_about_backup if saved.alert_backup else None

    expected_token = config.api_token.get_secret_value().encode()

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        tasks = [asyncio.create_task(database.supervise())]
        tasks.append(asyncio.create_task(book.run(database, in_use)))
        if config.prices:
            tasks.append(asyncio.create_task(prices.run()))
            tasks.append(asyncio.create_task(calendar.run()))
            tasks.append(asyncio.create_task(trading.run()))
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
                await ai_use.USE.load(database.pool)
                break
            except DatabaseUnavailable, asyncpg.PostgresError, asyncpg.InterfaceError, OSError:
                await asyncio.sleep(0.5)
        async with asyncio.TaskGroup() as group:
            group.create_task(collector.run())
            group.create_task(linker.run())
            group.create_task(reader.run())
            group.create_task(rater.run())
            group.create_task(commenter.run())
            group.create_task(later_commenter.run())
            group.create_task(top_commenter.run())
            group.create_task(go_on_with_reports())
            group.create_task(rating_check.run())
            group.create_task(mood_reader.run())
            group.create_task(ai_use.USE.run(database))
            group.create_task(bell.run())
            group.create_task(work.run())
            group.create_task(company_figures.run())
            group.create_task(study_prices.run())
            group.create_task(predicting.run())
            group.create_task(renewal.run())
            group.create_task(past_tests.run())
            group.create_task(weather.run())
            group.create_task(calendar_sources.run())
            group.create_task(macro_sources.run())
            group.create_task(macro_alerts.run())
            if config.docker:  # only one copy of the backend may save the database
                group.create_task(backup.run())
                group.create_task(updates.run())

    async def go_on_with_reports() -> None:
        """Those that were not finished when the app was closed."""
        with contextlib.suppress(DatabaseUnavailable, asyncpg.PostgresError, HTTPException):
            for topic, title, symbols in await unfinished.wanted(database.pool):
                key = await google_key()
                if topic == unfinished.MACRO:
                    reporter.start(database.pool, key, symbols, after_restart=True)
                elif analyst.known(topic):
                    explaining.start(database.pool, key, topic, title=title, after_restart=True)

    def broker_status(broker_id: str, *, log_in: bool) -> TestResult:
        program = next((b.program for b in brokers if b.id == broker_id), None)
        if program is None:
            raise HTTPException(404, "Unknown broker.")
        status = program.check(broker_id, log_in=log_in)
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

    @app.exception_handler(HelperMissing)
    @app.exception_handler(HelperFailed)
    async def no_help(_: Request, exc: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=503)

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
        rater.first = commenter.first = later_commenter.first = symbol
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

    @contextlib.asynccontextmanager
    async def looking() -> AsyncIterator[None]:
        try:
            yield
        except instrument_page.Unknown:
            raise HTTPException(404, "This instrument was not found.") from None
        except mt5.Mt5Unavailable as exc:
            raise HTTPException(503, str(exc)) from None
        except mt5.Mt5RequestFailed:
            raise HTTPException(503, "MetaTrader 5 has no price for it now.") from None

    @app.get("/instrument")
    async def instrument_card(symbol: str, watched: bool = True) -> instrument_page.Card:
        """Without `watched`, `symbol` is the broker's name: its GOLD is a share."""
        async with looking():
            return await instrument_page.card(database.pool, prices, symbol, watched=watched)

    @app.get("/instrument/page")
    async def small_page(symbol: str, watched: bool = True) -> instrument_page.Page:
        async with looking():
            return await instrument_page.page(database.pool, prices, symbol, watched=watched)

    @app.get("/instrument/figures")
    async def figures_of(
        symbol: str, watched: bool = True
    ) -> instrument_page.CompanyFigures | None:
        try:
            async with looking():
                return await instrument_page.company(database.pool, prices, symbol, watched=watched)
        except httpx.HTTPError:  # its text can have the address with the key
            raise HTTPException(503, "Finnhub does not answer now.") from None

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

    async def instrument_of(symbol: str) -> agenda.Instrument:
        if not (found := await agenda.instruments(database.pool, symbol)):
            raise HTTPException(404, "Unknown instrument.")
        return found[0]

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

    @app.get("/drawings")
    async def load_drawings(symbol: str) -> list[dict[str, Any]] | None:
        return await drawings.load(database.pool, (await instrument(symbol))["id"])

    @app.put("/drawings")
    async def save_drawings(new: drawings.Drawings) -> None:
        await drawings.save(database.pool, (await instrument(new.symbol))["id"], new.shapes)

    @app.get("/drawings/templates")
    async def drawing_templates() -> list[drawings.Template]:
        return await drawings.templates(database.pool)

    @app.put("/drawings/templates")
    async def save_drawing_template(template: drawings.Template) -> None:
        await drawings.save_template(database.pool, template)

    @app.delete("/drawings/templates")
    async def delete_drawing_template(tool: str, name: str) -> None:
        await drawings.delete_template(database.pool, tool, name)

    @app.get("/volume/profile")
    async def volume_profile(asked: Annotated[ProfileQuery, Query()]) -> volume.Profile:
        """The volume at each price from `start` until `end`, or until now."""
        row = await instrument(asked.symbol)
        until = asked.end or datetime.now(UTC) + timedelta(days=1)
        try:
            return await volume.profile(database.pool, row, asked.start, until, asked)
        except volume.NoVolume as exc:
            raise HTTPException(422, str(exc)) from None

    @app.get("/volume/days")
    async def volume_days(asked: Annotated[DaysQuery, Query()]) -> list[volume.Day]:
        """One for each trading day: only the newest, or up to `days` before it."""
        row = await instrument(asked.symbol)
        try:
            return await volume.days(database.pool, row, asked.days, asked.newest, asked)
        except volume.NoVolume as exc:
            raise HTTPException(422, str(exc)) from None

    @app.get("/volume/sums")
    async def volume_sums(
        symbol: str,
        timeframe: charts.Timeframe,
        start: datetime,
        end: datetime,
        price: volume.Price = "hlc3",
    ) -> volume.Sums:
        row = await instrument(symbol)
        return await volume.sums(database.pool, row, timeframe, start, end, price)

    @app.get("/news")
    async def list_news(
        watchlist: bool = False,
        symbol: str | None = None,
        moves: bool = True,
        about: str | None = None,
        kind: news.Kind | None = None,
        source: str | None = None,
        urgent: bool = False,
        crypto: bool = False,
        full_text: bool = False,
        saved: bool = False,
        against: bool = False,
        search: Annotated[str, Query(max_length=100)] = "",
        before: int | None = None,
        limit: Annotated[int, Query(ge=1, le=500)] = 50,
    ) -> list[news.Headline]:
        """`against`: only news of 24 hours that the price did not follow."""
        ids = None
        if against:
            ids = await news_prices.other_way(database.pool, prices.snapshot().quotes, symbol)
        wanted = news.Filter(
            watchlist=watchlist,
            symbol=symbol,
            moves=moves,
            about=about,
            kind=kind,
            source=source,
            urgent=urgent,
            crypto=crypto,
            full_text=full_text,
            saved=saved,
            search=search,
            ids=ids,
        )
        found = await news.headlines(database.pool, wanted, before=before, limit=limit)
        return await news_prices.with_prices(database.pool, found)

    @app.get("/news/moods")
    async def news_moods() -> list[news_prices.Mood]:
        """How many good and bad stories each instrument of the watchlist had in 24 hours."""
        return await news_prices.moods(database.pool)

    @app.get("/news/new")
    async def new_news(
        watchlist: AwareDatetime, everything: AwareDatetime, crypto: AwareDatetime, moves: bool
    ) -> dict[str, int]:
        """How much came to each tab since it was looked at. `moves` is about the watchlist."""
        pool = database.pool
        return {
            "watchlist": await news.count_new(
                pool, news.Filter(watchlist=True, moves=moves), watchlist
            ),
            "all": await news.count_new(pool, news.Filter(), everything),
            "crypto": await news.count_new(pool, news.Filter(crypto=True), crypto),
        }

    @app.get("/news/talked")
    async def most_talked() -> list[news_links.Talked]:
        return await news_links.most_talked(database.pool)

    @app.get("/news/sources")
    async def news_sources() -> list[news.SourceStatus]:
        return [*collector.status(), await reader.status(), rater.status(), commenter.status()]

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

    @app.get("/news/{news_id}")
    async def news_story(news_id: int) -> reading.Article:
        if (found := await reading.article(database.pool, linker.index, news_id)) is None:
            raise HTTPException(404, "This news item was not found.")
        if found.readable and config.news:
            task = asyncio.create_task(read_now(news_id))
            opened.add(task)
            task.add_done_callback(opened.discard)
        [priced] = await news_prices.with_prices(database.pool, [found])
        return priced

    async def read_now(news_id: int) -> None:
        with contextlib.suppress(DatabaseUnavailable, asyncpg.PostgresError, httpx.HTTPError):
            await reader.now(news_id)

    @app.put("/news/{news_id}/saved")
    async def keep_news(
        news_id: int,
        saved: Annotated[bool, Body()],
        note: Annotated[str | None, Body(max_length=4000)] = None,
    ) -> None:
        await news.keep(database.pool, news_id, saved=saved, note=note)
        collector.version += 1

    @app.post("/news/{news_id}/read")
    async def news_read(news_id: int) -> None:
        await news.mark_read(database.pool, news_id)
        collector.version += 1  # the other windows show it as read too

    @app.post("/news/{news_id}/comment")
    async def explain_news(news_id: int) -> reading.Article:
        """When somebody opens an item without a comment, or with one from only its headline."""
        await news_story(news_id)
        await read_now(news_id)
        await google_key()
        try:
            async with httpx.AsyncClient() as client:
                await commenter.now(client, news_id)
        except Busy, LimitReached, httpx.HTTPError:
            raise HTTPException(503, "No free model can write now. Please try again.") from None
        except Refused as exc:
            raise HTTPException(503, str(exc)) from None
        return await news_story(news_id)

    @app.get("/calendar")
    async def list_events(start: AwareDatetime, end: AwareDatetime) -> CalendarPage:
        if not timedelta(0) < end - start <= timedelta(days=62):
            raise HTTPException(422, "Ask for at most two months.")
        found = await events.between(database.pool, start, end)
        return CalendarPage(events=found, problem=calendar.problem)

    @app.get("/calendar/agenda")
    async def instrument_agenda(symbol: str, timezone: str = "UTC") -> agenda.Agenda:
        """What happens today, what comes after it, and why the market may be closed."""
        if timezone not in available_timezones():
            raise HTTPException(422, "Unknown time zone.")
        return await agenda.agenda(database.pool, await instrument_of(symbol), timezone)

    @app.get("/calendar/marks")
    async def chart_marks(symbol: str, start: AwareDatetime) -> list[events.Event]:
        return await agenda.marks(database.pool, await instrument_of(symbol), start)

    @app.get("/calendar/{event_id}")
    async def event_details(event_id: str) -> events.Details:
        if (found := await events.details(database.pool, event_id)) is None:
            raise HTTPException(404, "This event was not found.")
        return found

    @app.post("/calendar/{event_id}/note")
    async def explain_event(event_id: str) -> events.Note:
        """Written once for each kind of event, when somebody opens one."""
        found = await event_details(event_id)
        if found.note:
            return found.note
        saved = await asyncio.to_thread(credentials.read, PROVIDERS["google_ai"])
        if saved is None:
            raise HTTPException(409, "Add the Google AI Studio key in Settings.")
        try:
            async with httpx.AsyncClient() as client:
                written = await events.write_note(
                    client, saved["api_key"], found.event, found.url or ""
                )
        except Refused as exc:
            raise HTTPException(503, str(exc)) from None
        except httpx.HTTPError:
            raise HTTPException(503, "Google does not answer.") from None
        await events.save_note(database.pool, found.event, written)
        return written

    kept: dict[str, tuple[int, float, Any]] = {}

    async def once[T](name: str, make: Callable[[], Awaitable[T]]) -> T:
        """Calculated again only with new data, or after some minutes, because prices move too."""
        version, now = macro_sources.version, time.monotonic()
        if (found := kept.get(name)) and found[0] == version and now - found[1] < KEEP_SECONDS:
            return found[2]
        made = await make()
        kept[name] = (version, now, made)
        return made

    @app.get("/macro")
    async def macro_overview() -> MacroPage:
        async def make() -> MacroPage:
            db = database.pool
            return MacroPage(
                fed=await rates.fed(db),
                figures=await macro.figures(db),
                positions=await macro.positions(db),
                countries=await macro.countries(db),
                fred=await asyncio.to_thread(credentials.read, PROVIDERS["fred"]) is not None,
            )

        return await once("overview", make)

    @app.get("/macro/figures/{id}")
    async def macro_figure(id: str) -> macro.FigureDetails:
        if (found := await macro.figure(database.pool, id)) is None:
            raise HTTPException(404, "Unknown figure.")
        return found

    @app.get("/macro/positions/{code}")
    async def macro_position(code: str) -> macro.Shown:
        if (found := await macro.position(database.pool, code)) is None:
            raise HTTPException(404, "There are no reports about this market.")
        found.habits = await analyst_facts.habits_of(database.pool, code)
        return found

    @app.get("/macro/relations")
    async def macro_relations() -> relations.Relations:
        return await once("relations", lambda: relations.relations(database.pool))

    @app.get("/macro/relation")
    async def macro_relation(a: str, b: str) -> macro.Points:
        return await relations.relation(database.pool, a, b)

    @app.get("/macro/impacts")
    async def macro_impacts() -> relations.Impacts:
        return await once("impacts", lambda: relations.impacts(database.pool))

    @app.get("/macro/season")
    async def macro_season(symbol: str) -> relations.Season:
        if (found := await relations.season(database.pool, symbol)) is None:
            raise HTTPException(404, "There are no daily prices of this instrument.")
        return found

    @app.get("/macro/price")
    async def macro_price(symbol: str, since: date | None = None) -> list[relations.Part]:
        return await relations.price(database.pool, symbol, since)

    @app.get("/predictions")
    async def newest_predictions() -> study_page.Today:
        found = await study_page.today(database.pool)
        found.state = study_page.State(
            doing=predicting.doing or study_prices.doing,
            problem=predicting.error or study_prices.error,
            paused=predicting.paused or study_prices.paused,
            next=predicting.next,
            testing=past_tests.doing,
        )
        return found

    @app.get("/predictions/history")
    async def older_predictions(
        filters: Annotated[study_page.Filters, Query()],
    ) -> study_page.History:
        return await study_page.history(database.pool, filters)

    @app.get("/predictions/contest")
    async def contest_of_models(
        kind: study_page.Kind, ahead: study_page.Ahead, against: bool = False
    ) -> study_page.Contest:
        return await study_page.contest(database.pool, kind, ahead, against)

    @app.get("/predictions/renewal")
    async def new_models() -> list[study_page.Renewed]:
        return await study_page.renewed(database.pool)

    @app.post("/predictions/renewal/{kind}/{number}")
    async def decide_about_models(
        kind: study_page.Kind, number: int, use: Annotated[bool, Body(embed=True)]
    ) -> None:
        if not await study_page.decide(database.pool, kind, number, use=use):
            raise HTTPException(409, "These new models cannot be used, or not any more.")
        renewal.version += 1

    @app.get("/predictions/patterns")
    async def patterns_of_model(
        kind: study_page.Kind,
        ahead: study_page.Ahead,
        method: study_page.Method,
        against: bool = False,
        tests: bool = False,
    ) -> study_page.Patterns:
        return await study_page.patterns(database.pool, kind, ahead, against, method, tests=tests)

    @app.get("/predictions/chart")
    async def predictions_on_a_chart(symbol: str, ahead: study_page.Ahead) -> study_page.Calls:
        await instrument_of(symbol)  # it has to be known
        return await study_page.calls(database.pool, symbol, ahead)

    @app.get("/predictions/{id}")
    async def one_prediction(id: int) -> study_page.Opened:
        if (found := await study_page.opened(database.pool, id)) is None:
            raise HTTPException(404, "There is no such prediction.")
        return found

    @app.get("/predictions/{id}/path")
    async def path_of_prediction(id: int, method: study_page.Method) -> study_page.Path:
        if (found := await study_page.path(database.pool, id, method)) is None:
            raise HTTPException(404, "There is no such prediction.")
        return found

    @app.get("/predictions/{id}/similar")
    async def similar_predictions(
        id: int, ahead: study_page.Ahead, method: study_page.Method, against: bool = False
    ) -> list[study_page.Similar]:
        return await study_page.similar(database.pool, id, ahead, against, method)

    @app.put("/predictions/{id}/note")
    async def note_on_prediction(
        id: int, note: Annotated[str, Body(embed=True, max_length=5000)]
    ) -> None:
        if not await study_page.save_note(database.pool, id, note):
            raise HTTPException(404, "There is no such prediction.")

    @app.get("/macro/reports")
    async def macro_reports() -> list[macro_report.Listed]:
        return await macro_report.listed(database.pool)

    @app.get("/macro/reports/progress")
    async def macro_report_progress() -> macro_report.Progress:
        return reporter.progress

    @app.get("/macro/reports/{id}")
    async def macro_report_read(id: int) -> macro_report.Report:
        if (found := await macro_report.read(database.pool, id)) is None:
            raise HTTPException(404, "This report does not exist.")
        return found

    @app.post("/macro/reports")
    async def write_macro_report(wanted: WantedReport) -> macro_report.Progress:
        return reporter.start(database.pool, await google_key(), wanted.symbols, wanted.how)

    @app.post("/macro/reports/stop")
    async def stop_macro_report() -> macro_report.Progress:
        await unfinished.forget(database.pool, unfinished.MACRO)
        return reporter.stop()

    async def google_key() -> str:
        saved = await asyncio.to_thread(credentials.read, PROVIDERS["google_ai"])
        if saved is None:
            raise HTTPException(409, "Add the Google AI Studio key in Settings.")
        return saved["api_key"]

    @app.get("/ai")
    async def ai_page() -> AiPage:
        """What each model did today, and how often its ratings of the news were right."""
        return AiPage(
            jobs=[
                AiJob(
                    id=job.id,
                    name=job.name,
                    about=job.about,
                    kind=job.kind,
                    models=[m.id for m in ai_models.PLAN.models(job.id)],
                    ours=list(job.models),
                )
                for job in ai_models.JOBS.values()
            ],
            models=await ai_use.today(database.pool),
            new_day_at=ai_use.next_day(datetime.now(UTC)),
            ratings=await ratings.records(database.pool),
        )

    @app.get("/analyst")
    async def analyst_report(topic: Topic) -> analyst.Analysis:
        """What is written about one thing on the screen since the app started, if anything."""
        return await explaining.read(database.pool, topic)

    @app.post("/analyst")
    async def write_analyst_report(wanted: WantedAnalysis) -> analyst.Analysis:
        return explaining.start(
            database.pool, await google_key(), wanted.topic, wanted.how, wanted.title
        )

    @app.post("/analyst/stop")
    async def stop_analyst(topic: Annotated[Topic, Body(embed=True)]) -> analyst.Analysis:
        await unfinished.forget(database.pool, topic)
        return explaining.stop(topic)

    @app.post("/analyst/questions")
    async def ask_analyst(asked: AskedAnalyst) -> analyst.Analysis:
        found = explaining.ask(await google_key(), asked.topic, asked.question)
        if found is None:
            raise HTTPException(409, "No more can be asked about this report. Write it again.")
        return found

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
                    snapshot.news = collector.version
                    snapshot.calendar = calendar.version + calendar_sources.version
                    snapshot.bell, snapshot.unseen = bell.newest, bell.unseen
                    snapshot.macro = macro_sources.version
                    snapshot.predictions = predicting.version + renewal.version + past_tests.version
                    snapshot.trading = trading.version
                    snapshot.work = work.summary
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

    @app.get("/bell")
    async def list_notifications() -> list[Notification]:
        return await bell.list()

    @app.post("/bell/seen")
    async def mark_notifications_seen(last: Annotated[int, Body(embed=True)]) -> None:
        await bell.mark_seen(last)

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
        elif task_id in (
            "news",
            "older_news",
            "calendar",
            "figures",
            "study",
            "weather",
            "backup",
            "updates",
            "predictions",
            "renewal",
            "past_tests",
            "moods",
        ):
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

    @app.get("/backups")
    def backup_folder() -> BackupFolder:
        return backup.look()

    @app.post("/backups/open")
    def open_backup_folder() -> None:
        backup.open_folder()

    @app.post("/backups/{name}/ticket")
    def ticket_for_backup(name: str) -> str:
        """A download of the browser cannot send the token, so it gets a path only for this."""
        if (file := backup.file(name)) is None:
            raise HTTPException(404, "This backup is not there any more.")
        now = time.monotonic()
        for old in [t for t, (_, until) in tickets.items() if until < now]:
            del tickets[old]
        ticket = secrets.token_urlsafe(24)
        tickets[ticket] = file, now + TICKET_SECONDS
        return f"/backups/file/{ticket}"

    async def send_backup(request: Request) -> Response:
        file, until = tickets.get(request.path_params["ticket"], (None, 0))
        if file is None or until < time.monotonic() or not file.is_file():
            return PlainTextResponse("Press the download button again.", 404)
        return FileResponse(file, filename=file.name, headers={"Cache-Control": "no-store"})

    app.add_route("/backups/file/{ticket}", send_backup)  # without the token

    @app.get("/restore")
    async def restore_status() -> RestoreStatus:
        return await restore.status()

    @app.put("/restore/file", status_code=202)
    async def bring_back(request: Request, background: BackgroundTasks) -> None:
        """The body is the file. It is loaded beside the data that is in use."""
        size = int(request.headers.get("content-length", 0))
        if await asyncio.to_thread(laptop.disk_free) < size * GROWS + SPACE_LEFT:
            raise HTTPException(507, "There is too little space on this laptop for this backup.")
        if not restore.claim():
            raise HTTPException(409, "A backup is being brought back already.")
        try:
            restore.upload.parent.mkdir(parents=True, exist_ok=True)
            with restore.upload.open("wb") as file:
                async for piece in request.stream():
                    await asyncio.to_thread(file.write, piece)
        except BaseException as exc:
            restore.give_up()
            if isinstance(exc, OSError):
                raise HTTPException(507, "The file could not be saved on this laptop.") from None
            raise
        background.add_task(restore.begin, restore.upload)

    @app.post("/restore/use")
    async def use_backup() -> None:
        """The app ends in here, and Docker starts it again with the other data."""
        if not await restore.use():
            raise HTTPException(409, "There is no backup that is ready.")

    @app.delete("/restore")
    async def forget_backup() -> None:
        await restore.cancel()

    @app.post("/restore/kept/{name}/use")
    async def go_back(name: str) -> None:
        if not await restore.go_back(name):
            raise HTTPException(404, "This data is not there any more.")

    @app.delete("/restore/kept/{name}")
    async def delete_kept(name: str) -> None:
        if not await restore.delete(name):
            raise HTTPException(404, "This data is not there any more.")

    @app.get("/choices")
    async def load_choices() -> choices.Choices:
        return await choices.load(database.pool)

    @app.put("/choices")
    async def save_choices(changes: choices.Changes) -> datetime:
        return await choices.save(database.pool, changes)

    @app.get("/clouds")
    def list_clouds() -> list[Cloud]:
        return laptop.clouds()

    @app.post("/clouds/google/open")
    def open_google_drive() -> None:
        if not laptop.open_google():
            raise HTTPException(404, "Google Drive is not installed on this laptop.")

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

    closing.add_routes(app, brokers, database)
    start_screen.add_routes(app)
    trading_page.add_routes(app, database, trading)
    review_page.add_routes(app, database)
    session_page.add_routes(app, database)
    if config.pages:
        return pages(config.pages, config.api_token.get_secret_value(), app)
    return app
