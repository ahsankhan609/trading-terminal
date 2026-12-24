from datetime import UTC, datetime, timedelta

import httpx
import pytest

from macro_terminal.yahoo import (
    BEGINNING,
    Yahoo,
    YahooRefused,
    YahooUnavailable,
    oldest,
    parse,
)


def at(text: str) -> int:
    return int(datetime.fromisoformat(text).replace(tzinfo=UTC).timestamp())


def chart(rows, zone="America/New_York", **meta):
    columns = list(zip(*rows, strict=True))
    return {
        "meta": {"exchangeTimezoneName": zone, **meta},
        "timestamp": [at(t) for t in columns[0]],
        "indicators": {
            "quote": [
                dict(zip(("open", "high", "low", "close", "volume"), columns[1:], strict=True))
            ]
        },
    }


def test_minutes_without_trades_are_left_out():
    result = chart(
        [
            ("2026-12-23 15:00", 1, 2, 0.5, 1.5, 7),
            ("2026-12-23 15:01", None, None, None, None, None),
        ]
    )
    assert [c.close for c in parse(result, "1m")] == [1.5]


def test_the_latest_trade_is_not_a_candle():
    rows = [("2026-12-23 15:00", 1, 2, 0.5, 1.5, 7), ("2026-12-23 15:03:20", 1, 1, 1, 1, 0)]
    result = chart(rows, regularMarketTime=at("2026-12-23 15:03:20"))
    assert len(parse(result, "5m")) == 1


def test_daily_candles_start_at_midnight_on_the_exchange():
    rows = [("2026-07-01 12:20", 5, 5.1, 4.9, 5, 0), ("2026-12-23 13:20", 5, 5.1, 4.9, 5, 0)]
    assert [c.ts for c in parse(chart(rows, "America/Chicago"), "1d")] == [
        datetime(2026, 7, 1, 5, tzinfo=UTC),
        datetime(2026, 12, 23, 6, tzinfo=UTC),
    ]


def test_the_current_week_is_joined_from_its_two_rows():
    rows = [("2026-12-21 05:00", 90, 94, 89, 91, 100), ("2026-12-24 11:20", 88, 95, 87, 88.5, 5)]
    week = parse(chart(rows), "1w")
    assert [tuple(c)[:6] for c in week] == [
        (datetime(2026, 12, 21, 5, tzinfo=UTC), 90, 95, 87, 88.5, 105)
    ]
    # The yield's row for today has zeros in place of open, high and low.
    rows[1] = ("2026-12-24 11:20", 0.0, 0.0, 0.0, 88.5, 0)
    assert parse(chart(rows), "1w")[0][1:5] == (90, 94, 88.5, 88.5)


def test_a_negative_price_is_real_and_the_range_always_holds_the_close():
    # WTI on 20 April 2020, and a settlement price above the day's high.
    rows = [("2020-04-20 04:00", 17.7, 17.8, -40.3, -37.6, 1), ("2020-04-21 04:00", 1, 2, 1, 3, 1)]
    first, second = parse(chart(rows), "1d")
    assert (first.low, first.close) == (-40.3, -37.6)
    assert second.high == 3


async def test_weekly_requests_start_on_a_monday():
    assert BEGINNING.weekday() == 0
    asked = []

    def answer(request):
        asked.append(datetime.fromtimestamp(int(request.url.params["period1"]), UTC).weekday())
        return httpx.Response(200, json={"chart": {"result": [{"meta": {}}], "error": None}})

    yahoo = Yahoo(httpx.MockTransport(answer))
    for day in range(1, 8):
        start = datetime(2026, 12, day, tzinfo=UTC)
        assert await yahoo.candles("X", "1w", start, start + timedelta(days=30)) == []
    assert asked == [0] * 7
    await yahoo.close()


@pytest.mark.parametrize(
    ("response", "error", "limited"),
    [
        (httpx.Response(429, text="Too Many Requests"), YahooUnavailable, True),
        (httpx.Response(200, text="<html>"), YahooUnavailable, False),
        (httpx.Response(200, json={"nothing": 1}), YahooUnavailable, False),
        (
            httpx.Response(422, json={"chart": {"result": None, "error": {"code": "x"}}}),
            YahooRefused,
            None,
        ),
    ],
)
async def test_bad_answers_have_a_clear_reason(response, error, limited):
    yahoo = Yahoo(httpx.MockTransport(lambda _: response))
    with pytest.raises(error) as caught:
        await yahoo.quote("BZ=F")
    if limited is not None:
        assert caught.value.limited is limited
    await yahoo.close()


def test_limits():
    now = datetime.now(UTC)
    assert timedelta(days=29) < now - oldest("1m", now) < timedelta(days=30)
    assert timedelta(days=59) < now - oldest("5m", now) < timedelta(days=60)
    assert oldest("1d", now) == BEGINNING


async def test_years_before_the_first_trade_are_empty_and_not_an_error():
    error = {"code": "Bad Request", "description": "Data doesn't exist for startDate = 1"}
    body = {"chart": {"result": None, "error": error}}
    yahoo = Yahoo(httpx.MockTransport(lambda _: httpx.Response(400, json=body)))
    now = datetime.now(UTC)
    assert await yahoo.candles("BZ=F", "1d", BEGINNING, now) == []
    await yahoo.close()
