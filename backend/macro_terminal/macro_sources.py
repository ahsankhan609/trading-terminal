"""Loads the key figures, Fed futures and the positions of big traders, each hour.

Checked on 25 December 2026:
- FRED keeps every version of a figure, so a model can be shown only what was known on a day. It
  gives at most 2,000 versions at once, and some daily figures have one for each day of the year.
- Yahoo has the Fed futures of the next 15 months, each for about a year back.
- The CFTC's reports are free and need no key. Since December 2026 some weeks have more than one.
"""

import asyncio
import logging
import re
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx

from . import credentials, rates
from .candles import NEW_YORK
from .credentials import PROVIDERS
from .database import Database
from .figures_list import FIGURES, HELPERS, MARKETS, OTHER_PRICES
from .jobs import Job, JobFailed
from .news_sources import AGENT
from .yahoo import Yahoo, YahooRefused, YahooUnavailable

log = logging.getLogger(__name__)

EVERY = timedelta(hours=1)
FRED = "https://api.stlouisfed.org/fred/series"
FED_PAGE = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
CFTC = "https://publicreporting.cftc.gov/resource/"
MOST = 100_000  # values in an answer
PAUSE = 0.55  # seconds: FRED allows 120 questions a minute
SINCE = date(1970, 1, 1)
# From when on versions are kept. Daily figures are hardly ever corrected.
VERSIONS, DAILY_VERSIONS = date(2015, 1, 1), timedelta(days=1900)
OVERLAP = timedelta(days=3)
MONTHS = 16  # Fed futures ahead
LETTERS = "FGHJKMNQUVXZ"
YAHOO_BACK = datetime(1990, 1, 1, tzinfo=UTC)
COT_AGAIN = timedelta(days=30)  # reports can be corrected

COMMODITIES = {
    "producers": ("prod_merc_positions_long", "prod_merc_positions_short"),
    "swap": ("swap_positions_long_all", "swap__positions_short_all"),
    "managed": ("m_money_positions_long_all", "m_money_positions_short_all"),
    "other": ("other_rept_positions_long", "other_rept_positions_short"),
    "small": ("nonrept_positions_long_all", "nonrept_positions_short_all"),
}
FINANCIAL = {
    "dealers": ("dealer_positions_long_all", "dealer_positions_short_all"),
    "asset": ("asset_mgr_positions_long", "asset_mgr_positions_short"),
    "leveraged": ("lev_money_positions_long", "lev_money_positions_short"),
    "other": ("other_rept_positions_long", "other_rept_positions_short"),
    "small": ("nonrept_positions_long_all", "nonrept_positions_short_all"),
}
MEETING = re.compile(
    r"(?P<year>\d{4}) FOMC Meetings"
    r"|fomc-meeting__month[^>]*>(?:<strong>)?(?P<month>[^<]+)"
    r"|fomc-meeting__date[^>]*>(?P<days>[^<]+)"
)
NAMES = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def meetings(page: str) -> list[date]:
    """The last day of each meeting. The decision is told then."""
    found, year, month = [], 0, ""
    for match in MEETING.finditer(page):
        if match["year"]:
            year = int(match["year"])
        elif match["month"]:
            month = match["month"]
        elif days := re.fullmatch(r"\s*(\d+)(?:-(\d+))?\*?\s*", match["days"]):
            # "Apr/May 30-1" ends in the second month. Other notes, as "22 (notation vote)", are
            # no meetings.
            name = month.split("/")[-1].strip()[:3]
            if year and name in NAMES:
                found.append(date(year, NAMES.index(name) + 1, int(days[2] or days[1])))
    return sorted(set(found))


def contract(month: date) -> str:
    return f"ZQ{LETTERS[month.month - 1]}{month:%y}.CBT"


