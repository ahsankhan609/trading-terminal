"""A full copy of the database every week, on this laptop and in the folder of a cloud service.

The app never signs in to a cloud. It puts the files into the folder that the program of Google
Drive, OneDrive or Dropbox keeps in step, and that program uploads them.

It has everything: prices, news, ratings, comments, drawings, settings and the log. The program
itself is on GitHub. Files that Google Drive deletes stay in its bin for 30 days and use up the
storage, so only the last two copies are kept.
Before the tables are changed by a new version, one more copy is made, only on this laptop.
To restore: `uv run python -m macro_terminal.restore`.
"""

import asyncio
import contextlib
import ctypes
import logging
import os
import re
import shutil
import string
import subprocess
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

from .config import Config, app_version
from .credentials import PROVIDERS
from .database import Database
from .docker_host import CONTAINER
from .jobs import Job, JobFailed
from .logbook import code_version
from .updates import GITHUB

log = logging.getLogger(__name__)

HOME = Path.home() / "Macro Terminal backups"
FOLDER = "Macro Terminal backups"  # in the cloud
WEEKDAY, HOUR = 6, 12  # Sunday, when the markets are closed
KEEP = 2
FREE_SPACE = 3 * 2**30
NAME = re.compile(r"macro-terminal-(full|before-update)-(\d{4}-\d{2}-\d{2}_\d{4})\.dump")
GUIDE = "HOW TO RESTORE.txt"

CloudId = Literal["google", "onedrive", "dropbox"]


class Cloud(BaseModel):
    id: CloudId
    name: str
    installed: bool  # its program is on this laptop
    folder: str | None  # None until the user has signed in there


class BackupFile(BaseModel):
    name: str
    made_at: datetime
    bytes: int
    before_update: bool  # made by itself before a new version changed the tables


class BackupFolder(BaseModel):
    folder: str
    files: list[BackupFile]  # the newest first
    running: bool
    doing: str
    error: str


def _google_drive() -> Path | None:
    """Google's program shows a drive of its own, or a folder in the user's home."""
    label = ctypes.create_unicode_buffer(261)
    kernel = ctypes.windll.kernel32
    for number, letter in enumerate(string.ascii_uppercase):
        if not kernel.GetLogicalDrives() >> number & 1:
            continue
        root = f"{letter}:\\"
        if kernel.GetDriveTypeW(root) not in (2, 3):  # a network drive could take long to answer
            continue
        found = kernel.GetVolumeInformationW(root, label, 261, None, None, None, None, 0)
        if found and label.value == "Google Drive":
            return next((p for p in Path(root).iterdir() if p.is_dir() and p.name[0] != "."), None)
    mirrored = Path.home() / "My Drive"
    return mirrored if mirrored.is_dir() else None


def google_program() -> Path | None:
    folder = Path(os.environ["ProgramFiles"]) / "Google" / "Drive File Stream"
    found = sorted(folder.glob("*/GoogleDriveFS.exe"), key=lambda p: p.stat().st_mtime)
    return found[-1] if found else None


def clouds() -> list[Cloud]:
    google = _google_drive()
    onedrive = os.environ.get("OneDriveConsumer") or os.environ.get("OneDrive")
    if onedrive and not Path(onedrive).is_dir():
        onedrive = None
    dropbox = Path.home() / "Dropbox"
    return [
        Cloud(
            id="google",
            name="Google Drive",
            installed=google is not None or google_program() is not None,
            folder=str(google) if google else None,
        ),
        Cloud(id="onedrive", name="OneDrive", installed=onedrive is not None, folder=onedrive),
        Cloud(
            id="dropbox",
            name="Dropbox",
            installed=dropbox.is_dir(),
            folder=str(dropbox) if dropbox.is_dir() else None,
        ),
    ]


def files(folder: Path, kind: str) -> list[Path]:
    """The oldest first. Only files with exactly our names, because others are deleted by nobody."""
    if not folder.is_dir():
        return []
    named = ((NAME.fullmatch(p.name), p) for p in folder.iterdir())
    return sorted(p for m, p in named if m and m[1] == kind)


def tidy(folder: Path, kind: str, count: int) -> None:
    for old in files(folder, kind)[:-count]:
        old.unlink(missing_ok=True)


def guide() -> str:
    """What someone needs to run the app again on another laptop."""
    keys = "\n".join(f"   - {p.name}: {p.signup_url}" for p in PROVIDERS.values() if p.enabled)
    return f"""Macro Terminal {app_version()}, code version {code_version()}

These files hold the whole database: prices, news, ratings, comments, drawings, settings, log.
The program itself is on GitHub. To get everything back on a new laptop:

1. Install Docker Desktop, Git, uv, Node.js with pnpm, Rust, and the MetaTrader 5 of IC Markets.
2. Get the program:
   git clone {GITHUB}
3. In its folder:
   .\\scripts\\setup.ps1
4. Bring the newest backup back. Give the folder of these files:
   uv run --project backend --directory backend python -m macro_terminal.restore "THIS FOLDER"
   At the end it says which line to write into the file .env.
5. Start the app, and enter your keys in Settings. They are never in a backup:
{keys}
"""


