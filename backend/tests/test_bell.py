import asyncpg
import pytest

from macro_terminal.bell import Bell, Note, of_alert, of_news
from macro_terminal.calendar_alerts import Alert
from macro_terminal.news import Headline


def headline(id, impact, **more):
    fields = dict.fromkeys(Headline.model_fields)
    fields |= {
        "id": id,
        "title": f"Title {id}",
        "impact": impact,
        "source": "x",
        "publisher": "Wire",
    }
    fields |= {"symbols": [], "moods": [], "others": []}
    return Headline.model_construct(**(fields | more))


def test_the_text_of_urgent_news():
    assert of_news([]) == []
    main = headline(2, 0.9, symbols=["GOLD", "DXY", "OIL"], moods=[0.6, -0.45, 0.1])
    (note,) = of_news([headline(1, None), main, headline(3, 0.2)])
    assert note.title == "Title 2"
    assert note.about == "news:2"
    assert note.lines == ["GOLD ▲ +0.60   DXY ▼ −0.45", "Wire · 2 more urgent items"]
    (other,) = of_news([headline(4, 0.8, others=["NVDA"], publisher=None)])
    assert other.lines == ["NVDA   not in your watchlist"]


@pytest.mark.parametrize(
    ("given", "about"),
    [({"event_id": "v1"}, "event:v1"), ({"macro": "fed"}, "macro:fed"), ({}, "calendar")],
)
def test_what_a_click_opens(given, about):
    assert of_alert(Alert(title="T", lines=[], **given)).about == about


async def test_alerts_are_kept_until_they_are_seen(database):
    waiting = [[Note(title="A", lines=["one", "two"], about="tasks")], []]

    async def take():
        return waiting.pop() if waiting else []

    bell = Bell(database, [take])
    await bell.look()
    assert (bell.newest, bell.unseen) == (0, 0)
    await bell.look()
    assert bell.unseen == 1
    (first,) = await bell.list()
    assert (first.title, first.lines, first.seen) == ("A", ["one", "two"], False)
    waiting.append([Note(title="B", lines=[], about="calendar")])
    await bell.look()
    await bell.mark_seen(first.id)
    assert bell.unseen == 1, "the newer one came after the list was read"
    assert [(n.title, n.seen) for n in await bell.list()] == [("B", False), ("A", True)]
    again = Bell(database, [])  # the app starts again
    await again.look()
    assert (again.newest, again.unseen) == (bell.newest, 1)


async def test_nothing_is_lost_when_a_part_or_the_database_fails(database, monkeypatch):
    async def take():
        return [Note(title="A", lines=[], about="tasks")]

    async def broken():
        raise ValueError

    bell = Bell(database, [take, broken])
    with pytest.raises(ValueError):
        await bell.look()
    assert bell.unseen == 1

    bell = Bell(database, [take])
    with monkeypatch.context() as patched:
        patched.setattr(asyncpg.Connection, "execute", broken)
        with pytest.raises((TypeError, ValueError)):
            await bell.look()
    bell._sources = []
    await bell.look()
    assert bell.unseen == 2


async def test_old_ones_are_removed(database):
    await database.pool.execute(
        "INSERT INTO notifications (at, title, lines, about)"
        " VALUES (now() - interval '91 days', 'old', '{}', 'tasks')"
    )

    async def take():
        return [Note(title="new", lines=[], about="tasks")]

    bell = Bell(database, [take])
    await bell.look()
    assert [n.title for n in await bell.list()] == ["new"]
