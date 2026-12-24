"""HTTP API for the desktop app."""

import asyncio
import contextlib
import hmac
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import Body, Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ValidationError

from . import __doc__ as description
from . import credentials, mt5
from .config import Config
from .connection_tests import TestResult, run_test
from .credentials import PROVIDERS, Provider
from .database import Database, DatabaseStatus, DatabaseUnavailable
from .settings import AppSettings, load_settings, save_settings

ALLOWED_ORIGINS = [
    "http://tauri.localhost",  # the installed app on Windows
    "http://localhost:1420",  # the Vite dev server
]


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
    fields: list[CredentialField]


class Instrument(BaseModel):
    symbol: str
    name: str
    asset_class: str
    is_reference: bool
    price_decimals: int
    aliases: list[str]


def _provider_status(provider: Provider) -> ProviderStatus:
    return ProviderStatus(
        id=provider.id,
        name=provider.name,
        purpose=provider.purpose,
        signup_url=provider.signup_url,
        enabled=provider.enabled,
        configured=provider.enabled and credentials.read(provider) is not None,
        fields=[CredentialField(id=f.id, label=f.label, secret=f.secret) for f in provider.fields],
    )


def _enabled_provider(provider_id: str) -> Provider:
    provider = PROVIDERS.get(provider_id)
    if provider is None or not provider.enabled:
        raise HTTPException(404, "Unknown provider.")
    return provider


def create_app(config: Config) -> FastAPI:
    database = Database(config)
    expected_token = config.api_token.get_secret_value().encode()

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        supervisor = asyncio.create_task(database.supervise())
        yield
        supervisor.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await supervisor

    def require_token(x_mt_token: Annotated[str, Header()] = "") -> None:
        if not hmac.compare_digest(x_mt_token.encode(), expected_token):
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

    @app.exception_handler(DatabaseUnavailable)
    async def database_unavailable(_: Request, exc: DatabaseUnavailable) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=503)

    @app.get("/health")
    async def health() -> DatabaseStatus:
        return database.status

    @app.get("/instruments")
    async def instruments() -> list[Instrument]:
        rows = await database.pool.fetch(
            "SELECT symbol, name, asset_class, is_reference, price_decimals, aliases"
            " FROM instruments ORDER BY sort_order"
        )
        return [Instrument(**r) for r in rows]

    @app.get("/settings")
    async def get_settings() -> AppSettings:
        return await load_settings(database.pool)

    @app.put("/settings")
    async def put_settings(changes: Annotated[dict[str, Any], Body()]) -> AppSettings:
        try:
            return await save_settings(database.pool, changes)
        except ValidationError as exc:
            fields = ", ".join(str(e["loc"][0]) for e in exc.errors())
            raise HTTPException(422, f"Invalid value for: {fields}.") from None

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
        credentials.write(provider, given)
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
        return await run_test(provider.id, keys)

    @app.post("/mt5/check")
    def check_mt5() -> mt5.Mt5Status:
        return mt5.check(config.mt5_terminal)

    return app
