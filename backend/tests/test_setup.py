import asyncio

import pytest

from macro_terminal import helper, setup
from macro_terminal.config import PROJECT_ROOT, HelperConfig
from macro_terminal.github import UpdateStatus
from macro_terminal.setup import SetupFailed, start_app, write_env


@pytest.fixture
def root(tmp_path):
    example = (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8")
    (tmp_path / ".env.example").write_text(example, encoding="utf-8")
    return tmp_path


def lines(root):
    text = (root / ".env").read_text(encoding="utf-8")
    return dict(x.split("=", 1) for x in text.splitlines() if x and x[0] != "#")


def test_the_first_start_makes_env_and_later_ones_leave_it(root):
    assert write_env(root, free=lambda port: port != 5434)
    made = lines(root)
    assert made["MT_DB_PORT"] == "5435"
    assert len(made["MT_DB_PASSWORD"]) == len(made["MT_HELPER_TOKEN"]) == 48
    assert made["MT_DB_PASSWORD"] != made["MT_HELPER_TOKEN"]
    assert not write_env(root)
    assert lines(root) == made


def test_an_env_from_the_desktop_app_only_gets_the_token(root):
    (root / ".env").write_text("MT_DB_PASSWORD=mine\nMT_DB_PORT=5440\n")
    assert write_env(root)
    made = lines(root)
    assert (made["MT_DB_PASSWORD"], made["MT_DB_PORT"]) == ("mine", "5440")
    assert len(made["MT_HELPER_TOKEN"]) == 48


class Docker:
    def __init__(self, monkeypatch, *, image, fails=""):
        self.asked = []

        def run(arguments, _seconds):
            self.asked.append(arguments[4] if arguments[1] == "compose" else arguments[1])
            if fails and fails in arguments:
                return 1, "a problem"
            return (0 if image or arguments[1] != "image" else 1), "abc"

        monkeypatch.setattr(setup, "run", run)
        monkeypatch.setattr(setup, "READY_TAKES", 0.1)

    def ensure(self, _say, *, database):
        assert not database, "that would start an app that is not built yet"
        self.asked.append("engine")


@pytest.mark.parametrize(("image", "steps"), [(False, ["build", "up"]), (True, ["up"])])
def test_the_app_is_built_only_the_first_time(monkeypatch, tmp_path, image, steps):
    docker, said = Docker(monkeypatch, image=image), []
    monkeypatch.setattr(setup.urllib.request, "urlopen", lambda *_, **__: open(__file__))
    assert start_app(tmp_path, "http://localhost:1", said.append, host=docker) is not image
    assert [a for a in docker.asked if a in ("engine", "build", "up")] == ["engine", *steps]


@pytest.mark.parametrize(
    ("fails", "message"), [("--version", "not installed"), ("up", "internet"), ("", "answer")]
)
def test_the_user_reads_what_is_wrong(monkeypatch, tmp_path, fails, message):
    docker = Docker(monkeypatch, image=True, fails=fails)
    with pytest.raises(SetupFailed, match=message):
        start_app(tmp_path, "http://127.0.0.1:1", lambda _: None, host=docker)


async def test_the_helper_ends_after_an_update(monkeypatch, unused_tcp_port):
    class Done:
        status = UpdateStatus(state="done")

        def update(self):
            pass

    made = []
    kind = helper.Helper

    def make(*given, **named):
        made.append(kind(*given, **named))
        return made[0]

    monkeypatch.setattr(helper, "Helper", make)
    config = HelperConfig(_env_file=None, helper_port=unused_tcp_port, helper_token="t" * 20)
    running = asyncio.create_task(helper.run_helper(config, app=False))
    await asyncio.sleep(0.2)
    assert not running.done()
    made[0]._github = Done()
    await asyncio.to_thread(made[0]._update)
    await asyncio.wait_for(running, 5)