def coming_months(today: date) -> list[date]:
    first = today.year * 12 + today.month - 1
    return [date(n // 12, n % 12 + 1, 1) for n in range(first, first + MONTHS)]


class MacroSources(Job):
    id = "macro"
    name = "Macro data"
    about = "Key figures, Fed futures and positions of big traders, each hour"

    def __init__(self, database: Database, yahoo: Yahoo) -> None:
        super().__init__(database)
        self._yahoo = yahoo
        self.version = 0  # goes up when there is something new to show
        self.busy = False
        self._meetings_at: datetime | None = None

    def after(self, last: datetime) -> datetime:
        return last + EVERY

    async def work(self) -> dict[str, Any]:
        self.busy = True
        try:
            return await self._load()
        finally:
            self.busy = False

    async def _load(self) -> dict[str, Any]:
        done, failed = [], []
        async with httpx.AsyncClient(headers={"User-Agent": AGENT}, timeout=60) as client:
            for name, part in (
                ("FRED", self._fred),
                ("the Fed's meetings", self._fed_page),
                ("Yahoo Finance", self._markets),
                ("the CFTC", self._positions),
            ):
                self.doing = name
                try:
                    done.append(await part(client))
                except httpx.HTTPError, ValueError, KeyError, YahooUnavailable:
                    failed.append(name)  # the text of an error can have the key in it
                self.version += 1
        if len(failed) > 2:
            raise JobFailed(f"No answer from {', '.join(failed)}.")
        message = ", ".join(d for d in done if d) or "Nothing new"
        if failed:
            message += f". No answer from {' and '.join(failed)}"
        return {"message": message}

    # --------------------------------------------------------------------------- FRED
    async def _fred(self, client: httpx.AsyncClient) -> str:
        saved = await asyncio.to_thread(credentials.read, PROVIDERS["fred"])
        if saved is None:
            return "FRED needs a key"
        key = {"api_key": saved["api_key"], "file_type": "json"}
        wanted = [(f.id, f.name, f.revised) for f in FIGURES if f.provider == "fred"]
        wanted += [(code, code, False) for code in HELPERS]
        new = 0
        for n, (code, name, revised) in enumerate(wanted, start=1):
            self.doing = f"FRED: {name} ({n} of {len(wanted)})"
            await asyncio.sleep(PAUSE)
            response = await client.get(FRED, params={"series_id": code, **key})
            if response.status_code == 400:
                log.warning("FRED does not have %s any more", code)
                continue
            response.raise_for_status()
            about = response.json()["seriess"][0]
            row = await self._database.pool.fetchrow(
                "INSERT INTO macro_series (provider, code, title, country, units, frequency)"
                " VALUES ('fred', $1, $2, 'US', $3, $4) ON CONFLICT (provider, code)"
                " DO UPDATE SET title = $2, units = $3, frequency = $4 RETURNING id, version",
                code,
                about["title"],
                about["units_short"],
                about["frequency_short"],
            )
            if row["version"] == about["last_updated"]:
                continue
            await asyncio.sleep(PAUSE)
            if not await self._versions(client, key, code, row["id"], revised):
                log.warning("FRED refused the versions of %s", code)
                continue
            await self._database.pool.execute(
                "UPDATE macro_series SET version = $2 WHERE id = $1",
                row["id"],
                about["last_updated"],
            )
            new += 1
        return f"{new} of {len(wanted)} figures are new" if new else ""

    async def _versions(
        self, client: httpx.AsyncClient, key: dict[str, str], code: str, series: int, revised: bool
    ) -> bool:
        """Every value, with the day on which it became known. A correction is one more row."""
        newest = await self._database.pool.fetchval(
            "SELECT max(released_on) FROM macro_observations WHERE series_id = $1", series
        )
        today = datetime.now(NEW_YORK).date()
        since = newest - OVERLAP if newest else VERSIONS if revised else today - DAILY_VERSIONS
        while True:
            response = await client.get(
                f"{FRED}/observations",
                params={
                    "series_id": code,
                    "observation_start": str(SINCE),
                    "realtime_start": str(since),
                    "realtime_end": "9999-12-31",
                    **key,
                },
            )
            if response.status_code == 400:
                return False
            response.raise_for_status()
            if response.json()["count"] <= MOST or since == today:
                break
            # Its whole past changes each week, which is too much. Only the newest version, then.
            since = today
        rows = [
            (
                date.fromisoformat(o["date"]),
                date.fromisoformat(o["realtime_start"]),
                float(o["value"]),
            )
            for o in response.json()["observations"]
            if o["value"] != "."
        ]
        # A value that was known before `since` comes back with that day. It is new only when
        # nothing equal is stored.
        await self._database.pool.execute(
            "INSERT INTO macro_observations (series_id, obs_date, released_on, value)"
            " SELECT $1, d, r, v FROM unnest($2::date[], $3::date[], $4::float8[]) AS t (d, r, v)"
            " WHERE r > $5 OR (SELECT o.value FROM macro_observations o WHERE o.series_id = $1"
            " AND o.obs_date = d ORDER BY o.released_on DESC LIMIT 1) IS DISTINCT FROM v"
            " ON CONFLICT (series_id, obs_date, released_on) DO UPDATE SET value = excluded.value",
            series,
            [d for d, _, _ in rows],
            [r for _, r, _ in rows],
            [v for _, _, v in rows],
            since,
        )
        return True

    # ------------------------------------------------------------------------ the Fed
    async def _fed_page(self, client: httpx.AsyncClient) -> str:
        now = datetime.now(UTC)
        if self._meetings_at and now - self._meetings_at < timedelta(days=1):
            return ""
        response = await client.get(FED_PAGE)
        response.raise_for_status()
        days = meetings(response.text)
        today = now.date()
        if not any(d > today for d in days):
            raise ValueError("no coming meetings on the page")
        async with self._database.pool.acquire() as conn, conn.transaction():
            await conn.execute("DELETE FROM fomc_meetings WHERE day >= $1", today)
            await conn.executemany(
                "INSERT INTO fomc_meetings VALUES ($1) ON CONFLICT DO NOTHING", [(d,) for d in days]
            )
        self._meetings_at = now
        return ""

    async def _markets(self, _: httpx.AsyncClient) -> str:
        """Fed futures, and the figures that Yahoo has on the same day."""
        db, now = self._database.pool, datetime.now(UTC)
        known = dict(await db.fetch("SELECT month, max(day) FROM fed_futures GROUP BY month"))
        for month in coming_months(now.date()):
            self.doing = f"Fed futures of {month:%B %Y}"
            since = known.get(month, now.date() - timedelta(days=800)) - timedelta(days=5)
            try:
                days = await self._days(contract(month), since, now)
            except YahooRefused:
                continue  # nobody trades it yet
            await db.executemany(
                "INSERT INTO fed_futures (month, day, price) VALUES ($1, $2, $3)"
                " ON CONFLICT (month, day) DO UPDATE SET price = $3",
                [(month, day, price) for day, price in days],
            )
        if fed := await rates.fed(db):
            await rates.keep(db, fed)
        wanted = [(f.id, f.name) for f in FIGURES if f.provider == "yahoo"]
        for code, name in [*wanted, *OTHER_PRICES.values()]:
            self.doing = name
            series = await db.fetchval(
                "INSERT INTO macro_series (provider, code, title, country, frequency)"
                " VALUES ('yahoo', $1, $2, 'US', 'D') ON CONFLICT (provider, code)"
                " DO UPDATE SET title = $2 RETURNING id",
                code,
                name,
            )
            newest = await db.fetchval(
                "SELECT max(obs_date) FROM macro_observations WHERE series_id = $1", series
            )
            since = newest - timedelta(days=5) if newest else YAHOO_BACK.date()
            await db.executemany(
                "INSERT INTO macro_observations VALUES ($1, $2, $2, $3)"
                " ON CONFLICT (series_id, obs_date, released_on) DO UPDATE SET value = $3",
                [(series, day, v) for day, v in await self._days(code, since, now)],
            )
        return ""

    async def _days(self, symbol: str, since: date, now: datetime) -> list[tuple[date, float]]:
        start = datetime(since.year, since.month, since.day, tzinfo=UTC)
        candles = await self._yahoo.candles(symbol, "1d", start, now)
        return [(c.ts.astimezone(NEW_YORK).date(), c.close) for c in candles]

    # ------------------------------------------------------------ positions of traders
    async def _positions(self, client: httpx.AsyncClient) -> str:
        new = 0
        for table, groups, financial in (
            ("72hh-3qpy", COMMODITIES, False),
            ("gpe5-46if", FINANCIAL, True),
        ):
            codes = [m.code for m in MARKETS if m.financial == financial]
            new += await self._reports(client, table, groups, codes)
        return f"{new} new reports about big traders" if new else ""

    async def _reports(
        self,
        client: httpx.AsyncClient,
        table: str,
        groups: dict[str, tuple[str, str]],
        codes: list[str],
    ) -> int:
        db = self._database.pool
        known = {
            (r["code"], r["report_date"])
            for r in await db.fetch(
                "SELECT code, report_date FROM cot_reports WHERE code = ANY($1)", codes
            )
        }
        # A market that was added later needs its whole past.
        complete = known and {c for c, _ in known} == set(codes)
        since = max(d for _, d in known) - COT_AGAIN if complete else date(2006, 1, 1)
        columns = [c for pair in groups.values() for c in pair]
        response = await client.get(
            f"{CFTC}{table}.json",
            params={
                "$select": ",".join(
                    [
                        "cftc_contract_market_code AS code",
                        "report_date_as_yyyy_mm_dd AS day",
                        "open_interest_all AS total",
                        *columns,
                    ]
                ),
                "$where": f"cftc_contract_market_code in ({','.join(repr(c) for c in codes)})"
                f" AND report_date_as_yyyy_mm_dd >= '{since}'",
                "$order": "report_date_as_yyyy_mm_dd",
                "$limit": 50_000,
            },
        )
        response.raise_for_status()
        now = datetime.now(UTC)
        reports, positions = {}, {}
        for row in response.json():
            key = (row["code"], date.fromisoformat(row["day"][:10]))
            reports[key] = (*key, float(row["total"]), now if complete else None)
            for who, (long, short) in groups.items():
                if long in row and short in row:
                    positions[*key, who] = (*key, who, float(row[long]), float(row[short]))
        async with db.acquire() as conn, conn.transaction():
            await conn.executemany(
                "INSERT INTO cot_reports VALUES ($1, $2, $3, $4)"
                " ON CONFLICT (code, report_date) DO UPDATE SET open_interest = $3",
                list(reports.values()),
            )
            await conn.executemany(
                "INSERT INTO cot_positions VALUES ($1, $2, $3, $4, $5)"
                " ON CONFLICT (code, report_date, who) DO UPDATE SET long = $4, short = $5",
                list(positions.values()),
            )
        return len(reports.keys() - known) if complete else len(reports)
