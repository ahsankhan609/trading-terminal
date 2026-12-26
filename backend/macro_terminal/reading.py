"""Helps to read an article: the names of instruments in it, and its most important numbers.

Only rules, no model.
"""

import asyncio
import re
from collections.abc import Iterable

import asyncpg
from pydantic import BaseModel

from .news import Story, story
from .news_links import Index
from .news_names import Names, pattern
from .ratings import Record, records

MOST_FACTS = 5
LONGEST_FACT = 260  # letters
SENTENCE = re.compile(
    r"(?<=[.!?][\"”’')\]])\s+(?=[A-Z“\"$€£•])|(?<=[^\s.][.!?])\s+(?=[A-Z“\"$€£•])"
)
# A point after these does not end a sentence.
SHORT = re.compile(
    r"(?:\b(?:Mr|Mrs|Ms|Dr|Sen|Rep|Gov|Gen|St|vs|No|Inc|Corp|Co|Ltd|Jan|Feb|Mar|Apr|Aug|Sept?|Oct"
    r"|Nov|Dec|U\.S|U\.K|a\.m|p\.m)|\b[A-Z])\.$"
)
MONEY = re.compile(
    r"[$€£¥₹]\s?\d[\d,.]*\d?(?:\s?(?:trillion|billion|million|bn|[TBMK]\b))?"
    r"|\b\d[\d,.]*\s?(?:trillion|billion|million)\b"
)
SHARE = re.compile(r"\b\d[\d,.]*\s?(?:%|percent\b|per cent\b|basis points?\b|bps\b)")
MONTH = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?"
    r"|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?"
)
DATE = re.compile(
    rf"\b{MONTH} \d{{1,2}}\b(?:, \d{{4}})?|\b\d{{1,2}} {MONTH}(?: \d{{4}})?\b|\bQ[1-4]\b"
)
ADVERT = re.compile(r"(?i)\b(?:sign up|subscribe|free (?:trial|report|to use)|click|newsletter)\b")


class Mark(BaseModel):
    """A name in one paragraph. The numbers count as JavaScript does."""

    paragraph: int  # -1 is the headline
    start: int
    end: int
    symbol: str  # our name, or the broker's when it is not in the watchlist
    name: str
    watched: bool


class Watched(BaseModel):
    symbol: str
    broker_symbol: str | None
    name: str
    asset_class: str
    news_names: list[str]


def paragraphs(body: str | None) -> list[str]:
    return [p for p in re.split(r"\n{2,}", body or "") if p]


def _units(text: str, at: int) -> int:
    """JavaScript counts a character such as 📈 as two."""
    return at + sum(ord(c) > 0xFFFF for c in text[:at])


def marks(
    index: Index | None, title: str, body: str | None, watched: Iterable[Watched], *, crypto: bool
) -> list[Mark]:
    """Each instrument where a paragraph names it first."""
    ours: dict[str, Watched] = {}
    own: list[tuple[re.Pattern, Watched]] = []
    for i in watched:
        ours |= {i.symbol: i, **({i.broker_symbol: i} if i.broker_symbol else {})}
        if i.news_names and (its := pattern(Names(), tuple(i.news_names))):
            own.append((its, i))
    found: list[Mark] = []
    for n, text in enumerate([title, *paragraphs(body)], start=-1):
        places: list[tuple[int, int, str, str, bool]] = []
        for its, i in own:
            if match := its.search(text):
                places.append((*match.span(), i.symbol, i.name, True))
        for (start, end), market in index.spans(text, crypto=crypto) if index else []:
            mine = next((ours[s] for s in market.same if s in ours), None)
            symbol = mine.symbol if mine else market.best.symbol
            places.append((start, end, symbol, (mine or market.best).name, mine is not None))
        last, seen = 0, set()
        for start, end, symbol, name, is_watched in sorted(places):
            if start >= end or start < last or symbol in seen or end > len(text):
                continue
            last = end
            seen.add(symbol)
            found.append(
                Mark(
                    paragraph=n,
                    start=_units(text, start),
                    end=_units(text, end),
                    symbol=symbol,
                    name=name,
                    watched=is_watched,
                )
            )
    return found


def sentences(text: str) -> list[str]:
    found: list[str] = []
    for part in SENTENCE.split(text):
        if found and SHORT.search(found[-1]):
            found[-1] += f" {part}"
        else:
            found.append(part)
    return found


def key_numbers(body: str | None) -> list[str]:
    """The sentences with the most numbers that matter, in the order of the article."""
    found: list[tuple[float, int, str]] = []
    for n, paragraph in enumerate(paragraphs(body)):
        for sentence in sentences(paragraph.replace("\n", " ")):
            text = sentence.strip().removeprefix("• ")
            money, share = len(MONEY.findall(text)), len(SHARE.findall(text))
            if not money + share or not 25 <= len(text) <= LONGEST_FACT or ADVERT.search(text):
                continue
            # The beginning of an article says the most. More than three numbers are a list.
            points = min(money, 2) + 1.2 * min(share, 2) + 0.5 * bool(DATE.search(text))
            found.append((points / (1 + 0.04 * n), len(found), text))
    best: list[tuple[float, int, str]] = []
    for one in sorted(found, key=lambda f: -f[0]):
        numbers = set(re.findall(r"\d[\d,.]*\d|\d", one[2]))
        said = [set(re.findall(r"\d[\d,.]*\d|\d", b[2])) for b in best]
        if not any(numbers <= other for other in said):  # the summary often says the same
            best.append(one)
        if len(best) == MOST_FACTS:
            break
    return [text for _, _, text in sorted(best, key=lambda f: f[1])]


class Article(Story):
    """An item with what helps to read it."""

    marks: list[Mark]
    facts: list[str]
    site: list[Record]  # how often clear ratings of this website's news came true
    by: list[Record]  # and of this author's


async def article(db: asyncpg.Pool, index: Index | None, news_id: int) -> Article | None:
    if (found := await story(db, news_id)) is None:
        return None
    rows = await db.fetch(
        "SELECT symbol, broker_symbol, name, asset_class, news_names FROM instruments"
        " WHERE in_watchlist"
    )
    watched = [Watched(**r) for r in rows]

    def read() -> tuple[list[Mark], list[str]]:
        return (
            marks(index, found.title, found.body, watched, crypto=found.crypto),
            key_numbers(found.body) if found.text == "article" else [],
        )

    named, facts = await asyncio.to_thread(read)
    return Article(
        **found.model_dump(),
        marks=named,
        facts=facts,
        site=await records(db, "n.publisher", found.publisher) if found.publisher else [],
        by=await records(db, "n.author", found.author) if found.author else [],
    )
