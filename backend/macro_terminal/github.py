"""Takes a newer version of the program from GitHub, when the user asks for it.

The program runs from its project folder. An update moves that folder to the newest release and
builds the desktop app again. If a step fails, everything is put back as it was. The Python
packages follow at the next start: the running backend uses them now.
"""

import logging
import re
import shutil
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from .config import PROJECT_ROOT, app_version
from .docker_host import run

log = logging.getLogger(__name__)

VERSION = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
APP = Path("app") / "src-tauri" / "target" / "release" / "macro-terminal.exe"
OLD_APP = APP.with_name("macro-terminal-before-update.exe")
BUILD_TAKES = 1800.0


class UpdateFailed(Exception):
    """The message is written for the user."""


class UpdateStatus(BaseModel):
    state: Literal["none", "working", "done", "failed"] = "none"
    message: str = ""


def _number(version: str) -> tuple[int, ...]:
    found = VERSION.match(version)
    return tuple(int(x) for x in found.groups()) if found else ()


def build(root: Path) -> None:
    app, pnpm = str(root / "app"), shutil.which("pnpm") or "pnpm"
    for arguments in (["install", "--frozen-lockfile"], ["tauri", "build", "--no-bundle"]):
        code, output = run([pnpm, "--dir", app, *arguments], BUILD_TAKES)
        if code != 0:
            log.error("pnpm %s: %s", arguments[0], output[-1500:])
            raise UpdateFailed("The new version could not be built")


class GitHub:
    def __init__(
        self,
        root: Path = PROJECT_ROOT,
        make: Callable[[Path], None] = build,
        now: str = "",
        *,
        program: Path | None = APP,  # what is built, if it is a file
        ready: str = "Quit the app beside the clock and open it again.",
    ) -> None:
        self._program = program
        self._ready = ready
        self._root = root
        self._make = make
        self._version = now or app_version()
        self._lock = threading.Lock()
        self.status = UpdateStatus()

    def _git(self, *arguments: str, timeout: float = 60) -> str:
        code, output = run(["git", "-C", str(self._root), *arguments], timeout)
        if code != 0:
            log.warning("git %s: %s", arguments[0], output[-500:])
            raise UpdateFailed("Git could not do it. Is there internet?")
        return output

    def newest(self) -> str | None:
        """The newest release, if it is newer than this one. Blocks."""
        output = self._git("ls-remote", "--tags", "--refs", "origin", "v*")
        tags = re.findall(r"refs/tags/(\S+)", output)
        newest = max((t for t in tags if _number(t)), key=_number, default="")
        return newest if _number(newest) > _number(self._version) else None

    def update(self) -> None:
        """Blocks for some minutes. The result is in `status`."""
        if not self._lock.acquire(blocking=False):
            return
        try:
            version = self._update()
            self._say("done", f"{version} is ready. {self._ready}")
        except UpdateFailed as exc:
            self._say("failed", f"{exc}. Nothing was changed.")
        except Exception as exc:
            log.exception("the update failed")
            self._say("failed", f"It failed ({type(exc).__name__}). Details are in the log.")
        finally:
            self._lock.release()

    def _say(self, state: Literal["working", "done", "failed"], message: str) -> None:
        self.status = UpdateStatus(state=state, message=message)
        log.info("update: %s", message)

    def _update(self) -> str:
        self._say("working", "Looking for the newest version")
        version = self.newest()
        if version is None:
            raise UpdateFailed("This is the newest version already")
        if self._git("status", "--porcelain", "--untracked-files=no"):
            raise UpdateFailed("This folder has changes that are not on GitHub yet")
        before = self._git("rev-parse", "HEAD")
        self._say("working", f"Getting {version}")
        self._git(
            "fetch", "--quiet", "origin", f"refs/tags/{version}:refs/tags/{version}", timeout=300
        )
        if self._git("merge-base", "HEAD", version) != before:
            raise UpdateFailed("This folder has commits that are not on GitHub yet")
        app, old = self._root / (self._program or "none"), self._root / OLD_APP
        moved = False
        try:
            self._git("merge", "--quiet", "--ff-only", version)
            self._say("working", f"Building {version}. This takes a few minutes")
            if app.exists():
                app.replace(old)  # a program that runs can be renamed, but not written
                moved = True
            self._make(self._root)
            if moved and not app.exists():
                raise UpdateFailed("The new version could not be built")
        except BaseException:
            # --keep refuses to touch a file that was changed in the meantime.
            self._git("reset", "--quiet", "--keep", before)
            if moved:
                old.replace(app)
            raise
        return version
