import subprocess
import sys
import time
from types import SimpleNamespace as NS

import pytest

from macro_terminal import mt5 as link
from macro_terminal.mt5 import check, probe


class FakeMt5:
    """Stands in for the MetaTrader5 package, so tests never open the real program."""

    RES_E_AUTH_FAILED = -6

    def __init__(self, error=None, login=1, trade_mode=0, connected=True):
        self.error = error
        self.account = NS(login=login, trade_mode=trade_mode, company="Broker", server="B-Demo")
        self.terminal = NS(connected=connected)
        self.path = None
        self.closed = False

    def initialize(self, path, timeout):
        self.path = path
        return self.error is None

    def last_error(self):
        return self.error, "text"

    def account_info(self):
        return self.account

    def terminal_info(self):
        return self.terminal

    def shutdown(self):
        self.closed = True


@pytest.fixture
def terminal(tmp_path):
    path = tmp_path / "terminal64.exe"
    path.touch()
    return path


@pytest.mark.parametrize(
    ("fake", "ok", "text"),
    [
        (FakeMt5(), True, "Connected to Broker, demo account (B-Demo)."),
        (FakeMt5(trade_mode=2), True, "real account"),
        (FakeMt5(login=0), False, "not logged in"),
        (FakeMt5(connected=False), False, "no connection"),
        (FakeMt5(error=-6), False, "could not log in"),
        (FakeMt5(error=-10005), False, "did not answer"),
    ],
)
def test_probe_reports_each_state_and_disconnects(monkeypatch, terminal, fake, ok, text):
    monkeypatch.setattr(link, "mt5", fake)
    result = probe(terminal)
    assert result.ok is ok
    assert text in result.message
    assert fake.path == str(terminal), "must name the terminal, or it may attach to another one"
    assert fake.closed


def test_missing_program_is_reported(tmp_path):
    assert "not found" in check(tmp_path / "missing.exe").message


def test_a_hung_mt5_is_stopped(monkeypatch, terminal, tmp_path):
    """Replace the child with one that never answers, and make sure it is really gone."""
    marker = tmp_path / "still-alive"
    hang = f"import time, pathlib; time.sleep(4); pathlib.Path({str(marker)!r}).touch()"
    real_run = subprocess.run
    monkeypatch.setattr(link, "CHECK_TIMEOUT_SECONDS", 1)
    monkeypatch.setattr(
        link.subprocess, "run", lambda _, **kw: real_run([sys.executable, "-c", hang], **kw)
    )
    started = time.monotonic()
    assert "busy" in check(terminal).message
    assert time.monotonic() - started < 3
    time.sleep(4)
    assert not marker.exists()
