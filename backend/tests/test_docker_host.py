"""Docker itself is never touched: its commands are answered here."""

import asyncio
import sys
import threading

import pytest
from conftest import TOKEN

from macro_terminal import docker_host, startup
from macro_terminal.config import Config
from macro_terminal.database import Database, DatabaseStatus
from macro_terminal.docker_host import DockerHost, DockerProblem, run
from macro_terminal.news import SourceStatus
from macro_terminal.prices import BrokerStatus


class FakeDocker:
    def __init__(self, *, engine=False, container="exited", others=""):
        self.engine, self.container, self.others = engine, container, others
        self.processes = engine
        self.updating = 0  # questions, until its installer has finished
        self.calls = []
        self.start_works = True
        self.up = (0, "")
        self.starts_after = 2  # questions, until the engine answers

    def run(self, arguments, timeout):
        what = " ".join(arguments[1:3])
        match arguments[1]:
            case "version":
                if self.processes and not self.engine:
                    self.starts_after -= 1
                    self.engine = self.starts_after <= 0
                return (0, "29") if self.engine else (1, "")
            case "inspect":
                return (0, self.container) if self.container else (1, "No such object")
            case "compose":
                what = "compose up"
                if self.up[0] == 0:
                    self.container = "running"
                self.calls.append(what)
                return self.up
            case "ps":
                return 0, self.others
            case "stop":
                self.container = "exited"
            case "desktop" if arguments[2] == "start":
                self.calls.append(what)
                self.processes = self.start_works
                return (0, "") if self.start_works else (1, "")
            case "desktop":
                self.engine = self.processes = False
        self.calls.append(what)
        return 0, ""


@pytest.fixture
def host(monkeypatch, tmp_path):
    desktop = tmp_path / "Docker Desktop.exe"
    desktop.touch()

    def make(fake):
        monkeypatch.setattr(docker_host, "run", fake.run)
        monkeypatch.setattr(docker_host, "processes_exist", lambda: fake.processes)

        def is_updating():
            fake.updating -= 1
            return fake.updating >= 0

        monkeypatch.setattr(docker_host, "is_updating", is_updating)

        def startfile(_path):
            fake.calls.append("open the program")
            fake.processes = True

        monkeypatch.setattr(docker_host.os, "startfile", startfile)
        made = DockerHost(tmp_path, desktop)
        monkeypatch.setattr(made._closing, "wait", lambda _s: False)
        return made

    return make


def test_everything_is_off(host):
    fake, said = FakeDocker(), []
    docker = host(fake)
    docker.ensure(said.append)
    assert fake.calls == ["desktop start", "compose up"]
    assert said == ["Starting Docker. This takes about half a minute.", "Starting the database."]
    fake.calls.clear()
    docker.stop()
    assert fake.calls == ["stop --time", "desktop stop"]


def test_what_the_user_started_stays(host):
    fake = FakeDocker(engine=True, container="running")
    docker = host(fake)
    docker.ensure(lambda _: None)
    docker.stop()
    assert fake.calls == []


def test_only_the_database_was_off(host):
    fake = FakeDocker(engine=True)
    docker = host(fake)
    docker.ensure(lambda _: None)
    docker.stop()
    assert fake.calls == ["compose up", "stop --time"]


def test_docker_stays_for_other_containers(host):
    fake = FakeDocker(others="abc123")
    docker = host(fake)
    docker.ensure(lambda _: None)
    docker.stop()
    assert "desktop stop" not in fake.calls


def test_the_program_is_opened_when_the_command_fails(host):
    fake = FakeDocker()
    fake.start_works = False
    host(fake).ensure(lambda _: None)
    assert fake.calls[:2] == ["desktop start", "open the program"]


def test_an_update_of_docker_is_not_disturbed(host):
    fake, said = FakeDocker(), []
    fake.updating = 3
    host_now = host(fake)

    def say(message):
        said.append(message)
        if len(said) == 4:  # the installer has finished, and opens Docker
            fake.processes = True

    host_now.ensure(say)
    assert said[1:4] == ["Docker is updating itself. This can take a few minutes."] * 3
    assert "desktop start" not in fake.calls
    assert "open the program" not in fake.calls


