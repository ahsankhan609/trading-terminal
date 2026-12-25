"""What MetaTrader's calendar lacks: more events, empty American results, and early closes.

Checked on 25 December 2026. Forex Factory's free file has the events of this week without results.
MetaTrader leaves some American results empty: FRED and the Treasury have them, and for releases
that both have, their first figures are the same as MetaTrader's. MetaTrader never has a forecast
for oil stocks, and sometimes not for American inflation: Forex Factory does.
"""

import asyncio
import logging
import re
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import httpx

from . import credentials
from .candles import NEW_YORK
from .credentials import PROVIDERS
from .database import Database
from .jobs import Job, JobFailed
from .news_sources import AGENT

log = logging.getLogger(__name__)

EVERY = timedelta(hours=1)
FOREX_FACTORY = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
FRED = "https://api.stlouisfed.org/fred/series/observations"
AUCTIONS = (
    "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/od/"
    "auctions_query"
)
HOLIDAYS = "https://finnhub.io/api/v1/stock/market-holiday"
IMPACTS = {"High": "high", "Medium": "medium", "Low": "low", "Holiday": "holiday"}
FILL_BACK = timedelta(days=120)
FRESH = timedelta(days=2)
WAIT = timedelta(minutes=30)  # MetaTrader has the first chance to bring a result
AT_ONCE = 20  # results to look for in an hour

