import subprocess
from pathlib import Path

import pytest

from macro_terminal.github import APP, OLD_APP, GitHub, UpdateFailed


def git(folder: Path, *arguments: str) -> str:
    who = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
    done = subprocess.run(  # noqa: S603
        ["git", "-C", str(folder), *who, *arguments],  # noqa: S607
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


@pytest.fixture
def folder(tmp_path):
    """A copy of a project at version 0.1.0, where 0.2.0 and 0.10.0 were published since."""
    origin, copy = tmp_path / "origin", tmp_path / "copy"
    origin.mkdir()
    git(origin, "init", "-q", "-b", "main")
    for version in ("0.1.0", "0.2.0", "0.10.0"):
        (origin / "code.txt").write_text(version)
        git(origin, "add", "code.txt")
        git(origin, "commit", "-q", "-m", version)
        git(origin, "tag", f"v{version}")
        if version == "0.1.0":
            git(tmp_path, "clone", "-q", str(origin), str(copy))
    app = copy / APP
    app.parent.mkdir(parents=True)
    app.write_text("old app")
    return copy


def builds(root: Path) -> None:
    (root / APP).write_text("new app")


def fails(root: Path) -> None:
    (root / APP).write_text("half an app")
    raise UpdateFailed("The new version could not be built")


def test_the_newest_release_is_found(folder):
    assert GitHub(folder, builds, "0.1.0").newest() == "v0.10.0"
    assert GitHub(folder, builds, "0.10.0").newest() is None


def test_an_update(folder):
    github = GitHub(folder, builds, "0.1.0")
    github.update()
    assert github.status.state == "done", github.status.message
    assert (folder / "code.txt").read_text() == "0.10.0"
    assert (folder / APP).read_text() == "new app"
    assert (folder / OLD_APP).read_text() == "old app"
    assert git(folder, "branch", "--show-current") == "main"


def test_a_failed_build_puts_everything_back(folder):
    github = GitHub(folder, fails, "0.1.0")
    github.update()
    assert github.status.state == "failed"
    assert (folder / "code.txt").read_text() == "0.1.0"
    assert (folder / APP).read_text() == "old app"
    assert not (folder / OLD_APP).exists()


def test_own_changes_are_never_touched(folder):
    (folder / "code.txt").write_text("mine")
    github = GitHub(folder, builds, "0.1.0")
    github.update()
    assert "changes that are not on GitHub" in github.status.message
    assert (folder / "code.txt").read_text() == "mine"
    assert (folder / APP).read_text() == "old app"

    git(folder, "commit", "-q", "-a", "-m", "mine")
    github.update()
    assert "commits that are not on GitHub" in github.status.message
    assert (folder / "code.txt").read_text() == "mine"