def test_the_installer_is_known_by_its_name(monkeypatch):
    monkeypatch.setattr(docker_host, "_names", lambda: ["docker desktop installer (249122).exe"])
    assert docker_host.is_updating()
    assert not docker_host.processes_exist()


def test_the_first_time_it_is_created(host):
    fake, said = FakeDocker(engine=True, container=""), []
    host(fake).ensure(said.append)
    assert "several minutes" in said[0]


@pytest.mark.parametrize(
    ("output", "message"),
    [("port is already allocated", "Another program uses"), ("other", "could not start")],
)
def test_the_reason_is_told(host, output, message):
    fake = FakeDocker(engine=True)
    fake.up = (1, output)
    with pytest.raises(DockerProblem, match=message):
        host(fake).ensure(lambda _: None)


def test_docker_is_not_installed(host, tmp_path):
    docker = host(FakeDocker())
    (tmp_path / "Docker Desktop.exe").unlink()
    with pytest.raises(DockerProblem, match="not installed"):
        docker.ensure(lambda _: None)


def test_docker_never_answers(host, monkeypatch):
    fake = FakeDocker()
    fake.starts_after = 10**9
    clock = iter(range(0, 10**6, 30))
    monkeypatch.setattr(docker_host.time, "monotonic", lambda: next(clock))
    with pytest.raises(DockerProblem, match="does not start"):
        host(fake).ensure(lambda _: None)


def test_closing_ends_the_wait(monkeypatch, tmp_path):
    fake = FakeDocker()
    fake.starts_after = 10**9
    desktop = tmp_path / "Docker Desktop.exe"
    desktop.touch()
    monkeypatch.setattr(docker_host, "run", fake.run)
    monkeypatch.setattr(docker_host, "processes_exist", lambda: fake.processes)
    docker = DockerHost(tmp_path, desktop)
    waiting = threading.Thread(target=docker.ensure, args=(lambda _: None,))
    waiting.start()
    docker.stop()
    waiting.join(5)
    assert not waiting.is_alive()
    assert "compose up" not in fake.calls


class Host:
    """Says what a real one would, and fails the first time."""

    def __init__(self):
        self.asked = 0

    def ensure(self, say):
        self.asked += 1
        say("Starting Docker.")
        if self.asked == 1:
            raise DockerProblem("Docker does not start.")


async def test_the_database_asks_for_docker_and_can_be_told_to_try_again():
    config = Config(_env_file=None, db_port=1, db_password="unused", api_token=TOKEN)
    host = Host()
    database = Database(config, host)
    task = asyncio.create_task(database.supervise())
    async with asyncio.timeout(20):
        while database.status.docker != "error":
            await asyncio.sleep(0.05)
        assert database.status.message == "Docker does not start."
        database.try_again()
        while database.status.docker != "ok":
            await asyncio.sleep(0.05)
    assert host.asked == 2
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


def states(database, broker="connecting", checked=None):
    brokers = [BrokerStatus(id="icmarkets", name="IC Markets", state=broker, message="m")]
    news = [SourceStatus(id="n", name="N", about="", checked_at=checked)]
    return [s.state for s in startup.steps(database, brokers, news)]


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ({"state": "connecting"}, ["waiting"] * 4),
        ({"state": "connecting", "docker": "starting"}, ["working"] + ["waiting"] * 3),
        ({"state": "error", "docker": "error"}, ["error"] + ["waiting"] * 3),
        ({"state": "connecting", "docker": "ok"}, ["ok", "working", "waiting", "waiting"]),
        ({"state": "error", "docker": "ok"}, ["ok", "error", "waiting", "waiting"]),
        ({"state": "connected", "docker": "ok"}, ["ok", "ok", "working", "working"]),
    ],
)
def test_steps_of_the_start(status, expected):
    assert states(DatabaseStatus(message="", **status)) == expected


def test_a_broker_that_fails_is_shown():
    connected = DatabaseStatus(state="connected", message="", docker="ok")
    assert states(connected, "closed")[2] == "error"
    assert states(connected, "ok")[2] == "ok"


def test_programs_do_not_get_the_pipe_of_the_desktop_app():
    """Git waits for ever on it, because the backend is reading from it."""
    code, output = run([sys.executable, "-c", "import sys; print(repr(sys.stdin.read()))"], 10)
    assert (code, output) == (0, "''")
