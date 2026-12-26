"""The folder of the backups, and those that cloud programs keep in step.

The app never signs in to a cloud. It puts the files into the folder that the program of Google
Drive, OneDrive or Dropbox keeps in step, and that program uploads them.
"""

import ctypes
import logging
import os
import re
import shutil
import string
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from .jobs import JobFailed

log = logging.getLogger(__name__)

HOME = Path.home() / "Macro Terminal backups"
FOLDER = "Macro Terminal backups"  # in the cloud
KEEP = 2
NAME = re.compile(r"macro-terminal-(full|before-update)-(\d{4}-\d{2}-\d{2}_\d{4})\.(zip|dump)")

CloudId = Literal["google", "onedrive", "dropbox"]


class Cloud(BaseModel):
    id: CloudId
    name: str
    installed: bool  # its program is on this laptop
    folder: str | None  # None until the user has signed in there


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


def put_in_cloud(name: str, home: Path, copy: str, found: list[Cloud] | None = None) -> str:
    """Copies a file of the backup folder into that of a cloud service. Returns its name."""
    cloud = next(c for c in found or clouds() if c.id == name)
    if cloud.folder is None:
        raise JobFailed(
            f"The backup is on this laptop, but the folder of {cloud.name} is not there."
            f" Open {cloud.name} and sign in."
        )
    folder = Path(cloud.folder) / FOLDER
    try:
        folder.mkdir(exist_ok=True)
        shutil.copyfile(home / copy, folder / copy)
        tidy(folder, "full", KEEP)
    except OSError as exc:
        log.warning("backup to %s: %s", cloud.name, type(exc).__name__)
        raise JobFailed(
            f"The backup is on this laptop, but {cloud.name} did not take it. Is it full?"
        ) from None
    return cloud.name


def files(folder: Path, kind: str) -> list[Path]:
    """The oldest first. Only files with exactly our names, because others are deleted by nobody."""
    if not folder.is_dir():
        return []
    named = ((NAME.fullmatch(p.name), p) for p in folder.iterdir())
    return sorted(p for m, p in named if m and m[1] == kind)


def tidy(folder: Path, kind: str, count: int) -> None:
    for old in files(folder, kind)[:-count]:
        old.unlink(missing_ok=True)
