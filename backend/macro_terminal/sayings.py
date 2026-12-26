"""Short quotes of well-known investors, from Wikiquote, for the start screen.

They are read through Wikiquote's API, one page at a time with a pause between them. The interface
keeps them on the laptop and asks again only after weeks. A page has a list of quotes, and under
each one where it comes from. Only a quote with such a source is taken, and never one from a part
that the page calls disputed or misattributed, or that is about the person. Of a long quote, only
the sentence that the page prints bold is taken.
"""

import asyncio
import html
import logging
import re

import httpx
from pydantic import BaseModel

log = logging.getLogger(__name__)

AUTHORS = {  # the page, and the name as it is shown
    "Warren Buffett": "Warren Buffett",
    "Charlie Munger": "Charlie Munger",
    "Benjamin Graham": "Benjamin Graham",
    "Peter Lynch": "Peter Lynch",
    "John Bogle": "John Bogle",
    "George Soros": "George Soros",
    "John Templeton": "John Templeton",
    "Philip Arthur Fisher": "Philip Fisher",
    "Howard Marks": "Howard Marks",
    "Ray Dalio": "Ray Dalio",
}
API = "https://en.wikiquote.org/w/api.php"
USER_AGENT = "MacroTerminal/0.5 (personal desktop app)"
PAUSE_SECONDS = 2.0  # between two pages

SHORTEST, LONGEST = 30, 240  # letters of a quote
LONGEST_SOURCE = 90

# Parts of a page whose quotes are not taken. The last two are books of Graham about farm policy.
NOT_TAKEN = re.compile(
    r"disput|misattrib|attributed|about|external|see also|notes|references"
    r"|storage and stability|world commodities",
    re.I,
)
# The same words under a single quote say that it is in doubt.
IN_DOUBT = re.compile(r"disput|misattrib|unsourced|unverified|apocryphal|paraphras|no source", re.I)
# Only what has to do with money and markets: the pages also have much about politics and life.
ABOUT_MONEY = re.compile(
    r"\b(invest|market|stock|share|price|value|valuation|money|risk|business|compan|buy|bought|sell|"
    r"sold|capital|profit|loss|lose|wealth|fund|trade|trader|trading|speculat|cycle|debt|bond|"
    r"portfolio|return|compound|patien|earnings|dividend|bubble|economy)",
    re.I,
)
CRUDE = re.compile(r"\b(bitch|shit|fuck|damn)", re.I)
# A source that only says where in a book something stands. The book is in the heading then.
PLACE_IN_BOOK = re.compile(r"(part|chapter|preface|introduction|page|pp?\.|\d{4} edition)\b", re.I)


class Saying(BaseModel):
    text: str
    author: str
    source: str


def _template(match: re.Match[str]) -> str:
    """A citation template becomes its title and year, and a link to Wikipedia its words."""
    name, _, rest = match[1].partition("|")
    parts = rest.split("|")
    given = dict(p.split("=", 1) for p in parts if "=" in p)
    given = {k.strip().lower(): v.strip() for k, v in given.items()}
    if name.strip().lower().startswith("cite"):
        year = re.search(r"\b(19|20)\d\d\b", given.get("date", "") + " " + given.get("year", ""))
        title = given.get("title", "").strip(" '\"")
        return ", ".join(x for x in (title, year[0] if year else "") if x)
    if name.strip().lower() == "w" and rest:
        return parts[-1]
    return ""


def plain(wikitext: str) -> str:
    """Wikitext without its marks."""
    text = re.sub(r"<!--.*?-->", "", wikitext)
    text = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?(</ref>|$)", "", text)
    for _ in range(3):  # one template can hold another
        text = re.sub(r"\{\{([^{}]*)\}\}", _template, text)
    text = re.sub(r"\[\[(?:File|Image):[^\]]*\]\]", "", text)
    text = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", text)  # a link to another page
    text = re.sub(r"\[https?://\S+\s+([^\]]*)\]", r"\1", text)  # a link with words
    text = re.sub(r"\[https?://\S+\]|https?://\S+", "", text)
    text = re.sub(r"'{2,}", "", re.sub(r"<[^>]+>", " ", text))  # bold and italic
    text = text.replace("{{", "").replace("}}", "")
    text = html.unescape(text)
    text = re.sub(r"\(\s*[,;]?\s*\)|\[\s*\]", "", text)
    return re.sub(r"\s+", " ", text).strip(" ,;:")


