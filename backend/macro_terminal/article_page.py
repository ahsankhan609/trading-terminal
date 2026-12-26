"""Finds the text of an article in a web page, with its author and the name of the website.

No list of websites: the part of the page that has the most text in paragraphs is the article.
"""

import json
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any

from .news_sources import LONGEST_TEXT, plain_text

FEWEST = 400  # letters, or it is only the beginning of an article
SHORT = 40  # letters of a paragraph that says little about where the article is
MOST_LINKS = 0.6  # of the letters of a paragraph; more is a list of links
VOID = frozenset("area base br col embed hr img input link meta source track wbr".split())
SKIP = frozenset(
    "script style noscript svg figure figcaption iframe form button nav aside footer header select"
    " template video audio dialog table".split()
)
BLOCKS = frozenset("p li blockquote h2 h3 h4 pre".split())
# Parts of a page that are not the article, by the names in "class" and "id".
OTHER = re.compile(
    r"(?i)(?:^|[\s_-])(?:related|recommend\w*|newsletter|subscri\w+|share|sharing|social|promo\w*"
    r"|comments?|disclaimer|disclosure|advert\w*|ads?|sponsor\w*|breadcrumbs?|sidebar|author-?bio"
    r"|about-?author|byline|tags?|cookie\w*|popup|modal|read-?more|more-?(?:news|stories|from)"
    r"|trending|toc|table-?of-?contents|faq-?nav|footer|menu|copyright)(?:$|[\s_-])"
)
TOPIC = re.compile(r"(?<!\S)(?:tag|category)-\S+")
# Paragraphs that websites put between those of the article.
EXTRA = re.compile(
    r"(?i)^(?:(?:also )?read(?: more| also| next)?:|related(?: articles?| stories)?:|see also:"
    r"|sign up|subscribe|follow us|join (?:us|our)|click here|advertisement|sponsored"
    r"|image (?:source|credit)|photo:|source:|copyright|©|all rights reserved|don[’']t miss"
    r"|get (?:the|our) .{0,40}newsletter|this article (?:was|is) (?:originally|for informational)"
    r"|disclaimer|disclosure:|thank you for reading|to contact the (?:author|editor|reporter)"
    r"|contact \S+ ?\S* for any questions|published on \w+ \d+, \d{4}$|start every day with"
    r"|for questions about this article|(?:daily )?(?:debrief )?newsletter$|\S+ has no position in)"
)
AUTHOR = re.compile(r"(?i)^(?:written |reported |posted )?by:?\s+|\s*\|.*$|\s*,? contributor$")
SITE_TAIL = re.compile(r"\s+(?:[|–—:]|-)\s+.*$|\.com$", re.S)


@dataclass
class Page:
    text: str | None = None  # None when the page has no article that can be read
    author: str | None = None
    site: str | None = None
    closed: bool = False  # only for those who pay


@dataclass
class _Node:
    tag: str
    skip: bool
    parent: _Node | None
    parts: list[str | _Node] = field(default_factory=list)
    score: float = 0


