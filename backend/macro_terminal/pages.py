"""Serves the built interface for a browser, and the API below /api.

Each screen has an address of its own, such as /chart/GOLD. The page is the same one for all of
them: app/src/lib/address.ts reads there what to show.

The first page carries the API token. Another website that is open in the browser cannot read this
page, so it cannot use the API either. That holds only while the page is asked for by the name of
this laptop: a website can let its own name point here, so other names are refused.
"""

import contextlib
import html
from collections.abc import AsyncIterator
from pathlib import Path

from fastapi import FastAPI
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, PlainTextResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

HOSTS = {"localhost", "127.0.0.1"}
MARK = "<head>"
SCREENS = (
    "markets",
    "charts",
    "news",
    "sentiment",  # old links: it is a part of the news now
    "calendar",
    "macro",
    "predictions",
    "signals",
    "paper",
    "knowledge",
    "capture",
    "settings",
)
RULES = {
    "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline';"
    " img-src 'self' data: https://images.unsplash.com; font-src 'self' data:;"
    " object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "Referrer-Policy": "same-origin",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store",
}


class Assets(StaticFiles):
    """Their names change with their content, so the browser can keep them."""

    def file_response(self, *given, **named) -> Response:
        response = super().file_response(*given, **named)
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


def pages(folder: Path, token: str, api: FastAPI) -> Starlette:
    page = (folder / "index.html").read_text(encoding="utf-8")
    if MARK not in page:
        raise ValueError("The interface was not built correctly.")
    tag = f'<meta name="mt-token" content="{html.escape(token, quote=True)}">'
    page = page.replace(MARK, MARK + tag, 1)

    async def first(request: Request) -> Response:
        if request.url.hostname not in HOSTS:
            return PlainTextResponse("Open http://localhost instead.", 421)
        return HTMLResponse(page, headers=RULES)

    @contextlib.asynccontextmanager
    async def lifespan(_: Starlette) -> AsyncIterator[None]:
        async with api.router.lifespan_context(api):  # a mounted app is not started by itself
            yield

    addresses = ["/", *(f"/{s}" for s in ("chart", "instrument", *SCREENS))]
    return Starlette(
        routes=[
            Mount("/api", api),
            Mount("/assets", Assets(directory=folder / "assets")),
            *(Route(address, first) for address in addresses),
            *(Route(f"{address}/{{rest:path}}", first) for address in addresses[1:]),
        ],
        lifespan=lifespan,
    )
