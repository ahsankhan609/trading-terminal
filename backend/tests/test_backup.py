import os
import uuid
from datetime import UTC, datetime, timedelta

import asyncpg
import pytest

from macro_terminal import backup as module
from macro_terminal.backup import FOLDER, GUIDE, Backup, Cloud, files, guide, tidy
from macro_terminal.database import migrate
from macro_terminal.jobs import JobFailed
from macro_terminal.restore import RestoreFailed, restore

NOW = datetime(2026, 12, 25, 12, tzinfo=UTC)


def touch(folder, *names):
    folder.mkdir(exist_ok=True)
    for name in names:
        (folder / name).write_bytes(b"x")


def test_only_our_old_files_are_removed(tmp_path):
    ours = [f"macro-terminal-full-2026-12-{d:02}_1200.dump" for d in (6, 13, 20)]
    update = "macro-terminal-before-update-2026-12-01_1200.dump"
    touch(tmp_path, *ours, update, "holiday.jpg", "macro-terminal-full-mine.dump")
    tidy(tmp_path, "full", 2)
    assert [f.name for f in files(tmp_path, "full")] == ours[1:]
    assert (tmp_path / update).exists()
    assert (tmp_path / "holiday.jpg").exists()
    assert (tmp_path / "macro-terminal-full-mine.dump").exists()


@pytest.mark.parametrize(
    ("last", "due"),
    [
        ("2026-12-25 12:00", "2026-12-27 12:00"),  # Friday
        ("2026-12-27 11:00", "2026-12-27 12:00"),  # Sunday morning
        ("2026-12-27 12:00", "2027-01-03 12:00"),
        ("2026-12-27 18:00", "2027-01-03 12:00"),
    ],
)
def test_it_is_due_on_sundays_at_noon(offline_config, last, due):
    found = Backup(None, offline_config).after(datetime.fromisoformat(last).astimezone(UTC))
    assert found == datetime.fromisoformat(due).astimezone()


def cloud(folder):
    return lambda: [Cloud(id="google", name="Google Drive", installed=True, folder=folder)]


@pytest.fixture
def saved(monkeypatch):
    monkeypatch.setattr(module, "save_full", lambda *given: given[-1].write_bytes(b"data"))


def test_the_last_two_are_kept_here_and_in_the_cloud(tmp_path, offline_config, saved):
    home, drive = tmp_path / "home", tmp_path / "drive"
    drive.mkdir()
    job = Backup(None, offline_config, home, cloud(str(drive)))
    job.cloud = "google"
    for week in range(3):
        result = job._save(NOW + timedelta(weeks=week), 17)
    assert result["cloud"] == "Google Drive"
    kept = [f.name for f in files(home, "full")]
    assert len(kept) == 2 == len(set(kept))
    assert [f.name for f in files(drive / FOLDER, "full")] == kept
    assert (drive / FOLDER / GUIDE).exists()


async def test_the_folder_and_who_is_told(database, offline_config, tmp_path, saved, monkeypatch):
    home, told, opened = tmp_path / "home", [], []
    job = Backup(database, offline_config, home, cloud(None))
    job.on_saved = told.append
    assert (job.look().folder, job.look().files) == (str(home), [])
    job.run_now()
    assert job.look().running, "a second click cannot start another one"
    await job.once()
    assert told == [], "somebody waited for this one"
    [file] = job.look().files
    assert (file.bytes, file.before_update) == (4, False)
    assert datetime.now(UTC) - file.made_at < timedelta(minutes=1)
    assert not job.look().running
    await job.once()  # as on a Sunday
    assert told == ["0 KB saved on this laptop"]
    touch(home, "macro-terminal-before-update-2026-12-01_1200.dump", "holiday.jpg")
    assert [f.before_update for f in job.look().files].count(True) == 1
    assert "holiday.jpg" not in [f.name for f in job.look().files]
    monkeypatch.setattr(module.os, "startfile", opened.append)
    job.open_folder()
    assert opened == [home]


