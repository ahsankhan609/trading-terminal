"""A full copy of the database every week, on this laptop and in the folder of a cloud service.

The app never signs in to a cloud. It puts the files into the folder that the program of Google
Drive, OneDrive or Dropbox keeps in step, and that program uploads them.

It has everything: prices, news, ratings, comments, drawings, settings and the log. The program
itself is on GitHub. Files that Google Drive deletes stay in its bin for 30 days and use up the
storage, so only the last two copies are kept.
Before the tables are changed by a new version, one more copy is made, only on this laptop.
restore.py brings one back.
"""

import asyncio
import contextlib
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel

from .backup_file import Contents, contents_of, save
from .clouds import KEEP, CloudId, files, tidy
from .config import Config
from .database import Database
from .jobs import Job, JobFailed
from .laptop import Laptop

log = logging.getLogger(__name__)

WEEKDAY, HOUR = 6, 12  # Sunday, when the markets are closed
FREE_SPACE = 3 * 2**30


class BackupFile(BaseModel):
    name: str
    made_at: datetime
    bytes: int
    before_update: bool  # made by itself before a new version changed the tables
    contents: Contents | None  # files of before do not say it


class BackupFolder(BaseModel):
    folder: str
    files: list[BackupFile]  # the newest first
    running: bool
    doing: str
    error: str


class Backup(Job):
    id = "backup"
    name = "Backup"
    about = "A full copy of the database, every Sunday"

    def __init__(
        self,
        database: Database,
        config: Config,
        home: Path | None = None,
        laptop: Laptop | None = None,
    ) -> None:
        super().__init__(database)
        self._config = config
        self._home = home or config.backups
        self._laptop = laptop or Laptop()
        self.cloud: CloudId | None = None  # from the settings
        self.timezone: str | None = None  # the same. In Docker the clock is in UTC
        self.on_saved: Callable[[str], None] | None = None  # after one that nobody asked for
        self._by_hand = False

    async def work(self) -> dict[str, Any]:
        by_hand, self._by_hand = self._by_hand, False
        now = datetime.now(UTC)
        db = self._database.pool
        migrations = await db.fetchval("SELECT count(*) FROM schema_migrations")
        result = await asyncio.to_thread(self._save, now, migrations)
        if self.on_saved and not by_hand:
            self.on_saved(result["message"])
        return result

    def run_now(self) -> None:
        if not self.running:  # a second click does not make a second copy
            self._by_hand = True
            super().run_now()

    def look(self) -> BackupFolder:
        """What is in the folder on this laptop."""
        found = []
        for kind in ("full", "before-update"):
            for file in files(self._home, kind):
                with contextlib.suppress(OSError):  # it was just removed
                    of = file.stat()
                    contents = contents_of(file)
                    made = datetime.fromtimestamp(of.st_mtime, UTC)
                    found.append(
                        BackupFile(
                            name=file.name,
                            made_at=contents.made_at if contents else made,
                            bytes=of.st_size,
                            before_update=kind != "full",
                            contents=contents,
                        )
                    )
        found.sort(key=lambda f: f.made_at, reverse=True)
        return BackupFolder(
            folder=self._laptop.name_of(self._home),
            files=found,
            running=self.running or self._by_hand,
            doing=self.doing,
            error=self.error,
        )

    def file(self, name: str) -> Path | None:
        """One of those that `look` lists."""
        listed = files(self._home, "full") + files(self._home, "before-update")
        return next((f for f in listed if f.name == name), None)

    def open_folder(self) -> None:
        self._home.mkdir(parents=True, exist_ok=True)
        self._laptop.open_folder(self._home)

    def after(self, last: datetime) -> datetime:
        """The first Sunday noon after the last copy. It is made up for if the app was closed."""
        local = last.astimezone(ZoneInfo(self.timezone) if self.timezone else None)
        noon = local.replace(hour=HOUR, minute=0, second=0, microsecond=0)
        noon += timedelta(days=(WEEKDAY - local.weekday()) % 7)
        return noon if noon > local else noon + timedelta(days=7)

    def before_update(self) -> None:
        """Blocks until everything is saved. Called when new tables wait to be made."""
        self._home.mkdir(parents=True, exist_ok=True)
        self._dump("before-update", datetime.now(UTC))
        tidy(self._home, "before-update", 1)

    def _dump(self, kind: str, now: datetime) -> Path:
        if self._laptop.disk_free() < FREE_SPACE:
            raise JobFailed("Less than 3 GB is free on this laptop, so no backup was made.")
        local = now.astimezone(ZoneInfo(self.timezone) if self.timezone else None)
        name = f"macro-terminal-{kind}-{local:%Y-%m-%d_%H%M}.zip"
        part = self._home / f"{name}.part"
        try:
            asyncio.run(save(self._config, part))  # this is a thread of its own
            return part.replace(self._home / name)
        finally:
            part.unlink(missing_ok=True)

    def _save(self, now: datetime, migrations: int) -> dict[str, Any]:
        self._home.mkdir(parents=True, exist_ok=True)
        self.doing = "Saving everything, and reading it again to check it"
        done = self._dump("full", now)
        size = done.stat().st_size
        self.doing = "Copying to the cloud folder"
        where = self._copy(done)
        tidy(self._home, "full", KEEP)
        place = f"on this laptop and in {where}" if where else "on this laptop"
        return {
            "message": f"{_size(size)} saved {place}",
            "bytes": size,
            "cloud": where,
            "migrations": migrations,
        }

    def _copy(self, file: Path) -> str | None:
        """The name of the cloud service that has it now."""
        if self.cloud is None:
            return None
        return self._laptop.put_in_cloud(self.cloud, self._home, file.name)


def _size(count: int) -> str:
    return f"{count / 2**20:.0f} MB" if count >= 2**20 else f"{count / 2**10:.0f} KB"
