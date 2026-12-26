"""Does on Windows what the app in Docker cannot do itself: python -m macro_terminal.helper

- MetaTrader 5: opens it, and passes the lines between the app and mt5_worker.py on.
- The keys in the Windows Credential Manager. The login of the broker never leaves Windows.
- The files of the calendar service, the cloud folders, the measuring of the laptop, updates.

"Start Macro Terminal.cmd" runs it in a window that stays open. It starts Docker and the app first,
and sets them up the first time (setup.py). It listens on this laptop only, and answers only who
knows the token in .env. far.py is the other side.

This app never places orders: nothing here may call an mt5.order_* function.
"""

import asyncio
import contextlib
import hmac
import json
import logging
import logging.handlers
import sys
import threading
import time
import webbrowser
from collections.abc import Callable
from pathlib import Path
from typing import Any

import keyring
import keyring.errors

from . import mt5, setup, updates
from .calendar import folder_of, written_at
from .clouds import HOME, files
from .config import PROJECT_ROOT, HelperConfig
from .credentials import PROVIDERS, service
from .docker_host import DockerProblem
from .github import GitHub, UpdateFailed
from .jobs import JobFailed
from .laptop import Laptop
from .setup import SetupFailed

log = logging.getLogger("macro_terminal.helper")

LONGEST_LINE = 2**24
HIDDEN = "•" * 12  # instead of a value of the broker's login
AGAIN = 75  # tells "Start Macro Terminal.cmd" to start this program again


class Refused(Exception):
    pass


def build(root: Path) -> None:
    """The new version of the app in Docker."""
    try:
        setup.build(root)
        setup.compose(root, "up", "--detach")
    except SetupFailed:
        raise UpdateFailed("The new version could not be built") from None


