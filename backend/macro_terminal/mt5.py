"""Read-only link to the MetaTrader 5 program on this laptop.

This app never places orders: nothing here may call an mt5.order_* function.

The MetaTrader5 package can hang for minutes while MT5 is busy, ignoring its own timeout.
So it only ever runs in a child process, which can be stopped.
"""

import asyncio
import contextlib
import json
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Literal

import psutil
from pydantic import BaseModel

from . import credentials

if sys.platform == "win32":  # in Docker, helper.py runs these parts on Windows
    import MetaTrader5 as mt5

CONNECT_TIMEOUT_MS = 15_000
CHECK_TIMEOUT_SECONDS = 40  # connecting, and once more with the saved login
CLOSE_TIMEOUT_SECONDS = 20
CLOSED = "MetaTrader 5 is closed."
ACCOUNT_TYPES = {0: "demo", 1: "contest", 2: "real"}  # mt5.ACCOUNT_TRADE_MODE_...


class Mt5Status(BaseModel):
    ok: bool
    message: str
    refused: bool = False  # the broker did not accept the saved login


def check(terminal: Path, provider: str = "", *, log_in: bool = False) -> Mt5Status:
    """Report which account MT5 is logged in to.

    `provider` names the saved login for when it is not. With `log_in` it is used in any case.
    """
    if not terminal.is_file():
        return Mt5Status(ok=False, message=f"MetaTrader 5 was not found at {terminal}.")
    try:
        child = subprocess.run(  # noqa: S603
            # The child reads the login itself: other programs can see a command line.
            [
                sys.executable,
                "-m",
                "macro_terminal.mt5",
                str(terminal),
                provider,
                "log_in" if log_in else "",
            ],
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=CHECK_TIMEOUT_SECONDS,
            creationflags=subprocess.CREATE_NO_WINDOW,
            check=True,
        )
    except subprocess.TimeoutExpired:
        return Mt5Status(ok=False, message="MT5 is busy. Wait a minute and check again.")
    except subprocess.CalledProcessError:
        return Mt5Status(ok=False, message="The MT5 check failed. Restart MT5 and check again.")
    return Mt5Status.model_validate_json(child.stdout)


def probe(terminal: Path, provider: str = "", *, log_in: bool = False) -> Mt5Status:
    try:
        return probe_connection(str(terminal), provider, log_in=log_in)
    finally:
        mt5.shutdown()  # only disconnects; MT5 itself stays open


def _log_in(terminal: str, provider: credentials.Provider, saved: dict[str, str]) -> Mt5Status:
    """Use the saved login. A password that can trade is not kept: this app only reads."""
    if not mt5.initialize(
        terminal,
        login=int(saved["login"]),
        password=saved["password"],
        server=saved["server"],
        timeout=CONNECT_TIMEOUT_MS,
    ):
        if mt5.last_error()[0] == mt5.RES_E_AUTH_FAILED:
            return Mt5Status(
                ok=False,
                refused=True,
                message="The saved login was refused. Check it in Settings and save it again.",
            )
        return Mt5Status(ok=False, message="MT5 did not answer. Wait a minute and try again.")
    if (account := mt5.account_info()) is not None and account.trade_allowed:
        credentials.delete(provider)
        return Mt5Status(
            ok=False,
            message="This password can trade, so it was removed again. Save the investor password.",
        )
    return Mt5Status(ok=True, message="")


def probe_connection(terminal: str, provider: str = "", *, log_in: bool = False) -> Mt5Status:
    # Always pass the path: without it the package may attach to another broker's MT5.
    ready = not log_in and mt5.initialize(terminal, timeout=CONNECT_TIMEOUT_MS)
    if ready:
        account = mt5.account_info()
        logged_in = account is not None and bool(account.login)
    else:
        logged_in = False
    needed = log_in or (not logged_in if ready else mt5.last_error()[0] == mt5.RES_E_AUTH_FAILED)
    source = credentials.PROVIDERS.get(provider)
    if needed and source and (saved := credentials.read(source)):
        result = _log_in(terminal, source, saved)
        if not result.ok:
            return result
        ready = True
    if not ready:
        code, _ = mt5.last_error()
        if code == mt5.RES_E_AUTH_FAILED:
            return Mt5Status(ok=False, message="MT5 could not log in. Log in again in MT5.")
        return Mt5Status(
            ok=False,
            message="MT5 did not answer. If it just opened, log in to your account "
            "there and check again.",
        )
    account = mt5.account_info()
    info = mt5.terminal_info()
    if account is None or not account.login:
        return Mt5Status(ok=False, message="MT5 is open but not logged in. Log in there.")
    if info is None or not info.connected:
        return Mt5Status(ok=False, message="MT5 is open but has no connection to its broker.")
    kind = ACCOUNT_TYPES.get(account.trade_mode, "unknown")
    return Mt5Status(
        ok=True, message=f"Connected to {account.company}, {kind} account ({account.server})."
    )


def _processes(terminal: Path) -> list[psutil.Process]:
    """This copy of MT5, if it is open. Another broker's copy has the same file name."""
    found = []
    for process in psutil.process_iter(["name", "exe"]):
        if process.info["name"] == terminal.name and process.info["exe"]:
            with contextlib.suppress(OSError):
                if Path(process.info["exe"]).samefile(terminal):
                    found.append(process)
    return found


