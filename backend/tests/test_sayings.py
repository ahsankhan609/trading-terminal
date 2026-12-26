import httpx

from macro_terminal import news_sources
from macro_terminal.sayings import AUTHORS, Sayings, parse

# Made-up text in the shape of a Wikiquote page. It quotes nobody.
PAGE = """
'''Somebody''' is an investor.
* A line before the first heading is not a quote about the market at all.
== Quotes ==
[[File:Picture.jpg|thumb|The stock market picture text is not a quote.]]
* '''Buy the whole [[business|company]] only when its price is far below what it is worth.'''
** As quoted in ''The Book of Examples'' (1995), p. 7<ref>{{cite web|title=Hidden}}</ref>
* A quote about the market without any source is not taken, however good.
* The market in this one is only known from a doubtful place, so it is left out.
** Unsourced variant, as told on a forum
* My favourite colour is blue, and I like long walks in the hills.
** ''A diary'' (1990)
* ... and so the price of a share is only the last thing that somebody paid.
** ''A speech'' (1991)
* Risk is what is left after you think you have thought of everything that can happen.
** {{cite web|title=A talk about risk|date=4 March 2001|url=https://example.org/x}} (quote at 3:05)
=== ''A Book of Markets'' (1958) ===
* '''A company that earns money is worth more than a story about one.''' The rest of this long
  paragraph goes on and on, far past what fits on a start screen, so that only the bold sentence of
  it is taken: more words, more words, more words, more words, more words, more words, more words,
  more words, more words, more words.
** Chapter 3, p. 12
== Disputed ==
* The market can stay wrong for longer than you can pay your bills.
** ''Some book'' (2000)
=== More ===
* A second doubtful line about the price of a stock, under the same heading.
** ''Some book'' (2000)
== Misattributed ==
* Price is what you hear and value is what you never said about the market.
** ''Some book'' (2000)
== Quotes about Somebody ==
* He knew the market better than anybody else that I have ever met.
** A friend (2001)
"""


def test_takes_only_quotes_with_a_source_from_the_right_parts():
    found = {s.text: s.source for s in parse(PAGE.replace("\n  ", " "), "Somebody")}
    assert found == {
        "Buy the whole company only when its price is far below what it is worth.": (
            "As quoted in The Book of Examples (1995), p. 7"
        ),
        "Risk is what is left after you think you have thought of everything that can happen.": (
            "A talk about risk, 2001"
        ),
        "A company that earns money is worth more than a story about one.": (
            "A Book of Markets (1958)"
        ),
    }


def answer(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"parse": {"wikitext": PAGE.replace("\n  ", " ")}})


async def test_reads_each_page_once_with_a_plain_name_of_the_program():
    asked = []

    def server(request):
        asked.append(request)
        return answer(request)

    source = Sayings(httpx.MockTransport(server), pause=0)
    found = await source.read()
    assert {s.author for s in found} == set(AUTHORS.values())
    assert await source.read() == found
    assert len(asked) == len(AUTHORS)
    # The same name as for the news: it says nothing about this project or its user.
    assert asked[0].headers["User-Agent"] == news_sources.AGENT


async def test_stops_when_asked_to_wait_and_survives_bad_pages():
    asked = []

    def busy(request):
        asked.append(request)
        return httpx.Response(429)

    assert await Sayings(httpx.MockTransport(busy), pause=0).read() == []
    assert len(asked) == 1

    def broken(request):
        if request.url.params["page"] == "Warren Buffett":
            return answer(request)
        return httpx.Response(200, json={"error": {"code": "missingtitle"}})

    found = await Sayings(httpx.MockTransport(broken), pause=0).read()
    assert {s.author for s in found} == {"Warren Buffett"}
