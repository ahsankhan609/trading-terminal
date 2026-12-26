"""Finds the address of an article by its headline, in the lists its website makes for programs.

Google News hides where its links lead, but names the website. Many websites publish their newest
articles in a news sitemap, named in robots.txt, or in an RSS feed.
Measured on 26 December 2026 with 362 headlines of one day on 60 websites: 88 were found.
"""

import html
import re
from urllib.parse import urljoin
from urllib.robotparser import RobotFileParser

MOST_LISTS = 2  # of one website
CDATA = re.compile(r"<!\[CDATA\[|\]\]>")
ENTRY = re.compile(r"<(url|item|entry)\b[^>]*>(.*?)</\1>", re.S)
TITLE = re.compile(r"<(?:news:)?title\b[^>]*>(.*?)</(?:news:)?title>", re.S)
ADDRESS = re.compile(r"<(?:loc|link)>(.*?)</(?:loc|link)>|<link\b[^>]*href=[\"']([^\"']+)", re.S)
INNER = re.compile(r"<sitemap>.*?<loc>(.*?)</loc>.*?</sitemap>", re.S)
FEED = re.compile(r"<link\b[^>]*application/rss\+xml[^>]*>", re.I)
HREF = re.compile(r"href=[\"']([^\"']+)", re.I)


def _plain(text: str) -> str:
    return html.unescape(CDATA.sub("", text)).strip()


def key(title: str) -> str:
    """Quotes, dashes and spaces differ between Google and the website."""
    return re.sub(r"[\W_]+", " ", html.unescape(title).casefold()).strip()


def _is_news(address: str) -> bool:
    return "news" in address.rsplit("/", 1)[-1].casefold() and not address.endswith(".gz")


def news_sitemaps(robots: RobotFileParser) -> tuple[list[str], list[str]]:
    """The lists of news, and the lists of lists where one could be."""
    named = robots.site_maps() or []
    news = [a for a in named if _is_news(a)]
    return news[:MOST_LISTS], [a for a in named if a not in news and not a.endswith(".gz")][:1]


def inner(text: str) -> list[str]:
    """The lists of news in a list of lists."""
    return [a for a in map(_plain, INNER.findall(text)) if _is_news(a)][:MOST_LISTS]


def feeds(page: str, url: str) -> list[str]:
    """The feed that the first page of a website names."""
    found = (HREF.search(link) for link in FEED.findall(page))
    addresses = [urljoin(url, html.unescape(f[1])) for f in found if f]
    return [a for a in addresses if "comment" not in a][:1]


def read_list(text: str) -> dict[str, str]:
    """The address of each headline."""
    found = {}
    for _, entry in ENTRY.findall(text):
        title, address = TITLE.search(entry), ADDRESS.search(entry)
        if title and address and (name := key(_plain(title[1]))):
            found.setdefault(name, _plain(address[1] or address[2]))
    return found