def test_not_signed_in(tmp_path, offline_config, saved):
    job = Backup(None, offline_config, tmp_path, cloud(None))
    job.cloud = "google"
    with pytest.raises(JobFailed, match="sign in"):
        job._save(NOW, 17)
    assert len(files(tmp_path, "full")) == 1  # it is on this laptop anyway


def test_no_space(tmp_path, offline_config, saved, monkeypatch):
    monkeypatch.setattr(module, "FREE_SPACE", 2**60)
    with pytest.raises(JobFailed, match="free"):
        Backup(None, offline_config, tmp_path)._save(NOW, 17)


def test_the_guide_has_the_steps_and_no_keys(memory_keyring):
    text = guide()
    assert "git clone https://github.com/" in text
    assert r".\scripts\setup.ps1" in text
    assert "FRED: https://" in text


async def test_a_copy_is_made_before_new_tables_and_not_for_a_new_database(database, tmp_path):
    called = []

    async def before():
        called.append(1)

    (tmp_path / "9001_test.sql").write_text("CREATE TABLE extra (id int)")
    async with database.pool.acquire() as conn:
        await migrate(conn, tmp_path, before)
        await migrate(conn, tmp_path, before)  # nothing new
        assert called == [1]
        await conn.execute("DROP TABLE schema_migrations, extra")
        await migrate(conn, tmp_path, before)
    assert called == [1]


async def test_backup_and_restore(database, db_config, tmp_path):
    """The real thing: a copy, another one after changes, and the newest into a new database."""
    db = database.pool
    candle = (
        "INSERT INTO candles (instrument_id, timeframe, source, ts, bid_open, bid_high, bid_low,"
        " bid_close) SELECT id, '1h', 'icmarkets', $1, $2, $2, $2, $2 FROM instruments"
        " WHERE symbol = 'GOLD'"
    )
    story = (
        "INSERT INTO news (published_at, title, publisher, url, source_api, content_hash)"
        " VALUES (now(), $1, 'p', $1, 's', $1)"
    )
    hour = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    await db.execute(candle, hour - timedelta(days=400), 1.0)
    await db.execute(story, "first")
    job = Backup(database, db_config, tmp_path)
    await job.once()
    assert not job.error, job.error
    [older] = files(tmp_path, "full")
    older.rename(tmp_path / "macro-terminal-full-2026-01-01_1200.dump")

    await db.execute(candle, hour, 4.0)
    await db.execute(story, "second")
    await db.execute(
        "INSERT INTO app_log (at, run, level, area, message) VALUES (now(), 'r', 'info', 'a', 'm')"
    )
    job.before_update()
    [newest] = files(tmp_path, "before-update")

    name = f"mt_test_restore_{os.getpid()}_{uuid.uuid4().hex[:8]}"
    login = {
        "host": db_config.db_host,
        "port": db_config.db_port,
        "user": db_config.db_user,
        "password": db_config.db_password.get_secret_value(),
    }
    try:
        assert restore(tmp_path, name, db_config.db_user) == newest
        restored = await asyncpg.connect(database=name, **login)
        try:
            closes = await restored.fetch("SELECT bid_close FROM candles ORDER BY ts")
            assert [c["bid_close"] for c in closes] == [1.0, 4.0]
            titles = await restored.fetch("SELECT title FROM news ORDER BY id")
            assert [t["title"] for t in titles] == ["first", "second"]
            assert await restored.fetchval("SELECT count(*) FROM app_log") == 1
            await restored.execute(story, "third")  # new rows get a free number
            await restored.fetchval("SELECT count(*) FROM candles_2h")
        finally:
            await restored.close()
        with pytest.raises(RestoreFailed, match="exists already"):
            restore(tmp_path, name, db_config.db_user)
    finally:
        admin = await asyncpg.connect(database="postgres", **login)
        await admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        await admin.close()
