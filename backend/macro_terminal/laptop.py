"""What the app does with the laptop itself, apart from MetaTrader 5 and the keys.

In Docker, far.FarLaptop asks the helper on Windows to do the same.
"""

import os
import shutil
import time
from pathlib import Path
from typing import Any

import psutil

from . import updates
from .clouds import HOME, Cloud, clouds, google_program, put_in_cloud
from .config import PROJECT_ROOT
from .updates import Update

OWN_PROGRAMS = ("macro-terminal", "python", "msedgewebview2")


class Usage:
    """How much of the laptop the app uses."""

    GROUPS = {
        "backend_and_window": ("macro-terminal.exe",),
        "metatrader": ("terminal64.exe",),
        "docker": ("vmmem", "vmmemwsl", "com.docker.backend.exe", "docker desktop.exe"),
    }

    def __init__(self) -> None:
        self._before: dict[int, tuple[float, float]] = {}  # process: created, processor seconds
        self._at = time.monotonic()

    def now(self) -> dict[str, Any]:
        root = self._root()
        ours = {root.pid, *(p.pid for p in root.children(recursive=True))}
        names = {n: group for group, listed in self.GROUPS.items() for n in listed}
        seconds, memory = dict.fromkeys(self.GROUPS, 0.0), dict.fromkeys(self.GROUPS, 0)
        after = {}
        for p in psutil.process_iter(["pid", "name", "cpu_times", "memory_info", "create_time"]):
            info = p.info
            name = (info["name"] or "").lower()
            group = names.get(name)
            # A website that was opened is a child too, in the user's own browser.
            if info["pid"] in ours and name.startswith(OWN_PROGRAMS):
                group = "backend_and_window"
            if group is None or info["cpu_times"] is None or info["memory_info"] is None:
                continue
            used = info["cpu_times"].user + info["cpu_times"].system
            after[info["pid"]] = info["create_time"], used
            created, earlier = self._before.get(info["pid"], (None, used))
            if created == info["create_time"]:
                seconds[group] += used - earlier
            memory[group] += info["memory_info"].rss
        passed = max(0.1, time.monotonic() - self._at)
        self._before, self._at = after, time.monotonic()
        return {
            "processor": {g: round(s / passed * 100, 1) for g, s in seconds.items()},
            "memory_mb": {g: round(m / 2**20) for g, m in memory.items()},
            "memory_free_mb": round(psutil.virtual_memory().available / 2**20),
            "disk_free_gb": round(shutil.disk_usage(PROJECT_ROOT).free / 2**30, 1),
            "time": time.time(),
        }

    @staticmethod
    def _root() -> psutil.Process:
        """The desktop app if it started this backend."""
        me = psutil.Process(os.getpid())
        for parent in me.parents():
            if parent.name().lower() == "macro-terminal.exe":
                return parent
        return me


class Laptop:
    def __init__(self) -> None:
        self._usage = Usage()

    def usage(self) -> dict[str, Any]:
        values = self._usage.now()
        values.pop("time")
        return values

    def disk_free(self) -> int:
        """Bytes."""
        return shutil.disk_usage(HOME.parent).free

    def clouds(self) -> list[Cloud]:
        return clouds()

    def put_in_cloud(self, name: str, home: Path, copy: str) -> str:
        return put_in_cloud(name, home, copy, self.clouds())

    def name_of(self, folder: Path) -> str:
        """How the user knows it."""
        return str(folder)

    def open_folder(self, folder: Path) -> None:
        os.startfile(folder)  # noqa: S606 - our own folder, in the Explorer of Windows

    def open_google(self) -> bool:
        """Google's own program, where the user signs in. The app never sees that."""
        if (program := google_program()) is None:
            return False
        os.startfile(program)  # noqa: S606
        return True

    def newer_programs(self) -> list[Update]:
        return [*updates.python_packages(), *updates.docker_desktop()]
