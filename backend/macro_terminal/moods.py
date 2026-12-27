"""Has FinBERT read each headline, and gets its files the first time.

The model may be used for free, but not for business (CC BY-NC-SA 4.0). So it is not a part of this
project: each installation gets its own copy from the page of its makers, always the same version.
"""

import asyncio
import contextlib
import hashlib
import json
import logging
import os
import sys
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple

import httpx

from .database import Database
from .finbert import MODEL, WORDS
from .jobs import DATABASE_ERRORS, Job, JobFailed
from .news import News
from .news_sources import AGENT

log = logging.getLogger(__name__)

URL = "https://huggingface.co/ProsusAI/finbert/resolve/0bc2ac10dda6929bcb1f77ccc43c7ec5c424f031/{}"
SILENCE = 60.0  # seconds without an answer
LOOK = 15.0  # seconds, when there is nothing to read
BACK = timedelta(days=30)
AT_ONCE = 500  # headlines for one process. It needs half a gigabyte only while it reads
CORES = "2"

type Found = list[tuple[int, float]]


class File(NamedTuple):
    name: str
    size: int
    sha256: str


FILES = (
    File(WORDS, 231_508, "07eced375cec144d27c900241f3e339478dec958f92fddbc551f295c992038a3"),
    File(MODEL, 437_965_908, "e5897858ff819aad7629b96ce521ae5477952d03634ef5dd30ed2d76357a9f00"),
)


async def read(folder: Path, texts: list[str], found: Callable[[Found], Any]) -> None:
    """In a process of its own, whose memory is free again afterwards."""
    process = await asyncio.create_subprocess_exec(
        *(sys.executable, "-m", "macro_terminal.finbert", str(folder)),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=os.environ | {"OPENBLAS_NUM_THREADS": CORES, "OMP_NUM_THREADS": CORES},
    )
    errors = asyncio.create_task(process.stderr.read())
    try:
        with contextlib.suppress(BrokenPipeError, ConnectionResetError):  # its error says why
            process.stdin.write(json.dumps(texts).encode())
            await process.stdin.drain()
        process.stdin.close()
        async for line in process.stdout:
            await found(json.loads(line))
        if code := await process.wait():
            text = (await errors).decode(errors="replace")[-2000:]
            log.error("FinBERT stopped (code %s): %s", code, text)
            raise JobFailed("FinBERT stopped. Details are in the log.")
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
        errors.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await errors


class Moods(Job):
    id = "moods"
    name = "Mood of the news"
    about = "FinBERT reads each headline on this laptop: how good or bad is the event"
    after_start = 90.0
    quiet = True  # it runs for each new headline

    def __init__(self, database: Database, news: News, folder: Path) -> None:
        super().__init__(database)
        self._news = news
        self._folder = folder

    async def run(self) -> None:
        """Run until cancelled. It does not wait for a time, but for headlines."""
        await self._restore()
        self.next = datetime.now(UTC) + timedelta(seconds=self.after_start)
        while True:
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._now.wait(), LOOK)
            asked = self._now.is_set()
            self._now.clear()
            if asked or (datetime.now(UTC) >= self.next and not self.paused):
                with contextlib.suppress(*DATABASE_ERRORS):  # the supervisor repairs this
                    if await self._waiting():
                        await self.once()

    def after(self, last: datetime) -> datetime:
        return last

    async def work(self) -> dict[str, Any]:
        await self._get_files()
        done, total = 0, await self._waiting()
        while rows := await self._database.pool.fetch(
            "SELECT id, title FROM news WHERE event_mood IS NULL AND published_at > $1"
            " ORDER BY published_at DESC LIMIT $2",
            datetime.now(UTC) - BACK,
            AT_ONCE,
        ):

            async def save(found: Found, rows=rows) -> None:
                nonlocal done
                await self._database.pool.executemany(
                    "UPDATE news SET event_mood = $2 WHERE id = $1",
                    [(rows[n]["id"], mood) for n, mood in found],
                )
                done += len(found)
                self.doing = f"Reading headlines ({done} of {max(done, total)})"

            self.doing = f"Reading headlines ({done} of {max(done, total)})"
            await read(self._folder, [r["title"] for r in rows], save)
            self._news.version += 1  # not after each group: open pages load the news again
        return {"message": f"{done} headlines read"}

    async def _waiting(self) -> int:
        return await self._database.pool.fetchval(
            "SELECT count(*) FROM news WHERE event_mood IS NULL AND published_at > $1",
            datetime.now(UTC) - BACK,
        )

    async def _get_files(self) -> None:
        missing = [f for f in FILES if not (self._folder / f.name).exists()]
        if not missing:
            return
        self._folder.mkdir(parents=True, exist_ok=True)
        headers = {"User-Agent": AGENT}
        async with httpx.AsyncClient(
            headers=headers, timeout=SILENCE, follow_redirects=True
        ) as client:
            for file in missing:
                await self._get(client, file)

    async def _get(self, client: httpx.AsyncClient, file: File) -> None:
        """A download that was interrupted goes on where it was."""
        part = self._folder / f"{file.name}.part"
        have = part.stat().st_size if part.exists() else 0
        try:
            if have < file.size:
                headers = {"Range": f"bytes={have}-"} if have else {}
                async with client.stream("GET", URL.format(file.name), headers=headers) as answer:
                    if answer.status_code not in (200, 206):
                        raise JobFailed(f"Hugging Face answered {answer.status_code}.")
                    have = have if answer.status_code == 206 else 0
                    with part.open("ab" if have else "wb") as f:
                        async for data in answer.aiter_bytes():
                            have += len(data)
                            if have > file.size:
                                break
                            await asyncio.to_thread(f.write, data)
                            self.doing = f"Getting FinBERT, once ({have / file.size:.0%})"
        except httpx.HTTPError:
            raise JobFailed("FinBERT could not be loaded: Hugging Face does not answer.") from None
        except OSError:
            raise JobFailed("FinBERT could not be saved. Is there room on the disk?") from None
        if have < file.size:
            raise JobFailed("The download of FinBERT stopped. It goes on from there.")
        if have > file.size or await asyncio.to_thread(_sha256, part) != file.sha256:
            part.unlink()
            raise JobFailed("What was loaded is not the FinBERT that was tested.")
        part.replace(self._folder / file.name)


def _sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()
