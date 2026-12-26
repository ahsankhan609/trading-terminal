"""Which shares were in the Nasdaq 100 on each day, from two pages of Wikipedia.

A model that is tested on the past may only use the shares of that time. Those of today are the
ones that did well, and would make any model look good.

Nasdaq's own service does not allow programs (its robots.txt), and Wikipedia's does.
"""

import re
from collections import defaultdict
from datetime import date, datetime
from typing import NamedTuple

import httpx

URL = "https://en.wikipedia.org/w/api.php"
AGENT = "Mozilla/5.0 (compatible; personal feed reader)"
MEMBERS = "List of NASDAQ-100 companies"
CHANGES = "Historical components of the Nasdaq-100"
SIZES = range(98, 110)  # 100 companies, and some have two kinds of shares
# Under the first name when they joined, and under the second when they left.
RENAMED = {"KFT": "KRFT", "PCLN": "BKNG", "NWSA": "FOXA"}
TICKER = re.compile(r"[A-Z]{1,5}(\.[A-Z])?")


class ListUnreadable(Exception):
    """The message is written for the user."""


class Change(NamedTuple):
    day: date
    joined: tuple[str, str] | None  # ticker and company
    left: tuple[str, str] | None


class Spell(NamedTuple):
    """One time that a share was in the index."""

    ticker: str
    company: str
    joined: date | None  # the first day. None: before the list of changes begins
    left: date | None  # the first day without it


async def read(client: httpx.AsyncClient) -> list[Spell]:
    pages = []
    for title in (MEMBERS, CHANGES):
        response = await client.get(
            URL,
            params={
                "action": "parse",
                "page": title,
                "prop": "wikitext",
                "format": "json",
                "formatversion": 2,
                "redirects": 1,
            },
        )
        response.raise_for_status()
        try:
            pages.append(response.json()["parse"]["wikitext"])
        except KeyError, TypeError, ValueError:
            raise ListUnreadable("Wikipedia has no list of the Nasdaq 100 any more.") from None
    return spells(members(pages[0]), changes(pages[1]))


def _plain(text: str) -> str:
    text = re.sub(r"<ref[^>]*/>|<ref.*?</ref>|<!--.*?-->", "", text, flags=re.S)
    text = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", text)
    return re.sub(r"\{\{[^{}]*\}\}", "", text)


def _rows(text: str) -> list[list[str]]:
    rows = re.split(r"\n\|-[^\n]*", text)
    return [[" ".join(c.split()) for c in re.split(r"\n\||\|\|", row)[1:]] for row in rows]


def members(page: str) -> dict[str, str]:
    """The tickers of today and their companies."""
    start = page.find('id="constituents"')
    table = page[start : page.find("\n|}", start)]
    table = re.sub(r"\{\{[^{}|]*\|([A-Z.]+)[^{}]*\}\}", r"\1", table)  # a ticker with its link
    found = {r[0]: r[1] for r in _rows(_plain(table)) if len(r) > 1 and TICKER.fullmatch(r[0])}
    if start < 0 or len(found) not in SIZES:
        raise ListUnreadable(f"The list of the Nasdaq 100 has {len(found)} shares, so it is wrong.")
    return found


def changes(page: str) -> list[Change]:
    found = []
    for cells in _rows(_plain(page)):
        for n, cell in enumerate(cells):
            try:
                day = datetime.strptime(cell, "%B %d, %Y").date()
            except ValueError:
                continue
            new, new_name, old, old_name, *_ = [*cells[n + 1 :], *[""] * 4]
            joined = (RENAMED.get(new, new), new_name) if TICKER.fullmatch(new) else None
            left = (old, old_name) if TICKER.fullmatch(old) else None
            found.append(Change(day, joined, left))
            break
    if not found:
        raise ListUnreadable("The list of changes of the Nasdaq 100 cannot be read.")
    return found


def spells(today: dict[str, str], changes: list[Change]) -> list[Spell]:
    """Go back from the shares of today, one day of changes after the other."""
    there: dict[str, tuple[str, date | None]] = {t: (name, None) for t, name in today.items()}
    done: list[Spell] = []
    days = defaultdict(list)
    for change in changes:
        days[change.day].append(change)
    for day in sorted(days, reverse=True):
        for change in days[day]:
            if change.joined and change.joined[0] in there:
                ticker = change.joined[0]
                name, left = there.pop(ticker)
                done.append(Spell(ticker, name, day, left))
        for change in days[day]:
            if change.left:
                there.setdefault(change.left[0], (change.left[1], day))
        if len(there) not in SIZES:
            raise ListUnreadable(f"The changes of {day} give {len(there)} shares, so one is wrong.")
    return done + [Spell(ticker, name, None, left) for ticker, (name, left) in there.items()]
