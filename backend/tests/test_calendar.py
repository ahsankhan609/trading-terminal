import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from macro_terminal.calendar import Calendar, folder_of
from macro_terminal.candles import ICMARKETS_CLOCK, utc_to_server

KINDS = (
    "id country currency name code type sector frequency time_mode unit multiplier digits"
    " importance source_url"
).split()
VALUES = (
    "id event_id time period revision actual previous revised_previous forecast impact"
).split()
NOW = datetime.now(UTC).replace(microsecond=0)
AHEAD = timedelta(seconds=utc_to_server(NOW, ICMARKETS_CLOCK) - NOW.timestamp())


def write(folder, name, columns, rows, at=NOW):
    lines = ["\t".join(columns), *("\t".join(str(v) for v in row) for row in rows)]
    (folder / name).write_text("\n".join(lines) + "\n", encoding="utf-16")
    os.utime(folder / name, (at.timestamp(), at.timestamp()))


def value(number, event, time, actual="", forecast=""):
    server = int((time + AHEAD).timestamp())
    impact = "CALENDAR_IMPACT_POSITIVE" if actual else "CALENDAR_IMPACT_NA"
    return number, event, server, 1793491200, 0, actual, 3700000, "", forecast, impact


def status(folder, at=NOW, ahead=AHEAD):
    rows = [(1, int(at.timestamp()), int((at + ahead).timestamp()), 5, 1, "")]
    write(folder, "status.tsv", "version utc server change history problem".split(), rows)


@pytest.fixture
def folder(tmp_path):
    kind = "CALENDAR_TYPE_{} CALENDAR_SECTOR_PRICES CALENDAR_FREQUENCY_MONTH CALENDAR_TIMEMODE_{}"
    tail = ("CALENDAR_UNIT_PERCENT", "CALENDAR_MULTIPLIER_NONE", 1)
    rows = [
        ("1", "US", "USD", "CPI y/y", "cpi", *kind.format("INDICATOR", "DATETIME").split(), *tail)
        + ("CALENDAR_IMPORTANCE_HIGH", "https://www.bls.gov"),
        ("2", "US", "USD", "Holiday", "day", *kind.format("HOLIDAY", "DATE").split(), *tail)
        + ("CALENDAR_IMPORTANCE_NONE", ""),
    ]
    write(tmp_path, "events.tsv", KINDS, rows)
    status(tmp_path)
    return tmp_path


async def test_values_are_loaded_with_the_right_times(database, folder):
    summer = datetime(2026, 7, 14, 12, 30, tzinfo=UTC)  # 08:30 in New York
    winter = datetime(2026, 12, 10, 13, 30, tzinfo=UTC)  # 08:30 there too
    holiday = datetime(2026, 12, 25, tzinfo=UTC)
    rows = [
        value(10, 1, summer, 3400000, 3500000),
        value(11, 1, winter, 0),
        value(12, 2, holiday),
        value(13, 99, winter),  # a kind nobody described
    ]
    write(folder, "history-2026.tsv", VALUES, rows)

    assert await Calendar(database, folder).look() == ""

    found = await database.pool.fetch("SELECT * FROM calendar_values ORDER BY id")
    assert [r["event_time"] for r in found] == [summer, winter, holiday]
    assert (found[0]["actual"], found[0]["forecast"], found[0]["previous"]) == (3.4, 3.5, 3.7)
    assert found[0]["period"] == date(2026, 11, 1)
    assert found[1]["actual"] == 0  # zero is a result
    assert found[1]["forecast"] is None
    # Nobody saw when these came out.
    assert await database.pool.fetchval("SELECT count(*) FROM calendar_changes") == 0


async def test_every_change_is_kept_with_its_time(database, folder):
    calendar = Calendar(database, folder)
    release = NOW - timedelta(seconds=20)
    later = NOW + timedelta(days=3)
    for minutes, rows in (
        (-30, [value(10, 1, release, "", 3500000), value(11, 1, later), value(12, 1, later)]),
        (-20, [value(10, 1, release, "", 3600000), value(11, 1, later), value(12, 1, later)]),
        (-10, [value(10, 1, release, "", 3600000), value(12, 1, later)]),  # 11 is taken out
        (0, [value(10, 1, release, 3400000, 3600000), value(11, 1, later), value(12, 1, later)]),
    ):
        write(folder, "recent.tsv", VALUES, rows, NOW + timedelta(minutes=minutes))
        assert await calendar.look() == ""

    noted = await database.pool.fetch(
        "SELECT * FROM calendar_changes WHERE value_id = 10 ORDER BY seen_at"
    )
    assert [(r["forecast"], r["actual"]) for r in noted] == [(3.5, None), (3.6, None), (3.6, 3.4)]
    assert noted[2]["seen_at"] == NOW
    gone = await database.pool.fetch(
        "SELECT gone FROM calendar_changes WHERE value_id = 11 ORDER BY seen_at"
    )
    assert [r["gone"] for r in gone] == [False, True, False]
    assert await database.pool.fetchval("SELECT gone_at FROM calendar_values WHERE id = 11") is None


async def test_an_older_file_changes_nothing(database, folder):
    release = NOW - timedelta(days=1)
    write(folder, "recent.tsv", VALUES, [value(10, 1, release, 3400000)])
    await Calendar(database, folder).look()
    write(folder, "history-2026.tsv", VALUES, [value(10, 1, release)], NOW - timedelta(hours=5))

    calendar = Calendar(database, folder)  # as after a new start
    await calendar.look()

    assert await database.pool.fetchval("SELECT actual FROM calendar_values") == 3.4
    before = calendar.version
    await calendar.look()
    assert calendar.version == before  # nothing is read twice


async def test_problems_are_named(database, tmp_path, folder):
    assert "not in MetaTrader 5 yet" in await Calendar(database, None).look()
    status(folder, ahead=AHEAD + timedelta(hours=1))
    assert "clock" in await Calendar(database, folder).look()
    status(folder, at=NOW - timedelta(minutes=10))
    assert "does not answer" in await Calendar(database, folder).look()


def test_folder_is_that_of_the_right_terminal(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    for name, program in (("A", r"C:\Other MT5"), ("B", r"C:\IC Markets")):
        data = tmp_path / "MetaQuotes" / "Terminal" / name
        data.mkdir(parents=True)
        (data / "origin.txt").write_text(program, encoding="utf-16")
    found = folder_of(Path(r"C:\IC Markets\terminal64.exe"))
    assert found == tmp_path / "MetaQuotes" / "Terminal" / "B" / "MQL5" / "Files" / "MacroTerminal"
    assert folder_of(Path(r"C:\PMEX\terminal64.exe")) is None