class _Tree(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = self.at = _Node("root", skip=False, parent=None)
        self.meta: dict[str, str] = {}
        self.data: list[str] = []  # JSON-LD
        self._reads_data = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        given = {k: v or "" for k, v in attrs}
        if tag == "meta":
            if name := given.get("property") or given.get("name"):
                self.meta.setdefault(name.lower(), given.get("content", "").strip())
            return
        if tag == "script":
            self._reads_data = "ld+json" in given.get("type", "")
            if self._reads_data:
                self.data.append("")
        if tag == "br":
            self.at.parts.append(" ")
        if tag in VOID:
            return
        if tag in BLOCKS:  # they are often not closed
            node: _Node | None = self.at
            while node is not None and node.tag not in ("div", "article", "section", "ul", "ol"):
                if node.tag == tag == "p" and node.parent is not None:
                    self.at = node.parent
                    break
                node = node.parent
        # WordPress writes the topics of an article there too, such as "tag-share-prices".
        named = TOPIC.sub("", f"{given.get('class', '')} {given.get('id', '')}")
        whole = tag in ("html", "body", "main", "article")
        skip = self.at.skip or tag in SKIP or (not whole and bool(OTHER.search(named)))
        node = _Node(tag, skip, self.at)
        self.at.parts.append(node)
        self.at = node

    def handle_endtag(self, tag: str) -> None:
        if tag == "script":
            self._reads_data = False
        node: _Node | None = self.at
        while node is not None and node.tag != tag:
            node = node.parent
        if node is not None and node.parent is not None:
            self.at = node.parent

    def handle_data(self, data: str) -> None:
        if self._reads_data:
            self.data[-1] += data
        elif not self.at.skip:
            self.at.parts.append(data)


def _text(node: _Node, *, links: bool = False) -> str:
    """The text inside. With `links` only that of links."""
    if node.skip:
        return ""
    if links and node.tag == "a":
        links = False
    parts = [
        _text(p, links=links) if isinstance(p, _Node) else "" if links else p for p in node.parts
    ]
    return "".join(parts)


def _tidy(text: str) -> str:
    text = re.sub(r"\s+", " ", text.replace("\xa0", " ").replace("\u200b", "")).strip()
    return re.sub(r" ([,.;:!?%)])(?= |$)", r"\1", text)


def _blocks(node: _Node) -> list[_Node]:
    """The paragraphs, in their order. A list item that has paragraphs is not one itself."""
    found: list[_Node] = []
    for part in node.parts:
        if isinstance(part, _Node) and not part.skip:
            inner = _blocks(part)
            found += [part] if part.tag in BLOCKS and not inner else inner
    return found


def _paragraph(node: _Node) -> str:
    text = _tidy(_text(node))
    if not text or EXTRA.search(text):
        return ""
    if node.tag not in ("h2", "h3", "h4"):
        linked = len(_tidy(_text(node, links=True)))
        if linked > MOST_LINKS * len(text):
            return ""
    return f"• {text}" if node.tag == "li" else text


def _article(root: _Node) -> str:
    """The text of the part with the most paragraphs."""
    best = None
    nodes: dict[int, _Node] = {}
    for block in _blocks(root):
        text = _paragraph(block)
        if block.tag in ("h2", "h3", "h4", "li") or len(text) < SHORT:
            continue
        share, node = float(len(text)), block.parent
        for _ in range(4):  # the part around it counts less, or the whole page would always win
            if node is None or node.tag in ("body", "html", "root"):
                break
            node.score += share
            nodes[id(node)] = node
            share, node = share * 0.75, node.parent
    if nodes:
        best = max(nodes.values(), key=lambda n: n.score)
    if best is None:
        return ""
    found: list[str] = []
    headings: list[str] = []
    for block in _blocks(best):
        text = _paragraph(block)
        if block.tag in ("h2", "h3", "h4"):
            headings = [text] if text else []  # kept only when a text follows
        elif text and text not in found:
            found += [*headings, text]
            headings = []
    while found and found[-1].endswith(("…", "...")):  # the beginnings of other articles
        found.pop()
    return "\n\n".join(found)


def _objects(data: list[str]) -> list[dict[str, Any]]:
    """Everything in the JSON-LD of the page."""
    found = []
    for text in data:
        try:
            left = [json.loads(text, strict=False)]
        except ValueError, RecursionError:
            continue
        while left:
            one = left.pop(0)
            if isinstance(one, list):
                left += one
            elif isinstance(one, dict):
                found.append(one)
                left += [v for v in one.values() if isinstance(v, dict | list)]
    return found


def _is_article(one: dict[str, Any]) -> bool:
    kinds = one.get("@type")
    kinds = kinds if isinstance(kinds, list) else [kinds]
    return any(isinstance(k, str) and k.endswith(("Article", "Posting", "Report")) for k in kinds)


def _names(value: Any, all_of_them: list[dict[str, Any]]) -> list[str]:
    found = []
    for one in value if isinstance(value, list) else [value]:
        if isinstance(one, str):
            found.append(one)
        elif isinstance(one, dict):
            name = one.get("name")
            if not name and one.get("@id"):
                same = (o.get("name") for o in all_of_them if o.get("@id") == one["@id"])
                name = next((n for n in same if n), None)
            if isinstance(name, str):
                found.append(name)
    return found


def _author(names: list[str], site: str) -> str | None:
    found = []
    for name in names:
        name = AUTHOR.sub("", _tidy(plain_text(name) or "")).removeprefix(f"{site} by ")
        if name and "://" not in name and "@" not in name and name.casefold() != site.casefold():
            found.append(name)
    return ", ".join(dict.fromkeys(found))[:120] or None


def read_page(content: str) -> Page:
    tree = _Tree()
    tree.feed(content)
    tree.close()
    objects = _objects(tree.data)
    articles = [o for o in objects if _is_article(o)]
    publishers = [n for a in articles for n in _names(a.get("publisher"), objects)]
    named = next((n for n in (tree.meta.get("og:site_name"), *publishers) if n), "")
    site = SITE_TAIL.sub("", _tidy(plain_text(named) or ""))
    authors = [n for a in articles for n in _names(a.get("author"), objects)]
    if not authors:
        authors = [
            tree.meta[k] for k in ("author", "article:author", "parsely-author") if tree.meta.get(k)
        ]
    closed = any(str(a.get("isAccessibleForFree")).lower() == "false" for a in articles)
    text = _article(tree.root)
    written = max(
        (
            plain_text(a["articleBody"]) or ""
            for a in articles
            if isinstance(a.get("articleBody"), str)
        ),
        key=len,
        default="",
    )
    if len(text) < FEWEST or len(written) > 2 * len(text):
        text = written if len(written) > len(text) else text
    return Page(
        text=text[:LONGEST_TEXT] if len(text) >= FEWEST else None,
        author=_author(authors, site),
        site=site if 1 < len(site) <= 40 else None,
        closed=closed,
    )