def is_running(terminal: Path) -> bool:
    return bool(_processes(terminal))


class Mt5Program:
    """Opens MT5 for the user, and closes it again only if it was opened here."""

    def __init__(self, terminal: Path) -> None:
        self.terminal = terminal
        self._lock = threading.Lock()  # the app may close while MT5 is being opened
        self.opened = False

    def open(self) -> None:
        with self._lock:
            if self.terminal.is_file() and not is_running(self.terminal):
                # Minimised, and without taking the keyboard from what the user is doing.
                os.startfile(self.terminal, cwd=self.terminal.parent, show_cmd=7)  # noqa: S606
                self.opened = True

    def check(self, provider: str, *, log_in: bool) -> Mt5Status:
        self.open()
        return check(self.terminal, provider, log_in=log_in)

    def close(self) -> None:
        """Ask MT5 to close, and wait while it saves its files. It is never forced to stop."""
        with self._lock:
            if not self.opened:
                return
            processes = _processes(self.terminal)
            for process in processes:
                subprocess.run(  # noqa: S603
                    ["taskkill", "/PID", str(process.pid)],  # noqa: S607
                    capture_output=True,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    check=False,
                )
            _, left = psutil.wait_procs(processes, timeout=CLOSE_TIMEOUT_SECONDS)
            self.opened = bool(left)  # one that is opened later is not ours to close


class Mt5Unavailable(Exception):
    """MT5 cannot be used now. `state` says why and the message is written for the user."""

    def __init__(self, state: Literal["closed", "busy", "error"], message: str) -> None:
        super().__init__(message)
        self.state = state


class Mt5RequestFailed(Exception):
    """MT5 is connected but did not answer this one request."""


class Mt5Link:
    """The parent's side of mt5_worker: one request at a time, and never a wait without end."""

    def __init__(
        self, terminal: Path, command: list[str] | None = None, provider: str = ""
    ) -> None:
        self._terminal = terminal
        self._provider = provider  # whose saved login to use when MT5 is not logged in
        self._command = command or [sys.executable, "-m", "macro_terminal.mt5_worker"]
        self._child: asyncio.subprocess.Process | None = None
        self.ended = False  # MT5 needs some seconds to close, and connecting would open it again

    def another(self) -> Mt5Link:
        """A second connection to the same MT5."""
        return Mt5Link(self._terminal, self._command, self._provider)

    @property
    def connected(self) -> bool:
        return self._child is not None

    async def connect(self) -> str:
        """Start the worker and connect it. Returns a description of the account."""
        # Connecting would open MT5. Only Mt5Program does that, so it knows what to close.
        if self.ended or not await self._is_running():
            raise Mt5Unavailable("closed", CLOSED)
        self._child = await self._start()
        if self.ended:  # while the worker was started
            await self.stop()
            raise Mt5Unavailable("closed", CLOSED)
        status = Mt5Status.model_validate(
            await self.call(
                "connect", str(self._terminal), self._provider, timeout=CHECK_TIMEOUT_SECONDS
            )
        )
        if status.refused:
            self._provider = ""  # trying again and again could lock the account
        if not status.ok:
            await self.stop()
            state = "closed" if status.message == CLOSED else "error"
            raise Mt5Unavailable(state, status.message)
        return status.message

    async def _is_running(self) -> bool:
        if not self._terminal.is_file():
            raise Mt5Unavailable("error", f"MetaTrader 5 was not found at {self._terminal}.")
        return await asyncio.to_thread(is_running, self._terminal)

    async def _start(self) -> Any:
        return await asyncio.create_subprocess_exec(
            *self._command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            limit=2**24,  # one answer is one line, and 1,440 candles take about 100 kB
            creationflags=subprocess.CREATE_NO_WINDOW,
        )

    async def call(self, action: str, *arguments: Any, timeout: float) -> Any:  # noqa: ASYNC109
        child = self._child
        if child is None:
            raise Mt5Unavailable("error", "Not connected to MT5.")
        try:
            async with asyncio.timeout(timeout):
                child.stdin.write(json.dumps([action, *arguments]).encode() + b"\n")
                await child.stdin.drain()
                line = await child.stdout.readline()
        except TimeoutError:
            await self.stop()
            raise Mt5Unavailable("busy", "MT5 is busy and not answering.") from None
        except OSError:
            line = b""
        except asyncio.CancelledError:
            await self.stop()  # the answer would otherwise be read by the next request
            raise
        if not line:
            await self.stop()
            raise Mt5Unavailable("error", "The connection to MT5 was lost.")
        answer = json.loads(line)
        if "error" not in answer:
            return answer["result"]
        if answer["error"] == "disconnected":
            await self.stop()
            if not await self._is_running():
                raise Mt5Unavailable("closed", CLOSED)
            raise Mt5Unavailable("error", "MT5 has no connection to its broker.")
        raise Mt5RequestFailed(answer["error"])

    async def stop(self) -> None:
        child, self._child = self._child, None
        if child is not None:
            with contextlib.suppress(ProcessLookupError):
                child.kill()
            await child.wait()


if __name__ == "__main__":
    result = probe(Path(sys.argv[1]), sys.argv[2], log_in=sys.argv[3] == "log_in")
    sys.stdout.buffer.write(result.model_dump_json().encode())
