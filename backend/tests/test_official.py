"""Numbers of central banks and exchanges, in the forms in which they come."""

from datetime import UTC, date, datetime, timedelta

import httpx
import pytest

from macro_terminal import official
from macro_terminal.official import OfficialUnavailable

SINCE = date(2026, 12, 1)


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(official, "TRY_AGAIN", 0)


RIKSBANK = '[{"date":"2026-12-22","value":4.51},{"date":"2026-12-23","value":4.55}]'
CANADA = """{"observations":[{"d":"2026-12-22","X.Y":{"v":"3.31"}},{"d":"2026-12-23"},
{"d":"2026-12-24","X.Y":{"v":"3.35"}}]}"""
ECB = "KEY,TIME_PERIOD,OBS_VALUE\nA,2026-12-22,2.91\nA,2026-12-23,\nA,2026-12-24,2.95\n"
STOXX = "Date;Symbol;Indexvalue\r\n27.11.2026;V1X;13.1\r\n23.12.2026;V1X;14.52\r\n"


def answering(text, status=200):
    asked = []

    def handle(request):
        asked.append(str(request.url))
        return httpx.Response(status, text=text)

    return httpx.AsyncClient(transport=httpx.MockTransport(handle)), asked


@pytest.mark.parametrize(
    ("origin", "text", "values", "url"),
    [
        ("riksbank", RIKSBANK, [(22, 4.51), (23, 4.55)], "/Observations/X.Y/2026-12-01/"),
        ("bank_of_canada", CANADA, [(22, 3.31), (24, 3.35)], "start_date=2026-12-01"),
        ("ecb", ECB, [(22, 2.91), (24, 2.95)], "startPeriod=2026-12-01"),
        ("stoxx", STOXX, [(23, 14.52)], "/X.Y.txt"),
    ],
)
async def test_each_form_is_read(origin, text, values, url):
    client, asked = answering(text)
    found = await official.read(client, origin, "X.Y", SINCE)
    assert found == [(date(2026, 12, day), value) for day, value in values]
    assert url in asked[0]


async def test_impossible_numbers_are_left_out():
    later = datetime.now(UTC).date() + timedelta(days=9)
    text = f'[{{"date":"{later}","value":4}},{{"date":"2026-12-22","value":NaN}}]'
    client, _ = answering(text)
    assert await official.read(client, "riksbank", "X", SINCE) == []


async def test_nothing_new_is_no_mistake():
    client, _ = answering("", 204)
    assert await official.read(client, "riksbank", "X", SINCE) == []


@pytest.mark.parametrize(
    ("text", "status", "says"),
    [
        ("slow down", 429, "answered 429"),
        ("<html>", 200, "unreadable"),
        ("[1]", 200, "unreadable"),
    ],
)
async def test_a_wrong_answer_is_said_in_words(text, status, says):
    client, _ = answering(text, status)
    with pytest.raises(OfficialUnavailable, match=says):
        await official.read(client, "riksbank", "X", SINCE)


async def test_a_flood_is_stopped(monkeypatch):
    monkeypatch.setattr(official, "MOST", 10)
    client, _ = answering(RIKSBANK)
    with pytest.raises(OfficialUnavailable, match="too much"):
        await official.read(client, "riksbank", "X", SINCE)


async def test_no_connection():
    asked = []

    def fail(request):
        asked.append(request)
        raise httpx.ConnectError("no")

    client = httpx.AsyncClient(transport=httpx.MockTransport(fail))
    with pytest.raises(OfficialUnavailable, match="The ECB does not answer"):
        await official.read(client, "ecb", "X", SINCE)
    assert len(asked) == official.TRIES


async def test_one_failure_is_not_the_end():
    asked = []

    def handle(request):
        asked.append(request)
        if len(asked) == 1:
            raise httpx.ConnectError("No address associated with hostname")
        return httpx.Response(200, text=ECB)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    assert len(await official.read(client, "ecb", "X", SINCE)) == 2
    assert len(asked) == 2


async def test_a_refusal_is_not_asked_again():
    client, asked = answering("", 429)
    with pytest.raises(OfficialUnavailable):
        await official.read(client, "riksbank", "X", SINCE)
    assert len(asked) == 1
