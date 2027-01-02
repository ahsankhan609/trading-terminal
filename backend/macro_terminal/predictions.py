"""Starts the predictions: every day after the markets close, and as soon as the app is open again.

The work is done by study_worker.py, in a process of its own.
"""

import asyncio
import contextlib
import json
import logging
import os
import sys
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from .config import Config
from .database import Database
from .jobs import Job, JobFailed
from .study_markets import next_ready

log = logging.getLogger(__name__)

STARTED = datetime.now(UTC)
READING_TAKES = timedelta(minutes=10)  # the prices come first, and they start this when they are in
CORES = "2"  # the laptop is used while the models learn
LOOK_FOR_PRICES = timedelta(minutes=20)  # and then after twice as long each time, up to
LONGEST_WAIT = timedelta(hours=3)  # on holidays and weekends there are none
LOOK_AGAIN = 20.0  # seconds
LINE = 1 << 20  # the longest line that is read from the worker


class Workers:
    """The heavy processes."""

    def __init__(self, config: Config) -> None:
        self._config = config

    async def run(self, what: str, tell: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
        """Returns the last thing it said. Stopping this stops the process too."""
        process = await asyncio.create_subprocess_exec(
            *(sys.executable, "-m", "macro_terminal.study_worker", what, STARTED.isoformat()),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=os.environ | self._settings(),
            limit=LINE,
        )
        errors = asyncio.create_task(process.stderr.read())
        said: dict[str, Any] = {}
        try:
            async for line in process.stdout:
                if line.startswith(b"{"):  # LightGBM can write lines of its own
                    said = json.loads(line)
                    tell(said)
            code = await process.wait()
            if code or "message" not in said:
                text = (await errors).decode(errors="replace")[-3000:]
                log.error("The predictions stopped (%s, code %s): %s", what, code, text)
                raise JobFailed("The calculation stopped. Details are in the log.")
            return said
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
            errors.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await errors

    def _settings(self) -> dict[str, str]:
        """In its environment, because other programs can read a command line."""
        c = self._config
        return {
            "MT_DB_HOST": c.db_host,
            "MT_DB_PORT": str(c.db_port),
            "MT_DB_NAME": c.db_name,
            "MT_DB_USER": c.db_user,
            "MT_DB_PASSWORD": c.db_password.get_secret_value(),
            "MT_API_TOKEN": c.api_token.get_secret_value(),
            # numpy takes every core otherwise, and is slower with them.
            "OPENBLAS_NUM_THREADS": CORES,
            "OMP_NUM_THREADS": CORES,
        }


class _WorkerJob(Job):
    def __init__(self, database: Database, workers: Workers) -> None:
        super().__init__(database)
        self._workers = workers
        self.done: tuple[int, int] | None = None
        self.version = 0  # goes up when a page has something new to show

    def _tell(self, said: dict[str, Any]) -> None:
        self.doing = said.get("doing", self.doing)
        self.done = (said["done"], said["total"]) if "total" in said else None
        if self.done:
            self.doing += f" ({self.done[0]} of {self.done[1]})"


class Predictions(_WorkerJob):
    id = "predictions"
    name = "Predictions"
    about = "Predicts the next 3 days after each market closes, and checks the older predictions"
    after_start = 600.0  # the prices start it as soon as they are there, which is sooner

    def __init__(self, database: Database, workers: Workers) -> None:
        super().__init__(database, workers)
        self.then: Callable[[bool], None] = lambda learned: None
        self._wait: timedelta | None = None

    def after(self, last: datetime) -> datetime:
        """Sooner while the last prices of gold, silver, oil or gas are not loaded yet."""
        usual = next_ready(last) + READING_TAKES
        return min(usual, last + self._wait) if self._wait else usual

    def prices_are_in(self) -> None:
        if not self.paused:
            self.run_now()

    async def work(self) -> dict[str, Any]:
        """The first time it learns, which takes a few minutes."""
        learned = await self._workers.run("learn", self._tell)
        result = await self._workers.run("daily", self._tell)
        if result.pop("waits", False):
            self._wait = min(self._wait * 2, LONGEST_WAIT) if self._wait else LOOK_FOR_PRICES
        else:
            self._wait = None
        self.version += 1
        self.then(bool(learned.get("learned")))
        result["message"] = ". ".join(m for m in (learned["message"], result["message"]) if m)
        return result


class Renewal(_WorkerJob):
    id = "renewal"
    name = "Renewal of the models"
    about = "New models learn every month, and are compared with the old ones each day"
    after_start = 1200.0  # or as soon as the predictions are made

    def __init__(self, database: Database, workers: Workers) -> None:
        super().__init__(database, workers)
        self.tell: Callable[[str], None] = lambda message: None

    def after_predictions(self) -> None:
        if not self.paused and not self.running:
            self.run_now()

    async def work(self) -> dict[str, Any]:
        said = await self._workers.run("renew", self._tell)
        self.version += 1
        for kind in said.get("ready", []):
            self.tell(f"New models for the {kind} did at least as well as the old ones")
        return {"message": said["message"]}


class PastTests(_WorkerJob):
    id = "past_tests"
    name = "Tests from the past"
    about = "Tests new models on every year since 2013. Only once, in an hour or two"
    after_start = 900.0  # or as soon as the models have learned

    def after(self, last: datetime) -> datetime:
        return last + timedelta(days=1)  # finds nothing to do, unless a test was interrupted

    def new_models(self, learned: bool) -> None:
        if (learned or self.last is None) and not self.paused and not self.running:
            self.run_now()

    def _tell(self, said: dict[str, Any]) -> None:
        before = self.done
        super()._tell(said)
        if before != self.done:
            self.version += 1

    async def work(self) -> dict[str, Any]:
        while not await self._database.pool.fetchval(
            "SELECT EXISTS (SELECT FROM task_runs WHERE task = $1)", Predictions.id
        ):
            self.doing = "Waits until the models have learned"
            await asyncio.sleep(LOOK_AGAIN)
        said = await self._workers.run("tests", self._tell)
        self.version += 1
        if said.get("waits"):
            raise JobFailed(said["message"])  # goes on from here in half an hour
        return {"message": said["message"]}
