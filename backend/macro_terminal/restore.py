"""Brings a backup back, into a new database. The one that is in use is never changed.

    uv run python -m macro_terminal.restore                       # the newest one on this laptop
    uv run python -m macro_terminal.restore "G:\\My Drive\\Macro Terminal backups"

Afterwards it says how to let the app use the new database.
"""

import argparse
import subprocess
import sys
from pathlib import Path

from .backup import HOME, files
from .config import Config
from .docker_host import CONTAINER


def when(file: Path) -> str:
    """The date and time in its name."""
    return file.stem[-15:]


class RestoreFailed(Exception):
    pass


def _run(arguments: list[str], *, stdin=None, check: bool = True) -> str:
    done = subprocess.run(  # noqa: S603
        ["docker", "exec", *(["-i"] if stdin else []), CONTAINER, *arguments],  # noqa: S607
        stdin=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if check and done.returncode != 0:
        raise RestoreFailed(done.stderr.strip()[-800:])
    return done.stdout.strip()


def restore(folder: Path, name: str, user: str) -> Path:
    """Returns the file that was used: the newest one."""
    found = sorted(files(folder, "full") + files(folder, "before-update"), key=when)
    if not found:
        raise RestoreFailed(f"There is no backup in {folder}.")

    def sql(text: str, database: str = name) -> str:
        return _run(["psql", "-U", user, "-d", database, "-v", "ON_ERROR_STOP=1", "-Atc", text])

    if sql(f"SELECT 1 FROM pg_database WHERE datname = '{name}'", "postgres"):  # noqa: S608
        raise RestoreFailed(f"The database {name} exists already. Give another name with --name.")
    sql(f'CREATE DATABASE "{name}"', "postgres")
    sql("CREATE EXTENSION IF NOT EXISTS timescaledb")
    sql("SELECT timescaledb_pre_restore()")
    with found[-1].open("rb") as file:
        # It reports the extension that exists already as an error, so the result is checked below.
        _run(["pg_restore", "-U", user, "-d", name, "--no-owner"], stdin=file, check=False)
    sql("SELECT timescaledb_post_restore()")
    if not int(sql("SELECT count(*) FROM schema_migrations")):
        raise RestoreFailed("The backup is not complete.")
    return found[-1]


def main() -> None:
    parser = argparse.ArgumentParser(description="Bring a backup back, into a new database.")
    parser.add_argument("folder", nargs="?", type=Path, default=HOME)
    parser.add_argument("--name", default="macro_terminal_restored")
    given = parser.parse_args()
    if not given.name.replace("_", "").isalnum():
        sys.exit("The name can have letters, digits and _.")
    print("Restoring. This takes a few minutes.")
    try:
        used = restore(given.folder, given.name, Config(api_token="0" * 16).db_user)
    except RestoreFailed as exc:
        sys.exit(str(exc))
    print("Restored from: " + used.name)
    print(f"To use it, write MT_DB_NAME={given.name} into .env, then quit and open the app.")


if __name__ == "__main__":
    main()