def _short_source(source: str) -> str:
    source = re.sub(r"\s*\((?:quote )?at [\d:]+[^)]*\)", "", source).strip(" .,;:-")
    if source.count(")") > source.count("("):
        source = source.rstrip(")")
    if len(source) <= LONGEST_SOURCE:
        return source
    cut = source[:LONGEST_SOURCE]
    at = max(cut.rfind(mark) for mark in (", ", "; ", ". ", " ("))
    return (cut[:at] if at > LONGEST_SOURCE // 3 else cut.rsplit(" ", 1)[0]).strip(" .,;:-") + " …"


def _fits(text: str, source: str) -> bool:
    if not SHORTEST <= len(text) <= LONGEST or CRUDE.search(text):
        return False
    # A part of a sentence, or words of somebody else in it.
    if text[0].islower() or text.startswith(("[", "(", "…", "...")):
        return False
    return bool(ABOUT_MONEY.search(text) or ABOUT_MONEY.search(source))


def _words(wikitext: str, source: str) -> str:
    """The quote, or the sentence in it that is printed bold, whichever fits."""
    bold = re.findall(r"'''(.+?)'''", wikitext)
    for n, part in enumerate([wikitext, *bold]):
        text = re.sub(r"^(\.\.\.|…)\s*", "", plain(part))
        if text[:1] in ('"', "“") and text[-1:] in ('"', "”"):
            text = text[1:-1].strip()  # the page wraps it in quotes of its own
        if n and not text.endswith((".", "!", "?")):
            continue  # only a whole sentence
        if _fits(text, source):
            return text
    return ""


def parse(wikitext: str, author: str) -> list[Saying]:
    found: list[Saying] = []
    headings: dict[int, str] = {}
    quote, sources, doubted = "", [], False

    def take() -> None:
        nonlocal quote, sources, doubted
        source = next(
            (s for s in map(plain, sources) if len(s) > 3 and not s.lower().startswith("variant")),
            "",
        )
        if source and PLACE_IN_BOOK.match(source):
            books = (plain(h) for _, h in sorted(headings.items(), reverse=True))
            source = next((b for b in books if re.search(r"\((19|20)\d\d\)", b)), source)
        if source and not doubted and (text := _words(quote, source)):
            found.append(Saying(text=text, author=author, source=_short_source(source)))
        quote, sources, doubted = "", [], False

    for line in wikitext.splitlines():
        if heading := re.match(r"(={2,6})\s*(.*?)\s*=+\s*$", line):
            take()
            level = len(heading[1])
            headings = {k: v for k, v in headings.items() if k < level} | {level: heading[2]}
        elif any(NOT_TAKEN.search(h) for h in headings.values()) or not headings:
            continue
        elif line.startswith("**"):
            if IN_DOUBT.search(line):
                doubted = True
            sources.append(line.lstrip("*: "))
        elif line.startswith("*"):
            take()
            quote = line.lstrip("*: ")
    take()
    return found


class Sayings:
    """Reads the pages once, and keeps what it found until the app ends."""

    def __init__(
        self, transport: httpx.AsyncBaseTransport | None = None, pause: float = PAUSE_SECONDS
    ) -> None:
        self._transport = transport
        self._pause = pause
        self._lock = asyncio.Lock()
        self._found: list[Saying] = []

    async def read(self) -> list[Saying]:
        """All of them, or what could be read. An empty list when Wikiquote does not answer."""
        async with self._lock:
            if self._found:
                return self._found
            found: list[Saying] = []
            async with httpx.AsyncClient(
                timeout=15, headers={"User-Agent": USER_AGENT}, transport=self._transport
            ) as client:
                for page, author in AUTHORS.items():
                    try:
                        response = await client.get(
                            API,
                            params={
                                "action": "parse",
                                "page": page,
                                "prop": "wikitext",
                                "format": "json",
                                "formatversion": 2,
                                "redirects": 1,
                                "maxlag": 5,
                            },
                        )
                        if response.status_code in (429, 503):
                            log.info("Wikiquote asks to wait")
                            break
                        wikitext = response.raise_for_status().json()["parse"]["wikitext"]
                        found += parse(wikitext, author)
                    except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
                        log.info("Wikiquote: %s was not read (%s)", page, type(exc).__name__)
                    await asyncio.sleep(self._pause)
            self._found = found
            log.info("Wikiquote: %d quotes", len(found))
            return found
