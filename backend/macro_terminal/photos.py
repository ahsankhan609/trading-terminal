"""A photo behind the start screen, from Unsplash, with the user's own free key.

What Unsplash asks of an app that shows its photos (help.unsplash.com, "API guidelines"):
the picture is loaded from the address that the API gives, with its `ixid`; the photographer and
Unsplash are named with a link; and when a photo is used, its `download_location` is called once.
A new key allows 50 requests an hour. The key is sent only to api.unsplash.com, and a provider's
error text is never passed on.
"""

import asyncio
import logging
import random
import re
import time
from urllib.parse import urlencode

import httpx
from pydantic import BaseModel

from . import credentials

log = logging.getLogger(__name__)

API = "https://api.unsplash.com"
THEMES = (
    "stock exchange",
    "trading floor",
    "gold bars",
    "oil refinery",
    "oil pumpjack",
    "cargo ship",
    "container port",
    "city skyline at dusk",
    "central bank building",
)
SHOWN = {"w": 1920, "q": 70, "fm": "jpg", "fit": "max"}  # how large the picture is asked for
REFERRAL = "utm_source=macro_terminal&utm_medium=referral"
# The only address that the key is sent to when a photo is used.
DOWNLOAD = re.compile(r"https://api\.unsplash\.com/photos/[\w-]+/download(\?[\w=&.%-]*)?", re.A)
APART_SECONDS = 600  # between two new photos, so that restarts do not use up the hour


class Photo(BaseModel):
    url: str  # of the picture, on images.unsplash.com
    author: str
    author_url: str
    download: str  # to be called when the photo is shown


class Answer(BaseModel):
    key: bool  # whether one is saved
    photo: Photo | None = None
    message: str = ""


def _photo(data: dict) -> Photo:
    """What the answer says, when every address is where it should be."""
    raw, page = data["urls"]["raw"], data["user"]["links"]["html"]
    download = data["links"]["download_location"]
    if not (
        raw.startswith("https://images.unsplash.com/")
        and page.startswith("https://unsplash.com/")
        and DOWNLOAD.fullmatch(download)
    ):
        raise ValueError("an address of another site")
    return Photo(
        url=f"{raw}{'&' if '?' in raw else '?'}{urlencode(SHOWN)}",
        author=str(data["user"]["name"])[:80],
        author_url=f"{page}?{REFERRAL}",
        download=download,
    )


class Photos:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport
        self._lock = asyncio.Lock()
        self._photo: Photo | None = None
        self._asked_at = 0.0

    async def _keys(self) -> dict[str, str] | None:
        return await asyncio.to_thread(credentials.read, credentials.PROVIDERS["unsplash"])

    async def _get(self, url: str, params: dict | None = None) -> httpx.Response | None:
        if (keys := await self._keys()) is None:
            return None
        async with httpx.AsyncClient(timeout=15, transport=self._transport) as client:
            return await client.get(
                url,
                params=params,
                headers={
                    "Authorization": f"Client-ID {keys['api_key']}",
                    "Accept-Version": "v1",
                },
            )

    async def new(self) -> Answer:
        """A photo of one of the themes. The same one when it was asked a short time ago."""
        async with self._lock:
            if self._photo and time.monotonic() - self._asked_at < APART_SECONDS:
                there = await self._keys() is not None  # it may have been removed meanwhile
                return Answer(key=there, photo=self._photo if there else None)
            params = {
                "query": random.choice(THEMES),  # noqa: S311
                "orientation": "landscape",
                "content_filter": "high",
            }
            try:
                response = await self._get(f"{API}/photos/random", params)
                if response is None:
                    self._photo = None
                    return Answer(key=False)
                if response.status_code != 200:
                    log.info("Unsplash answered HTTP %s", response.status_code)
                    return Answer(key=True, message="Unsplash did not give a photo.")
                self._photo, self._asked_at = _photo(response.json()), time.monotonic()
            except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
                log.info("Unsplash did not give a photo (%s)", type(exc).__name__)
                return Answer(key=True, message="Unsplash did not give a photo.")
            return Answer(key=True, photo=self._photo)

    async def used(self, download: str) -> bool:
        """Tells Unsplash that this photo is shown. Only an address of its own API is called."""
        if not DOWNLOAD.fullmatch(download):
            return False
        try:
            response = await self._get(download)
        except httpx.HTTPError, ValueError:
            return False
        return response is not None and response.status_code == 200