class Helper:
    def __init__(
        self,
        config: HelperConfig,
        laptop: Laptop | None = None,
        on_update: Callable[[], None] = lambda: None,
    ) -> None:
        self._on_update = on_update
        self._token = config.helper_token.get_secret_value().encode()
        self._terminal = config.icmarkets_terminal
        self._home = config.backup_folder or HOME
        self._program = mt5.Mt5Program(self._terminal)
        self._laptop = laptop or Laptop()
        self._github = GitHub(make=build, program=None, ready="Load the page again to use it.")
        self._broker = {
            (service(p, f), f.id) for p in PROVIDERS.values() for f in p.fields if p.broker
        }
        self._keys = {(service(p, f), f.id) for p in PROVIDERS.values() for f in p.fields}
        self.actions: dict[str, Callable[..., Any]] = {
            "mt5_state": self._mt5_state,
            "mt5_open": self._mt5_open,
            "mt5_close": self._program.close,
            "mt5_check": self._mt5_check,
            "key_get": self._key_get,
            "key_set": self._key_set,
            "key_delete": self._key_delete,
            "calendar_files": self._calendar_files,
            "calendar_file": self._calendar_file,
            "usage": lambda: self._laptop.usage() | {"time": time.time()},
            "disk_free": self._laptop.disk_free,
            "clouds": lambda: [c.model_dump() for c in self._laptop.clouds()],
            "put_in_cloud": self._put_in_cloud,
            "backup_folder": lambda: str(self._home),
            "open_backups": self._open_backups,
            "open_google": self._laptop.open_google,
            "newest": self._github.newest,
            "newer_programs": self._newer_programs,
            "update": lambda: threading.Thread(target=self._update, daemon=True).start(),
            "update_status": lambda: self._github.status.model_dump(),
        }

    # -------------------------------------------------------------------- the actions
    def _mt5_state(self) -> str:
        if not self._terminal.is_file():
            return "missing"
        return "open" if mt5.is_running(self._terminal) else "closed"

    def _mt5_open(self) -> bool:
        self._program.open()
        return self._program.opened

    def _mt5_check(self, provider: str, log_in: bool) -> dict[str, Any]:
        return self._program.check(provider, log_in=log_in).model_dump()

    def _known(self, name: str, field: str) -> None:
        """Other programs keep passwords in the same place."""
        if (name, field) not in self._keys:
            raise Refused("This is not a key of the app.")

    def _key_get(self, name: str, field: str) -> str | None:
        self._known(name, field)
        value = keyring.get_password(name, field)
        return HIDDEN if value is not None and (name, field) in self._broker else value

    def _key_set(self, name: str, field: str, value: str) -> None:
        self._known(name, field)
        keyring.set_password(name, field, value)

    def _key_delete(self, name: str, field: str) -> bool:
        self._known(name, field)
        try:
            keyring.delete_password(name, field)
        except keyring.errors.PasswordDeleteError:
            return False
        return True

    def _calendar_files(self) -> dict[str, int] | None:
        folder = folder_of(self._terminal)
        if folder is None or not (folder / "status.tsv").exists():
            return None
        names = [*written_at(folder), "status.tsv"]
        return {name: (folder / name).stat().st_mtime_ns for name in names}

    def _calendar_file(self, name: str) -> str:
        folder = folder_of(self._terminal)
        if folder is None or name not in {p.name for p in folder.glob("*.tsv")}:
            raise Refused("There is no such file.")
        return (folder / name).read_bytes().decode("utf-16")

    def _put_in_cloud(self, name: str, copy: str) -> str:
        if copy not in {p.name for p in files(self._home, "full")}:
            raise Refused("There is no such backup.")
        return self._laptop.put_in_cloud(name, self._home, copy)

    def _open_backups(self) -> None:
        self._home.mkdir(parents=True, exist_ok=True)
        self._laptop.open_folder(self._home)

    def _newer_programs(self) -> list[dict[str, str]]:
        return [u.model_dump() for u in updates.docker_desktop()]

    def _update(self) -> None:
        self._github.update()
        if self._github.status.state == "done":
            self._on_update()

    # ------------------------------------------------------------------ the connection
    async def serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            token, name, *arguments = json.loads(await reader.readline())
            if not hmac.compare_digest(str(token).encode(), self._token):
                log.warning("somebody asked without the right token")
                return
            if name == "mt5":
                await self._pass_on(reader, writer)
                return
            writer.write(json.dumps(await self._answer(name, arguments)).encode() + b"\n")
            await writer.drain()
        except ValueError, OSError:  # not our own app, or it went away
            pass
        finally:
            writer.close()

    async def _answer(self, name: str, arguments: list[Any]) -> dict[str, Any]:
        try:
            return {"result": await asyncio.to_thread(self.actions[name], *arguments)}
        except (Refused, JobFailed, UpdateFailed) as exc:
            return {"error": str(exc)}
        except Exception as exc:  # the message could hold something private
            log.exception("%s failed", name if name in self.actions else "an unknown action")
            return {"error": f"The Windows helper could not do it ({type(exc).__name__})."}

    async def _pass_on(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        worker = await mt5.Mt5Link(self._terminal)._start()

        async def requests() -> None:
            while line := await reader.readline():
                action, *arguments = json.loads(line)
                if action == "connect":  # only ever to this MetaTrader
                    arguments[0] = str(self._terminal)
                worker.stdin.write(json.dumps([action, *arguments]).encode() + b"\n")
                await worker.stdin.drain()

        async def answers() -> None:
            while line := await worker.stdout.readline():
                writer.write(line)
                await writer.drain()

        tasks = [asyncio.create_task(requests()), asyncio.create_task(answers())]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            with contextlib.suppress(ProcessLookupError):
                worker.kill()
            await worker.wait()


def say(message: str) -> None:
    """To the user, in the window of "Start Macro Terminal.cmd"."""
    log.info("%s", message)
    print(message, flush=True)


def start_app(address: str) -> None:
    try:
        first = setup.start_app(PROJECT_ROOT, address, say)
    except (DockerProblem, SetupFailed) as exc:
        say(f"\n{exc}\nClose this window, and start it again when that is done.")
        return
    except Exception as exc:  # the connection to MetaTrader 5 goes on
        log.exception("the start failed")
        say(f"\nThe app could not be started ({type(exc).__name__}). See data\\helper.log.")
        return
    say(f"\nMacro Terminal is ready: {address}\nKeep this window open. You can minimise it.")
    if first:
        webbrowser.open(address)


async def run_helper(config: HelperConfig, *, app: bool = True) -> None:
    """Ends when a new version of this program wants to start."""
    ended = asyncio.Event()
    loop = asyncio.get_running_loop()
    helper = Helper(config, on_update=lambda: loop.call_soon_threadsafe(ended.set))
    server = await asyncio.start_server(
        helper.serve, "127.0.0.1", config.helper_port, limit=LONGEST_LINE
    )
    log.info("listening on port %d", config.helper_port)
    if app:
        address = f"http://localhost:{config.web_port}"
        threading.Thread(target=start_app, args=[address], daemon=True).start()
    async with server:
        await ended.wait()
        server.close_clients()


def main() -> None:
    folder = PROJECT_ROOT / "data"
    folder.mkdir(exist_ok=True)
    keep = logging.handlers.RotatingFileHandler(
        folder / "helper.log", maxBytes=500_000, backupCount=1, encoding="utf-8"
    )
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[keep],
    )
    if setup.write_env(PROJECT_ROOT):
        say("Made the file .env with random passwords for this computer.")
    config = HelperConfig()
    (config.backup_folder or HOME).mkdir(parents=True, exist_ok=True)  # Docker needs it
    try:
        asyncio.run(run_helper(config))
    except OSError:
        say("Macro Terminal is started already, in another window.")
        sys.exit(1)
    except KeyboardInterrupt:
        sys.exit(1)
    say("Starting the new version.")
    sys.exit(AGAIN)


if __name__ == "__main__":
    main()
