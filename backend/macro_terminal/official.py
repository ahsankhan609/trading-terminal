"""Daily numbers that central banks and exchanges publish themselves: yields and VSTOXX.

All are free and need no key. The Riksbank answers about 5 questions a minute to those without one.
Its yields of other countries come a day later, those of the ECB around noon of the next day.
"""

import asyncio
import csv
import io
import json
import math
from datetime import UTC, date, datetime, timedelta

import httpx

from .news_sources import AGENT

RIKSBANK = "https://api.riksbank.se/swea/v1/Observations/{code}/{since}/{until}"
ECB = "https://data-api.ecb.europa.eu/service/data/YC/{code}"
CANADA = "https://www.bankofcanada.ca/valet/observations/{code}/json"
STOXX = "https://www.stoxx.com/document/Indices/Current/HistoricalData/{code}.txt"
NAMES = {
    "riksbank": "The Riksbank",
    "ecb": "The ECB",
    "bank_of_canada": "The Bank of Canada",
    "stoxx": "STOXX",
}
PAUSE = {"riksbank": 13.0}  # seconds after a question
TRIES = 3  # inside Docker, the address of a website is sometimes not found at once
TRY_AGAIN = 5.0  # seconds
MOST = 8_000_000  # bytes. All years of one series are less than one million


class OfficialUnavailable(Exception):
    """The message is written for the user."""


type Values = list[tuple[date, float]]


async def read(client: httpx.AsyncClient, origin: str, code: str, since: date) -> Values:
    """Every number from `since` on, oldest first."""
    url, more = _question(origin, code, since)
    for left in reversed(range(TRIES)):
        try:
            body = await _body(client, origin, url, more)
            break
        except httpx.HTTPError:
            if not left:
                raise OfficialUnavailable(f"{NAMES[origin]} does not answer.") from None
            await asyncio.sleep(max(TRY_AGAIN, PAUSE.get(origin, 0)) if TRY_AGAIN else 0)
    if body is None:
        return []
    try:
        found = PARSERS[origin](body, code)
    except ValueError, KeyError, TypeError, UnicodeDecodeError, csv.Error:
        raise OfficialUnavailable(f"{NAMES[origin]} sent something unreadable.") from None
    tomorrow = datetime.now(UTC).date() + timedelta(days=1)
    kept = {day: v for day, v in found if since <= day <= tomorrow and math.isfinite(v)}
    return sorted(kept.items())


async def _body(
    client: httpx.AsyncClient, origin: str, url: str, more: dict[str, str] | None
) -> bytes | None:
    """None when there is nothing new."""
    async with client.stream("GET", url, params=more) as answer:
        if answer.status_code == 204:  # so says the Riksbank
            return None
        if answer.status_code != 200:
            raise OfficialUnavailable(f"{NAMES[origin]} answered {answer.status_code}.")
        body = b""
        async for part in answer.aiter_bytes():
            body += part
            if len(body) > MOST:
                raise OfficialUnavailable(f"{NAMES[origin]} sent too much.")
        return body


def client() -> httpx.AsyncClient:
    return httpx.AsyncClient(headers={"User-Agent": AGENT}, timeout=30, follow_redirects=True)


def _question(origin: str, code: str, since: date) -> tuple[str, dict[str, str] | None]:
    match origin:
        case "riksbank":
            until = datetime.now(UTC).date()
            return RIKSBANK.format(code=code, since=since, until=until), None
        case "ecb":
            more = {"startPeriod": str(since), "format": "csvdata", "detail": "dataonly"}
            return ECB.format(code=code), more
        case "bank_of_canada":
            return CANADA.format(code=code), {"start_date": str(since)}
        case "stoxx":
            return STOXX.format(code=code), None
    raise ValueError(origin)


def _riksbank(body: bytes, _code: str) -> Values:
    return [(date.fromisoformat(o["date"]), float(o["value"])) for o in json.loads(body)]


def _canada(body: bytes, code: str) -> Values:
    rows = json.loads(body)["observations"]
    return [(date.fromisoformat(o["d"]), float(o[code]["v"])) for o in rows if o.get(code)]


def _ecb(body: bytes, _code: str) -> Values:
    rows = csv.DictReader(io.StringIO(body.decode()))
    return [
        (date.fromisoformat(r["TIME_PERIOD"]), float(r["OBS_VALUE"]))
        for r in rows
        if r["OBS_VALUE"]
    ]


def _stoxx(body: bytes, _code: str) -> Values:
    """Lines like 23.12.2026;V2TX;14.52 below a heading."""
    found = []
    for line in body.decode().splitlines()[1:]:
        day, _, value = line.split(";")
        if value.strip():
            found.append((datetime.strptime(day, "%d.%m.%Y").date(), float(value)))
    return found


PARSERS = {"riksbank": _riksbank, "ecb": _ecb, "bank_of_canada": _canada, "stoxx": _stoxx}