# Forex Factory's names for what MetaTrader calls differently. "Final" and so on is taken off first.
NAMES = {
    "ADP Non-Farm Employment Change": "ADP Nonfarm Employment Change",
    "BOJ Policy Rate": "BoJ Interest Rate Decision",
    "Chicago PMI": "MNI Chicago Business Barometer",
    "Crude Oil Inventories": "EIA Crude Oil Stocks Change",
    "Federal Funds Rate": "Fed Interest Rate Decision",
    "ISM Manufacturing Prices": "ISM Manufacturing Prices Paid",
    "ISM Services PMI": "ISM Non-Manufacturing PMI",
    "Main Refinancing Rate": "ECB Interest Rate Decision",
    "Natural Gas Storage": "EIA Natural Gas Storage Change",
    "Non-Farm Employment Change": "Nonfarm Payrolls",
    "Official Bank Rate": "BoE Interest Rate Decision",
    "SNB Policy Rate": "SNB Interest Rate Decision",
    "Unemployment Claims": "Initial Jobless Claims",
}
STAGE = re.compile(r"^(Advance|Prelim|Final|Flash|Revised) ")
FIGURE = re.compile(r"(-?)\$?([\d,]*\.?\d+)([KMBT%]?)")
SIZES = {"K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12}
UNITS = {"thousands": 1e3, "millions": 1e6, "billions": 1e9, "trillions": 1e12}

# By MetaTrader's name: the series, what one of its units is there, and whether it is the change
# to the year before in percent.
SERIES = {
    "Initial Jobless Claims": ("ICSA", 1e-3, False),
    "Initial Jobless Claims 4-Week Average": ("IC4WSA", 1e-3, False),
    "Continuing Jobless Claims": ("CCSA", 1e-6, False),
    "CPI y/y": ("CPIAUCNS", 1, True),
    "Core CPI y/y": ("CPILFENS", 1, True),
}
# MetaTrader's name: the term, and whether it is protected against inflation. Bills are sold at a
# discount rate, the others at a yield.
TERMS = {
    "4-Week Bill Auction": ("4-Week", False),
    "8-Week Bill Auction": ("8-Week", False),
    "3-Month Bill Auction": ("13-Week", False),
    "6-Month Bill Auction": ("26-Week", False),
    "52-Week Bill Auction": ("52-Week", False),
    "2-Year Note Auction": ("2-Year", False),
    "3-Year Note Auction": ("3-Year", False),
    "5-Year Note Auction": ("5-Year", False),
    "7-Year Note Auction": ("7-Year", False),
    "10-Year Note Auction": ("10-Year", False),
    "20-Year Bond Auction": ("20-Year", False),
    "30-Year Bond Auction": ("30-Year", False),
    "5-Year TIPS Auction": ("5-Year", True),
    "10-Year TIPS Auction": ("10-Year", True),
    "30-Year TIPS Auction": ("30-Year", True),
}


def to_figure(text: str, multiplier: str) -> float | None:
    """ "-900K" as the number that MetaTrader would have: -0.9 for something in millions."""
    if not (found := FIGURE.fullmatch(text.strip())):
        return None
    sign, digits, size = found.groups()
    value = float(digits.replace(",", "")) * SIZES.get(size, 1) / UNITS.get(multiplier, 1)
    return round(-value if sign else value, 9)


def auction_result(rows: list[dict[str, str]], name: str) -> float | None:
    """The rate of one auction, out of all those of its day."""
    term, tips = TERMS[name]
    bill = "Bill" in name
    for row in rows:
        # A bond that is sold again has a shorter term by then, and a floating rate has no yield.
        its_term = row["security_term"] if bill else row["original_security_term"]
        rate = row["high_discnt_rate"] if bill else row["high_yield"]
        if (
            (row["security_type"] == "Bill") == bill
            and its_term == term
            and (row["inflation_index_security"] == "Yes") == tips
            and rate not in ("null", "", None)
        ):
            return float(rate)
    return None


def first_value(
    rows: list[dict[str, str]], period: date, scale: float, yearly: bool
) -> float | None:
    """The figure of a period out of what was known on the day of its release."""
    known = {r["date"]: float(r["value"]) for r in rows if r["value"] != "."}
    value = known.get(str(period))
    if value is None:
        return None
    if not yearly:
        return round(value * scale, 6)
    before = known.get(str(period.replace(year=period.year - 1)))
    return round((value / before - 1) * 100, 1) if before else None


class CalendarSources(Job):
    id = "calendar"
    name = "Calendar"
    about = "More events, empty American results and early closes, each hour"

    def __init__(self, database: Database) -> None:
        super().__init__(database)
        self.version = 0  # goes up when there is something new to show
        self._asked: dict[int, datetime] = {}  # empty results, and when they were looked for

    def after(self, last: datetime) -> datetime:
        return last + EVERY

    async def work(self) -> dict[str, Any]:
        done, failed = [], []
        async with httpx.AsyncClient(headers={"User-Agent": AGENT}, timeout=25) as client:
            for name, part in (
                ("Forex Factory", self._forex_factory),
                ("early closes", self._market_days),
                ("empty results", self._fill),
            ):
                self.doing = name
                try:
                    done.append(await part(client))
                except httpx.HTTPError, ValueError, KeyError:  # their text can have a key in it
                    failed.append(name)
        if failed and not any(done):
            raise JobFailed(f"No answer about {' and '.join(failed)}.")
        self.version += 1
        message = ", ".join(d for d in done if d) or "Nothing new"
        if failed:
            message += f". No answer about {' and '.join(failed)}"
        return {"message": message}

    async def _forex_factory(self, client: httpx.AsyncClient) -> str:
        response = await client.get(FOREX_FACTORY)
        response.raise_for_status()
        now = datetime.now(UTC)
        found = {}
        for event in response.json():
            at = datetime.fromisoformat(event["date"]).astimezone(UTC)
            found[event["country"], event["title"], at] = event
        if not found:
            return ""
        times = [at for _, _, at in found]
        async with self._database.pool.acquire() as conn, conn.transaction():
            await conn.executemany(
                "INSERT INTO econ_events (source, event_time, currency, title, impact, forecast,"
                " previous, first_seen_at, last_seen_at, raw)"
                " VALUES ('forexfactory', $1, $2, $3, $4, $5, $6, $7, $7, $8)"
                " ON CONFLICT (source, currency, title, event_time) DO UPDATE SET impact = $4,"
                " forecast = $5, previous = $6, last_seen_at = $7, raw = $8, gone_at = NULL",
                [
                    (
                        at,
                        currency,
                        title,
                        IMPACTS.get(event["impact"], "low"),
                        event.get("forecast") or None,
                        event.get("previous") or None,
                        now,
                        event,
                    )
                    for (currency, title, at), event in found.items()
                ],
            )
            await conn.execute(
                "UPDATE econ_events SET gone_at = $1 WHERE source = 'forexfactory'"
                " AND event_time BETWEEN $2 AND $3 AND last_seen_at < $1 AND gone_at IS NULL",
                now,
                min(times),
                max(times),
            )
        await self._forecasts(found, now)
        return f"{len(found)} events of this week"

    async def _forecasts(self, found: dict[Any, dict[str, Any]], now: datetime) -> None:
        """Keep the forecasts that MetaTrader does not have."""
        for (currency, title, at), event in found.items():
            if not event.get("forecast"):
                continue
            row = await self._database.pool.fetchrow(
                "SELECT v.id, e.multiplier FROM calendar_values v"
                " JOIN calendar_events e ON e.id = v.event_id WHERE v.event_time = $1"
                " AND e.currency = $2 AND e.name = ANY($3) AND v.forecast IS NULL"
                " AND v.gone_at IS NULL",
                at,
                currency,
                [NAMES.get(title, title), STAGE.sub("", title)],
            )
            value = to_figure(event["forecast"], row["multiplier"]) if row else None
            if row and value is not None:
                await self._database.pool.execute(
                    "INSERT INTO calendar_forecasts VALUES ($1, $2, 'Forex Factory', $3)"
                    " ON CONFLICT (value_id) DO UPDATE SET forecast = $2, taken_at = $3",
                    row["id"],
                    value,
                    now,
                )

    async def _market_days(self, client: httpx.AsyncClient) -> str:
        saved = await asyncio.to_thread(credentials.read, PROVIDERS["finnhub"])
        if saved is None:
            return ""
        response = await client.get(
            HOLIDAYS, params={"exchange": "US"}, headers={"X-Finnhub-Token": saved["api_key"]}
        )
        response.raise_for_status()
        days = [
            (
                date.fromisoformat(d["atDate"]),
                d["eventName"],
                time.fromisoformat(d["tradingHour"].split("-")[1]) if d["tradingHour"] else None,
            )
            for d in response.json()["data"]
        ]
        await self._database.pool.executemany(
            "INSERT INTO market_days (market, day, name, closes) VALUES ('US', $1, $2, $3)"
            " ON CONFLICT (market, day) DO UPDATE SET name = $2, closes = $3",
            days,
        )
        return ""

    async def _fill(self, client: httpx.AsyncClient) -> str:
        now = datetime.now(UTC)
        empty = await self._database.pool.fetch(
            "SELECT v.id, v.event_time, v.period, e.name FROM calendar_values v"
            " JOIN calendar_events e ON e.id = v.event_id"
            " LEFT JOIN calendar_fills f ON f.value_id = v.id"
            " WHERE e.currency = 'USD' AND e.name = ANY($1) AND v.actual IS NULL"
            " AND f.value_id IS NULL AND v.gone_at IS NULL AND v.event_time BETWEEN $2 AND $3"
            " ORDER BY v.event_time DESC",
            [*SERIES, *TERMS],
            now - FILL_BACK,
            now - WAIT,
        )
        # Those that nobody has yet are asked for each hour while they are fresh, then once a day.
        waiting = [
            r
            for r in empty
            if now - self._asked.get(r["id"], now - FILL_BACK)
            > (EVERY * 0.8 if now - r["event_time"] < FRESH else timedelta(days=1))
        ]
        saved = await asyncio.to_thread(credentials.read, PROVIDERS["fred"])
        auctions: dict[date, list[dict[str, str]]] = {}
        filled = 0
        for row in waiting[:AT_ONCE]:
            day = row["event_time"].astimezone(NEW_YORK).date()
            if row["name"] in TERMS:
                if day not in auctions:
                    auctions[day] = await self._auctions(client, day)
                value, source = auction_result(auctions[day], row["name"]), "US Treasury"
            elif saved is None or row["period"] is None:
                continue
            else:
                value = await self._fred(client, saved["api_key"], row["name"], row["period"], day)
                source = "FRED"
            self._asked[row["id"]] = now
            if value is None:
                continue
            await self._database.pool.execute(
                "INSERT INTO calendar_fills VALUES ($1, $2, $3, $4) ON CONFLICT DO NOTHING",
                row["id"],
                value,
                source,
                now,
            )
            filled += 1
        return f"{filled} empty results filled" if filled else ""

    async def _auctions(self, client: httpx.AsyncClient, day: date) -> list[dict[str, str]]:
        response = await client.get(
            AUCTIONS,
            params={
                "fields": "security_type,security_term,original_security_term,high_yield,"
                "high_discnt_rate,inflation_index_security",
                "filter": f"auction_date:eq:{day}",
            },
        )
        response.raise_for_status()
        return response.json()["data"]

    async def _fred(
        self, client: httpx.AsyncClient, key: str, name: str, period: date, day: date
    ) -> float | None:
        series, scale, yearly = SERIES[name]
        response = await client.get(
            FRED,
            params={
                "series_id": series,
                "api_key": key,
                "file_type": "json",
                "realtime_start": str(day),
                "realtime_end": str(day),
                "observation_start": str(period - timedelta(days=370)),
                "observation_end": str(period),
            },
        )
        response.raise_for_status()
        return first_value(response.json()["observations"], period, scale, yearly)
