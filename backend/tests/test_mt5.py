import subprocess
import sys
import time
from types import SimpleNamespace as NS

import pytest

from macro_terminal import credentials
from macro_terminal import mt5 as link
from macro_terminal.credentials import PROVIDERS
from macro_terminal.mt5 import check, probe


class FakeMt5:
    """Stands in for the MetaTrader5 package, so tests never open the real program."""

    RES_E_AUTH_FAILED = -6

    def __init__(self, error=None, login=1, trade_mode=0, connected=True, accepted="investor"):
        self.error = error
        self.account = NS(login=login, trade_mode=trade_mode, company="Broker", server="B-Demo")
        self.terminal = NS(connected=connected)
        self.path = None
        self.accepted, self.logins = accepted, []
        self.closed = False

    def initialize(self, path, timeout, **saved):
        self.path = path
        if saved:
            self.logins.append(saved)
            self.error = None if saved["password"] in (self.accepted, "main") else -6
            self.account.login = saved["login"]
            self.account.trade_allowed = saved["password"] == "main"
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


def save_login(kind="investor"):
    values = {"login": "123", "password": kind, "server": "B-Live"}
    credentials.write(PROVIDERS["icmarkets"], values)


@pytest.mark.parametrize("fake", [FakeMt5(login=0), FakeMt5(error=-6)])
def test_the_saved_login_is_used_when_mt5_is_not_logged_in(monkeypatch, terminal, fake):
    monkeypatch.setattr(link, "mt5", fake)
    assert not probe(terminal, "icmarkets").ok, "nothing is saved yet"
    save_login()
    assert probe(terminal, "icmarkets").ok
    assert fake.logins == [{"login": 123, "password": "investor", "server": "B-Live"}]


def test_a_session_in_mt5_is_left_alone_unless_asked(monkeypatch, terminal):
    fake = FakeMt5()
    monkeypatch.setattr(link, "mt5", fake)
    save_login()
    assert probe(terminal, "icmarkets").ok
    assert not probe(terminal, "mt5").refused
    assert fake.logins == []
    assert probe(terminal, "icmarkets", log_in=True).ok
    assert len(fake.logins) == 1


def test_a_password_that_can_trade_is_removed(monkeypatch, terminal):
    monkeypatch.setattr(link, "mt5", FakeMt5())
    save_login("main")
    result = probe(terminal, "icmarkets", log_in=True)
    assert not result.ok
    assert "can trade" in result.message
    assert credentials.read(PROVIDERS["icmarkets"]) is None


def test_a_refused_login_is_reported_without_the_password(monkeypatch, terminal):
    monkeypatch.setattr(link, "mt5", FakeMt5(login=0))
    save_login("wrong-secret")
    result = probe(terminal, "icmarkets")
    assert (result.ok, result.refused) == (False, True)
    assert "wrong-secret" not in result.model_dump_json()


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


class FakeWindows:
    """Records what Mt5Program does to the real program."""

    def __init__(self, monkeypatch, running):
        self.running, self.asked_to_close = running, 0
        monkeypatch.setattr(link, "_processes", lambda _: [NS(pid=7)] if self.running else [])
        monkeypatch.setattr(link.os, "startfile", self.start)
        monkeypatch.setattr(link.subprocess, "run", self.run)
        monkeypatch.setattr(link.psutil, "wait_procs", lambda *_, **__: ([], []))

    def start(self, *_, **__):
        assert not self.running
        self.running = True

    def run(self, command, **_):
        assert command == ["taskkill", "/PID", "7"], "without /F, which would not let MT5 save"
        self.running, self.asked_to_close = False, self.asked_to_close + 1


def test_mt5_opened_by_the_app_is_closed_with_it(monkeypatch, terminal):
    windows = FakeWindows(monkeypatch, running=False)
    program = link.Mt5Program(terminal)
    program.open()
    program.open()
    assert windows.running
    program.close()
    assert windows.asked_to_close == 1


def test_mt5_opened_by_the_user_is_left_alone(monkeypatch, terminal):
    windows = FakeWindows(monkeypatch, running=True)
    program = link.Mt5Program(terminal)
    program.open()
    program.close()
    assert windows.running
    assert not windows.asked_to_close
