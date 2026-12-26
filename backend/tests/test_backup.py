import asyncio
import zipfile
from datetime import UTC, datetime, timedelta

import asyncpg
import pytest

from macro_terminal import backup as module
from macro_terminal.backup import Backup
from macro_terminal.backup_file import DATA, GUIDE, check, contents_of, guide
from macro_terminal.clouds import FOLDER, Cloud, files, tidy
from macro_terminal.config import Config
from macro_terminal.database import migrate
from macro_terminal.jobs import JobFailed
from macro_terminal.laptop import Laptop
from macro_terminal.restore import Restore, RestoreFailed, load, newest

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


def test_noon_is_in_the_time_zone_of_the_settings(offline_config):
    job = Backup(None, offline_config)
    job.timezone = "Asia/Karachi"
    sunday = datetime(2026, 12, 27, 7, tzinfo=UTC)  # 12:00 there
    assert job.after(sunday - timedelta(minutes=1)) == sunday
    assert job.after(sunday) == sunday + timedelta(days=7)


def cloud(folder):
    class Fake(Laptop):
        def __init__(self):
            super().__init__()
            self.opened = []

        def clouds(self):
            return [Cloud(id="google", name="Google Drive", installed=True, folder=folder)]

        def open_folder(self, folder):
            self.opened.append(folder)

    return Fake()


@pytest.fixture
def saved(monkeypatch):
    async def save(_config, target):
        target.write_bytes(b"data")  # noqa: ASYNC240

    monkeypatch.setattr(module, "save", save)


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


async def test_the_folder_and_who_is_told(database, offline_config, tmp_path, saved):
    home, told, laptop = tmp_path / "home", [], cloud(None)
    job = Backup(database, offline_config, home, laptop)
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
    job.open_folder()
    assert laptop.opened == [home]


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
    assert "https://github.com/" in text
    assert "Bring back a backup" in text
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


@pytest.fixture
async def admin(db_config):
    """Removes what a backup that was brought back leaves beside the throwaway database."""
    conn = await asyncpg.connect(
        host=db_config.db_host,
        port=db_config.db_port,
        user=db_config.db_user,
        password=db_config.db_password.get_secret_value(),
        database="postgres",
    )
    yield conn
    for row in await conn.fetch("SELECT datname FROM pg_database"):
        if row["datname"].startswith((f"{db_config.db_name}_before_", f"{db_config.db_name}_new")):
            await conn.execute(f'DROP DATABASE "{row["datname"]}" WITH (FORCE)')
    await conn.close()


async def connect(config: Config):
    return await asyncpg.connect(
        host=config.db_host,
        port=config.db_port,
        user=config.db_user,
        password=config.db_password.get_secret_value(),
        database=config.db_name,
    )


async def test_backup_and_restore(database, db_config, tmp_path, admin):
    """The real thing: a copy, more news, the copy instead of it, and back again."""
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
    await db.execute(candle, hour, 4.0)
    await db.execute(story, "first")
    config = db_config.model_copy(update={"backups": tmp_path})
    job = Backup(database, config)
    await job.once()
    assert not job.error, job.error
    [listed] = job.look().files
    assert listed.contents.rows["candles"] == 2
    assert (listed.contents.rows["news"], listed.contents.newest_price) == (1, hour)
    [file] = files(tmp_path, "full")
    assert job.file(file.name) == newest(tmp_path) == file
    assert job.file("../.env") is None
    with zipfile.ZipFile(file) as zipped:
        assert "Bring back a backup" in zipped.read(GUIDE).decode()

    await db.execute(story, "second")
    restarts = []
    restore = Restore(config, lambda: restarts.append(1))
    assert restore.claim()
    assert not restore.claim(), "one at a time"
    await asyncio.to_thread(restore.begin, file)
    status = await restore.status()
    assert (status.state, status.message, status.kept) == ("ready", "", [])
    assert status.contents.rows["news"] == 1
    assert await db.fetchval("SELECT count(*) FROM news") == 2, "nothing has changed yet"

    async def titles():
        conn = await connect(config)
        try:
            await conn.fetchval("SELECT count(*) FROM candles_2h")
            return [r["title"] for r in await conn.fetch("SELECT title FROM news ORDER BY id")]
        finally:
            await conn.close()

    assert await restore.use()
    assert restarts == [1]
    assert await titles() == ["first"]
    conn = await connect(config)
    await conn.execute(story, "third")  # new rows get a free number
    await conn.close()

    [kept] = (await restore.status()).kept
    assert datetime.now(UTC) - kept.until < timedelta(minutes=1)
    assert not await restore.delete("postgres")
    assert not await restore.go_back("postgres")
    assert await restore.go_back(kept.name)
    assert await titles() == ["first", "second"]
    [other] = (await restore.status()).kept
    assert await restore.delete(other.name)
    assert (await restore.status()).kept == []


async def test_a_file_that_lost_something_is_not_used(database, db_config, tmp_path, admin):
    config = db_config.model_copy(update={"backups": tmp_path})
    await Backup(database, config).once()
    [file] = files(tmp_path, "full")
    contents = contents_of(file)

    def changed(name, **parts):
        with zipfile.ZipFile(file) as old, zipfile.ZipFile(tmp_path / name, "w") as new:
            for part in old.namelist():
                new.writestr(part, parts.get(part.split(".")[0], old.read(part)))
        return tmp_path / name

    contents.rows["news"] += 1
    less = changed("less.zip", contents=contents.model_dump_json())
    with pytest.raises(RestoreFailed, match="not complete"):
        await load(less, f"{config.db_name}_new", config)

    data = bytearray(zipfile.ZipFile(file).read(DATA))
    cut = changed("cut.zip", database=bytes(data[: len(data) // 2]))
    with pytest.raises(JobFailed, match="read again"):
        check(config, cut)
    raw = bytearray(file.read_bytes())  # noqa: ASYNC240
    raw[len(raw) // 2] ^= 0xFF  # one wrong bit from a bad download
    (tmp_path / "bad.zip").write_bytes(raw)
    (tmp_path / "photo.zip").write_bytes(b"GIF89a")
    restore = Restore(config, lambda: None)
    for name in ("cut.zip", "bad.zip", "photo.zip"):
        assert restore.claim()
        await asyncio.to_thread(restore.begin, tmp_path / name)
        assert (await restore.status()).state == "failed", name
    left = await admin.fetchval(
        "SELECT count(*) FROM pg_database WHERE datname = $1", f"{config.db_name}_new"
    )
    assert left == 0
    assert await database.pool.fetchval("SELECT count(*) FROM schema_migrations") > 0


async def test_a_backup_of_a_newer_version_waits_for_the_update(
    database, db_config, tmp_path, admin
):
    await database.pool.execute("INSERT INTO schema_migrations VALUES ('9999_later.sql', 'x')")
    config = db_config.model_copy(update={"backups": tmp_path})
    await Backup(database, config).once()
    with pytest.raises(RestoreFailed, match="newer version"):
        await load(newest(tmp_path), f"{config.db_name}_new", config)
