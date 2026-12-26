"""The steps of the saving screen that the app shows when it is ended with Quit.

Nothing here has to succeed for the app to end: the desktop app ends after a few seconds anyway,
and the backend then closes what it opened, as before.
"""

import asyncio

from fastapi import FastAPI, Request
from pydantic import BaseModel
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

from .database import Database
from .prices import Broker

WAIT_SECONDS = 3.0  # for changes that are still being written


class Saved(BaseModel):
    ok: bool
    message: str


def add_routes(app: FastAPI, brokers: list[Broker], database: Database) -> None:
    writing: set[object] = set()  # one for each request that changes something now
    quiet = asyncio.Event()  # set while there is none
    quiet.set()

    @app.middleware("http")
    async def count_changes(request: Request, call_next: RequestResponseEndpoint) -> Response:
        if request.method in ("GET", "OPTIONS") or "/closing/" in request.url.path:
            return await call_next(request)
        one = object()
        writing.add(one)
        quiet.clear()
        try:
            return await call_next(request)
        finally:
            writing.discard(one)
            if not writing:
                quiet.set()

    @app.post("/closing/database")
    async def finish_writing() -> Saved:
        """Waits until what every window sent is stored."""
        if database.status.state != "connected":
            return Saved(ok=False, message="The database does not answer.")
        try:
            async with asyncio.timeout(WAIT_SECONDS):
                await quiet.wait()
        except TimeoutError:
            return Saved(ok=False, message="A change is still being written.")
        return Saved(ok=True, message="All changes are stored.")

    @app.post("/closing/metatrader")
    async def close_metatrader() -> Saved:
        """Only one that the app opened itself. The quotes do not open it again."""
        ours = [b for b in brokers if b.program and b.program.opened]
        if not ours:
            return Saved(ok=True, message="It was not opened by the app, so it stays open.")
        for broker in ours:
            broker.give_up()
            await broker.stop()
            await asyncio.to_thread(broker.program.close)
        return Saved(ok=True, message="Closed.")
