"""One cheap authenticated request per provider, to prove that a stored key works.

Messages are written here and never copied from a provider's error or an exception,
because FRED and Marketaux put the key in the URL and it would leak into the UI or logs.
"""

import httpx
from pydantic import BaseModel


class TestResult(BaseModel):
    __test__ = False  # not a pytest class

    ok: bool
    message: str


REJECTED = TestResult(ok=False, message="Key rejected. Check it and save it again.")


async def _fred(client: httpx.AsyncClient, keys: dict[str, str]) -> httpx.Response:
    return await client.get(
        "https://api.stlouisfed.org/fred/series",
        params={"series_id": "CPIAUCSL", "file_type": "json", "api_key": keys["api_key"]},
    )


async def _marketaux(client: httpx.AsyncClient, keys: dict[str, str]) -> httpx.Response:
    return await client.get(
        "https://api.marketaux.com/v1/news/all",
        params={"limit": 1, "api_token": keys["api_key"]},
    )


async def _finnhub(client: httpx.AsyncClient, keys: dict[str, str]) -> httpx.Response:
    return await client.get(
        "https://finnhub.io/api/v1/quote",
        params={"symbol": "AAPL"},
        headers={"X-Finnhub-Token": keys["api_key"]},
    )


async def _opencode_zen(client: httpx.AsyncClient, keys: dict[str, str]) -> httpx.Response:
    # Public without a key, but it answers 401 when a key is sent and is not valid.
    return await client.get(
        "https://opencode.ai/zen/v1/models",
        headers={"Authorization": f"Bearer {keys['api_key']}"},
    )


async def _google_ai(client: httpx.AsyncClient, keys: dict[str, str]) -> httpx.Response:
    return await client.get(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite",
        headers={"x-goog-api-key": keys["api_key"]},
    )


async def _unsplash(client: httpx.AsyncClient, keys: dict[str, str]) -> httpx.Response:
    return await client.get(
        "https://api.unsplash.com/stats/total",
        headers={"Authorization": f"Client-ID {keys['api_key']}"},
    )


REQUESTS = {
    "fred": _fred,
    "marketaux": _marketaux,
    "finnhub": _finnhub,
    "opencode_zen": _opencode_zen,
    "google_ai": _google_ai,
    "unsplash": _unsplash,
}


async def run_test(
    provider_id: str,
    keys: dict[str, str],
    transport: httpx.AsyncBaseTransport | None = None,
) -> TestResult:
    try:
        async with httpx.AsyncClient(timeout=20, transport=transport) as client:
            response = await REQUESTS[provider_id](client, keys)
    except httpx.TimeoutException:
        return TestResult(ok=False, message="No answer within 20 seconds. Try again.")
    except httpx.HTTPError, httpx.InvalidURL, ValueError:
        # ValueError covers characters that cannot go in a header, such as a pasted “smart quote”.
        return TestResult(
            ok=False, message="The request could not be sent. Check the key and your internet."
        )

    status = response.status_code
    if status == 200:
        return TestResult(ok=True, message="Connected.")
    if status == 403 and provider_id == "unsplash":  # its way of saying "too many requests"
        return TestResult(ok=False, message="Request limit reached. Try again later.")
    # FRED and Google can report a bad key as 400, not 401.
    if status in (401, 403) or (provider_id in ("fred", "google_ai") and status == 400):
        return REJECTED
    if status in (402, 429):
        return TestResult(ok=False, message="Request limit reached. Try again later.")
    return TestResult(ok=False, message=f"The provider answered with an error (HTTP {status}).")
