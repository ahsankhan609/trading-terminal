"""What the app needs before prices can be shown. The window lists it while it starts."""

from typing import Literal

from pydantic import BaseModel

from .database import DatabaseStatus
from .news import SourceStatus as NewsStatus
from .prices import BrokerStatus


class Step(BaseModel):
    id: str
    name: str
    state: Literal["waiting", "working", "ok", "error"]
    message: str = ""


def steps(
    database: DatabaseStatus, brokers: list[BrokerStatus], news: list[NewsStatus]
) -> list[Step]:
    return [
        _docker(database),
        _database(database),
        *(_broker(b, ready=database.state == "connected") for b in brokers),
        _news(news, ready=database.state == "connected"),
    ]


def _docker(status: DatabaseStatus) -> Step:
    step = Step(id="docker", name="Docker", state="waiting")
    match status.docker:
        case "starting":
            step.state, step.message = "working", status.message
        case "error":
            step.state, step.message = "error", status.message
        case "ok":
            step.state = "ok"
        case _ if status.state == "error":  # it is not started by the app, as in a browser
            step.state = "ok"
    return step


def _database(status: DatabaseStatus) -> Step:
    step = Step(id="database", name="Database", state="waiting")
    if status.state == "connected":
        step.state, step.message = "ok", f"PostgreSQL {status.postgres}"
    elif status.docker in ("starting", "error"):
        pass
    elif status.state == "error":
        step.state, step.message = "error", status.message
    elif status.docker == "ok":
        step.state, step.message = "working", status.message
    return step


def _broker(status: BrokerStatus, *, ready: bool) -> Step:
    step = Step(id=status.id, name=f"MetaTrader 5, {status.name}", state="waiting")
    if status.state in ("ok", "downloading"):
        step.state = "ok"
    elif not ready:
        pass
    elif status.state in ("connecting", "busy"):
        step.state, step.message = "working", status.message
    else:
        step.state, step.message = "error", status.message
    return step


def _news(sources: list[NewsStatus], *, ready: bool) -> Step:
    """It never stops the app: a source that fails is tried again later."""
    step = Step(id="news", name="News", state="waiting")
    on = [s for s in sources if s.state not in ("off", "no_key")]
    checked = sum(s.checked_at is not None for s in on)
    if not on or checked:
        step.state = "ok"
        step.message = f"{checked} of {len(on)} sources checked" if on else ""
    elif ready:
        step.state, step.message = "working", "Asking the sources."
    return step
