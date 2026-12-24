"""Read-only link to the MetaTrader 5 program on this laptop.

This app never places orders: nothing here may call an mt5.order_* function.

The MetaTrader5 package can hang for minutes while MT5 is busy, ignoring its own timeout.
So it only ever runs in a child process, which can be stopped.
"""

import subprocess
import sys
from pathlib import Path

import MetaTrader5 as mt5
from pydantic import BaseModel

CONNECT_TIMEOUT_MS = 15_000
CHECK_TIMEOUT_SECONDS = 25
ACCOUNT_TYPES = {
    mt5.ACCOUNT_TRADE_MODE_DEMO: "demo",
    mt5.ACCOUNT_TRADE_MODE_CONTEST: "contest",
    mt5.ACCOUNT_TRADE_MODE_REAL: "real",
}


class Mt5Status(BaseModel):
    ok: bool
    message: str


def check(terminal: Path) -> Mt5Status:
    """Open MT5 if it is closed, and report which account it is logged in to."""
    if not terminal.is_file():
        return Mt5Status(ok=False, message=f"MetaTrader 5 was not found at {terminal}.")
    try:
        child = subprocess.run(  # noqa: S603
            [sys.executable, "-m", "macro_terminal.mt5", str(terminal)],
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


def probe(terminal: Path) -> Mt5Status:
    try:
        # Always pass the path: without it the package may attach to another broker's MT5.
        if not mt5.initialize(str(terminal), timeout=CONNECT_TIMEOUT_MS):
            code, _ = mt5.last_error()
            if code == mt5.RES_E_AUTH_FAILED:
                return Mt5Status(ok=False, message="MT5 could not log in. Log in again in MT5.")
            return Mt5Status(
                ok=False,
                message="MT5 did not answer. If it just opened, log in to your demo account "
                "there and check again.",
            )
        account = mt5.account_info()
        info = mt5.terminal_info()
        if account is None or not account.login:
            return Mt5Status(
                ok=False, message="MT5 is open but not logged in. Open a demo account in it."
            )
        if info is None or not info.connected:
            return Mt5Status(ok=False, message="MT5 is open but has no connection to its broker.")
        kind = ACCOUNT_TYPES.get(account.trade_mode, "unknown")
        return Mt5Status(
            ok=True, message=f"Connected to {account.company}, {kind} account ({account.server})."
        )
    finally:
        mt5.shutdown()  # only disconnects; MT5 itself stays open


if __name__ == "__main__":
    sys.stdout.buffer.write(probe(Path(sys.argv[1])).model_dump_json().encode())
