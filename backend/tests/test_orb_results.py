from datetime import UTC, date, datetime, timedelta

import pytest

from macro_terminal.orb import SESSIONS, STEP, session
from macro_terminal.orb_results import MOST_POINTS, Signal, results

DAY = date(2026, 12, 16)
MARKETS = {"asia": 1, "london": 6, "new-york": 127}
R = {"win": 2.0, "half": 0.5, "loss": -1.0, "void": 0.0, None: None}


def signal(result, symbol="NVDA", *, key="new-york", day=DAY, after=0, held=60, **more):
    """`after`: minutes from the end of the box until its candle opened."""
    at = session(day, SESSIONS[key])[0] + timedelta(minutes=35 + after)
    values = {
        "name": symbol.title(),
        "number": 1,
        "side": 1,
        "r": R[result],
        "late": False,
        "skipped": False,
        "box": 0.01,
    }
    closed = at + timedelta(minutes=held) if result else None
    return Signal(symbol=symbol, session=key, day=day, at=at, closed_at=closed, result=result,
                  **(values | more))  # fmt: skip


def test_the_parts_add_up_and_the_most_signals_come_first():
    found = results(
        [
            signal("win", "AAPL"),
            signal("loss"),
            signal("half", after=30),
            signal(None, after=60),
            signal("void", after=90),
        ],
        MARKETS,
    )
    total = found.total
    assert (total.signals, total.wins, total.halves, total.losses, total.open) == (5, 1, 1, 1, 2)
    assert (total.r, total.average, total.win_rate) == (1.5, 0.5, pytest.approx(2 / 3))
    assert [(i.name, i.title, i.signals) for i in found.instruments] == [
        ("NVDA", "Nvda", 4),
        ("AAPL", "Aapl", 1),
    ]
    assert found.profit_factor == 2.5
    for groups in (found.instruments, found.sessions, found.sides, found.entries, found.hours,
                   found.boxes, found.days, found.found):  # fmt: skip
        assert sum(g.signals for g in groups) == 5
        assert sum(g.r for g in groups) == pytest.approx(1.5)
    assert sum(b.count for b in found.spread) == sum(g.signals for g in found.held) == 3


def test_nothing_yet():
    found = results([], MARKETS)
    assert (found.total.signals, found.total.win_rate, found.since) == (0, None, None)
    assert found.curve == found.spread == found.instruments == found.best == []
    assert [s.signals for s in found.sessions] == [0, 0, 0]


def test_the_curve_and_its_deepest_fall():
    rows = [
        signal("win", after=0),
        signal("loss", "GOLD", key="london", day=DAY + timedelta(days=1)),
        signal("loss", after=0, day=DAY + timedelta(days=1)),
        signal("half", after=0, day=DAY + timedelta(days=2)),
    ]
    found = results(rows, MARKETS)
    assert [p[1] for p in found.curve] == [0, 2, 1, 0, 0.5]
    assert found.curve[-1][2:] == (0, -1, 1.5)  # Asia, London, New York
    assert (found.fall, found.losses_in_a_row) == (2, 2)


def test_a_long_curve_keeps_its_end():
    rows = [signal("half", held=60 + 5 * n) for n in range(3 * MOST_POINTS)]
    curve = results(rows, MARKETS).curve
    assert len(curve) <= MOST_POINTS + 1
    assert (curve[0][1], curve[-1][1]) == (0, 1.5 * MOST_POINTS)


def test_the_spread_of_results():
    values = [-9, -1.0000000001, -1, -0.2, 0.5, 1.25, 40]
    found = results([signal("win", r=r) for r in values], MARKETS).spread
    counts = {b.start: b.count for b in found}
    assert counts[-2] == counts[-0.5] == counts[0.5] == counts[1] == counts[4.5] == 1
    assert counts[-1] == 2
    assert (counts[0], found[0].start, found[-1].end) == (0, -2, 5)


def test_hours_boxes_and_how_often_an_instrument_has_one():
    rows = [signal("half", after=m, box=b / 100) for m, b in ((0, 1), (55, 2), (60, 3), (345, 4))]
    found = results(rows, MARKETS)
    assert [(h.name, h.signals) for h in found.hours] == [
        ("Hour 1", 2),
        ("Hour 2", 1),
        ("Hour 6", 1),
    ]
    assert [b.name for b in found.boxes] == [
        "Under 2.00%", "2.00 to 3.00%", "3.00 to 4.00%", "Over 4.00%"
    ]  # fmt: skip
    assert [b.signals for b in found.boxes] == [1, 1, 1, 1]
    assert found.sessions[2].per_market == pytest.approx(4 / 127)
    assert found.sessions[0].per_market is None


def test_many_days_become_weeks():
    monday = date(2026, 3, 2)
    days = [monday + timedelta(days=n) for n in range(100) if n % 7 < 5]
    found = results([signal("half", day=d) for d in days], MARKETS)
    assert found.step == "week"
    assert (found.days[0].name, found.days[0].signals) == ("2026-03-02", 5)


def test_many_weeks_become_months_and_a_long_curve_gets_fewer_points():
    first = date(2020, 1, 6)
    days = [first + timedelta(days=7 * n) for n in range(300)]
    found = results([signal("half", day=d) for d in days], MARKETS, points=50)
    assert found.step == "month"
    assert (found.days[0].name, found.days[0].signals) == ("2020-01-01", 4)
    assert len(found.curve) <= 51
    assert found.curve[-1][1] == found.total.r


def test_only_groups_with_enough_trades_stand_out():
    many = [signal("win", after=n) for n in range(0, 100, 5)]
    few = [signal("loss", key="london") for _ in range(5)]
    found = results(many + few, MARKETS)
    assert "New York" in {g.name for g in found.best}
    assert "London" not in {g.name for g in found.worst}


def test_how_they_were_found():
    rows = [signal("loss"), signal("half", late=True), signal("win", skipped=True)]
    found = results(rows, MARKETS).found
    assert [(g.name, g.r) for g in found] == [("In time", -1), ("Skipped", 2), ("Missed", 0.5)]


def test_a_day_without_summer_time():
    summer = signal("half", day=date(2026, 7, 1))
    assert summer.at == datetime(2026, 7, 1, 13, 30, tzinfo=UTC) + 7 * STEP
    assert results([summer], MARKETS).hours[0].name == "Hour 1"