def _docker(arguments: list[str], target: Path) -> None:
    """Run a program in the database container and keep what it writes."""
    with target.open("wb") as file, (target.with_suffix(".log")).open("w+b") as errors:
        process = subprocess.Popen(  # noqa: S603
            ["docker", "exec", CONTAINER, *arguments],  # noqa: S607
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=errors,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if process.stdout is None:
            raise JobFailed("The backup could not be started.")
        shutil.copyfileobj(process.stdout, file, 2**20)
        code = process.wait()
        errors.seek(0)
        text = errors.read().decode(errors="replace")
    target.with_suffix(".log").unlink()
    if code != 0:
        log.error("backup: %s", text[-500:])
        target.unlink(missing_ok=True)
        raise JobFailed("The database could not be saved. It is tried again.")


def save_full(database: str, user: str, target: Path) -> None:
    _docker(["pg_dump", "-U", user, "-d", database, "-Fc", "--compress=zstd:1"], target)
    with target.open("rb") as file:  # can it be read again?
        check = subprocess.run(  # noqa: S603
            ["docker", "exec", "-i", CONTAINER, "pg_restore", "--list"],  # noqa: S607
            stdin=file,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
            check=False,
        )
    if check.returncode != 0:
        target.unlink()
        raise JobFailed("The backup could not be read again, so it was not kept.")


class Backup(Job):
    id = "backup"
    name = "Backup"
    about = "A full copy of the database, every Sunday"

    def __init__(
        self,
        database: Database,
        config: Config,
        home: Path = HOME,
        find_clouds: Callable[[], list[Cloud]] = clouds,
    ) -> None:
        super().__init__(database)
        self._config = config
        self._home = home
        self._find_clouds = find_clouds
        self.cloud: CloudId | None = None  # from the settings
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
                    made = datetime.fromtimestamp(of.st_mtime, UTC)
                    found.append(
                        BackupFile(
                            name=file.name,
                            made_at=made,
                            bytes=of.st_size,
                            before_update=kind != "full",
                        )
                    )
        found.sort(key=lambda f: f.made_at, reverse=True)
        return BackupFolder(
            folder=str(self._home),
            files=found,
            running=self.running or self._by_hand,
            doing=self.doing,
            error=self.error,
        )

    def open_folder(self) -> None:
        self._home.mkdir(parents=True, exist_ok=True)
        os.startfile(self._home)  # noqa: S606 - our own folder, in the Explorer of Windows

    def after(self, last: datetime) -> datetime:
        """The first Sunday noon after the last copy. It is made up for if the app was closed."""
        local = last.astimezone()
        noon = local.replace(hour=HOUR, minute=0, second=0, microsecond=0)
        noon += timedelta(days=(WEEKDAY - local.weekday()) % 7)
        return noon if noon > local else noon + timedelta(days=7)

    def before_update(self) -> None:
        """Blocks until everything is saved. Called when new tables wait to be made."""
        self._home.mkdir(parents=True, exist_ok=True)
        self._dump("before-update", datetime.now(UTC))
        tidy(self._home, "before-update", 1)

    def _dump(self, kind: str, now: datetime) -> Path:
        if shutil.disk_usage(self._home).free < FREE_SPACE:
            raise JobFailed("Less than 3 GB is free on this laptop, so no backup was made.")
        name = f"macro-terminal-{kind}-{now:%Y-%m-%d_%H%M}.dump"
        part = self._home / f"{name}.part"
        try:
            save_full(self._config.db_name, self._config.db_user, part)
            return part.replace(self._home / name)
        finally:
            part.unlink(missing_ok=True)

    def _save(self, now: datetime, migrations: int) -> dict[str, Any]:
        self._home.mkdir(parents=True, exist_ok=True)
        self.doing = "Saving everything"
        done = self._dump("full", now)
        (self._home / GUIDE).write_text(guide(), encoding="utf-8")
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
        cloud = next(c for c in self._find_clouds() if c.id == self.cloud)
        if cloud.folder is None:
            raise JobFailed(
                f"The backup is on this laptop, but the folder of {cloud.name} is not there."
                f" Open {cloud.name} and sign in."
            )
        folder = Path(cloud.folder) / FOLDER
        try:
            folder.mkdir(exist_ok=True)
            for wanted in (file, self._home / GUIDE):
                shutil.copyfile(wanted, folder / wanted.name)
            tidy(folder, "full", KEEP)
        except OSError as exc:
            log.warning("backup to %s: %s", cloud.name, type(exc).__name__)
            raise JobFailed(
                f"The backup is on this laptop, but {cloud.name} did not take it. Is it full?"
            ) from None
        return cloud.name


def _size(count: int) -> str:
    return f"{count / 2**20:.0f} MB" if count >= 2**20 else f"{count / 2**10:.0f} KB"
