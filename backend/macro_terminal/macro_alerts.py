"""What Windows should say about the economy: a jump of the Fed's chances, big traders at an
extreme, and stress. The main window takes them together with the alerts of the calendar."""

import asyncio
from datetime import UTC, datetime, timedelta

import asyncpg

from . import macro, rates
from .calendar_alerts import SECONDS, Alert
from .database import Database, DatabaseUnavailable
from .figures_list import BY_ID, MARKETS
from .macro_sources import MacroSources

JUMP = 0.10  # of a chance, from one day to the next
YOUNG = timedelta(days=5)  # over a long weekend. Older data is no news any more
YOUNG_REPORT = timedelta(days=12)
HIGH, LOW = 0.95, 0.05
RARE = 0.98  # so many of the daily moves of three years were smaller
COMPARED = timedelta(days=3 * 365)
FEWEST = 200  # days
# Whether only a rise is stress, or a fall is as well.
STRESS = {"^VIX": True, "BAMLH0A0HYM2": True, "DFII10": False}
LISTED = 4


def fed_jump(fed: rates.Fed) -> tuple[str, Alert] | None:
    if len(fed.past) < 2 or not fed.meetings:
        return None
    before, now = fed.past[-2], fed.past[-1]
    moved = {name: getattr(now, name) - getattr(before, name) for name in ("higher", "lower")}
    name = max(moved, key=lambda n: abs(moved[n]))
    if abs(moved[name]) < JUMP:
        return None
    meeting = fed.meetings[0].day
    what = "a higher rate" if name == "higher" else "a lower rate"
    was, chance = getattr(before, name), getattr(now, name)
    return f"fed:{now.day}", Alert(
        title=f"Fed: chance of {what} {was:.0%} → {chance:.0%}",
        lines=[
            f"At the meeting of {meeting.day} {meeting:%B}, in one day",
            f"Now: higher {now.higher:.0%} · same {now.same:.0%} · lower {now.lower:.0%}",
        ],
        macro="fed",
    )


def is_extreme(rank: float | None) -> bool:
    return rank is not None and (rank >= HIGH or rank <= LOW)


def unusual(points: macro.Points, only_up: bool) -> float | None:
    """The change of the last day, if it was larger than nearly all of the last three years."""
    recent = [p for p in points if p[0] > points[-1][0] - COMPARED] if points else []
    moves = [b[1] - a[1] for a, b in zip(recent, recent[1:], strict=False)]
    if len(moves) < FEWEST:
        return None
    last = moves[-1]
    if only_up and last <= 0:
        return None
    smaller = sum(abs(m) < abs(last) for m in moves[:-1]) / (len(moves) - 1)
    return last if smaller >= RARE else None


class MacroAlerts:
    def __init__(self, database: Database, sources: MacroSources) -> None:
        self._database = database
        self._sources = sources
        self._checked = -1
        self._due: list[tuple[str, Alert]] = []
        self.on = True

    @property
    def waiting(self) -> int:
        return len(self._due) if self.on else 0

    async def run(self) -> None:
        """Run until cancelled."""
        while True:
            version = self._sources.version
            # All parts of a load are there before the next one is an hour away.
            if version != self._checked and not self._sources.busy:
                try:
                    self._due = await self.look()
                    self._checked = version
                except DatabaseUnavailable, asyncpg.PostgresError, asyncpg.InterfaceError, OSError:
                    pass
            await asyncio.sleep(SECONDS)

    async def take(self) -> list[Alert]:
        """The ones to show now. Each is given only once."""
        if not self.on or not self._due:
            return []
        due, self._due = self._due, []
        await self._database.pool.executemany(
            "INSERT INTO calendar_alerts VALUES ($1, now()) ON CONFLICT DO NOTHING",
            [(key,) for key, _ in due],
        )
        return [alert for _, alert in due]

    async def look(self) -> list[tuple[str, Alert]]:
        db, today = self._database.pool, datetime.now(UTC).date()
        found = []
        fed = await rates.fed(db)
        if fed and today - fed.day <= YOUNG and (jump := fed_jump(fed)):
            found.append(jump)
        if traders := await self._traders():
            found.append(traders)
        for id, only_up in STRESS.items():
            figure = BY_ID[id]
            points, _ = await macro.points_of(db, figure)
            change = unusual(points, only_up)
            if change is None or today - points[-1][0] > YOUNG:
                continue
            day, value = points[-1]
            word = "jumped" if change > 0 else "fell sharply"
            alert = Alert(
                title=f"{figure.name} {word} to {value:.{figure.digits}f}{figure.unit}",
                lines=[
                    f"{change:+.{figure.digits}f} on {day.day} {day:%B}",
                    "Larger than 98 of 100 days of the last three years",
                ],
                macro=f"figures/{id}",
            )
            found.append((f"stress:{id}:{day}", alert))
        given = {
            r["key"]
            for r in await db.fetch(
                "SELECT key FROM calendar_alerts WHERE key = ANY($1)", [k for k, _ in found]
            )
        }
        return [(key, alert) for key, alert in found if key not in given]

    async def _traders(self) -> tuple[str, Alert] | None:
        """Markets that came to an extreme with the newest report. Those that stay are no news."""
        db = self._database.pool
        now = {p.code: p for p in await macro.positions(db)}
        if not now:
            return None
        newest = max(p.day for p in now.values())
        if datetime.now(UTC).date() - newest > YOUNG_REPORT:
            return None
        before = {p.code: p for p in await macro.positions(db, before=newest)}
        new = [
            now[m.code]
            for m in MARKETS
            if m.code in now
            and now[m.code].day == newest
            and is_extreme(now[m.code].rank)
            and not (m.code in before and is_extreme(before[m.code].rank))
        ]
        if not new:
            return None
        words = [f"{p.name} {'bullish' if (p.rank or 0) >= HIGH else 'bearish'}" for p in new]
        more = f" and {len(words) - LISTED} more" if len(words) > LISTED else ""
        return f"traders:{newest}", Alert(
            title=f"Big traders at an extreme: {', '.join(words[:LISTED])}{more}",
            lines=[
                "More than in 95 of 100 reports of the last three years",
                f"Positions of {newest.day} {newest:%B}, from the CFTC",
            ],
            macro="positions",
        )
