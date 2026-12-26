import httpx
import pytest

from macro_terminal.connection_tests import run_test

KEYS = {"api_key": "SECRET"}


@pytest.mark.parametrize(
    ("provider", "status", "ok"),
    [
        ("fred", 200, True),
        ("fred", 400, False),
        ("marketaux", 401, False),
        ("marketaux", 402, False),
        ("finnhub", 200, True),
        ("finnhub", 429, False),
        ("opencode_zen", 401, False),
        ("opencode_zen", 503, False),
        ("google_ai", 200, True),
        ("google_ai", 400, False),
        ("unsplash", 200, True),
        ("unsplash", 401, False),
        ("unsplash", 403, False),
    ],
)
async def test_status_mapping_never_leaks_the_key(provider, status, ok):
    transport = httpx.MockTransport(lambda _: httpx.Response(status, text="echo SECRET"))
    result = await run_test(provider, KEYS, transport)
    assert result.ok is ok
    assert "SECRET" not in result.message


async def test_network_failure_does_not_leak_the_key():
    def fail(request):
        raise httpx.ConnectError(f"failed: {request.url}")

    result = await run_test("fred", KEYS, httpx.MockTransport(fail))
    assert not result.ok
    assert "SECRET" not in result.message


async def test_key_with_characters_that_cannot_go_in_a_header():
    result = await run_test(
        "finnhub",
        {"api_key": "“quoted”"},
        httpx.MockTransport(lambda _: httpx.Response(200)),
    )
    assert not result.ok
