import httpx
import pytest
from fastapi import FastAPI

from macro_terminal import credentials, start_screen
from macro_terminal.photos import Photos
from macro_terminal.sayings import Sayings

KEY = "SECRET-ACCESS-KEY"
DOWNLOAD = "https://api.unsplash.com/photos/Ab-1_c/download?ixid=M3wxMj%3D"


def answer(**changes):
    data = {
        "urls": {"raw": "https://images.unsplash.com/photo-1?ixid=abc&ixlib=rb-4.0.3"},
        "links": {"download_location": DOWNLOAD},
        "user": {"name": "Ann Example", "links": {"html": "https://unsplash.com/@ann"}},
    }
    return data | changes


class Server:
    """Stands for Unsplash and keeps what was asked."""

    def __init__(self, status: int = 200, data: dict | None = None) -> None:
        self.status, self.data, self.asked = status, data or answer(), []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request)
        return httpx.Response(self.status, json=self.data)


def photos(server) -> Photos:
    return Photos(httpx.MockTransport(server))


@pytest.fixture
def saved_key(memory_keyring):
    credentials.write(credentials.PROVIDERS["unsplash"], {"api_key": KEY})


async def test_without_a_key_nothing_is_asked():
    server = Server()
    assert (await photos(server).new()).model_dump() == {"key": False, "photo": None, "message": ""}
    assert server.asked == []


async def test_gives_the_picture_its_photographer_and_keeps_the_ixid(saved_key):
    server = Server()
    source = photos(server)
    found = (await source.new()).photo
    assert found.url.startswith("https://images.unsplash.com/photo-1?ixid=abc")
    assert "w=1920" in found.url
    assert found.author == "Ann Example"
    assert found.author_url == (
        "https://unsplash.com/@ann?utm_source=macro_terminal&utm_medium=referral"
    )
    [asked] = server.asked
    assert asked.headers["Authorization"] == f"Client-ID {KEY}"
    assert KEY not in str(asked.url)
    assert asked.url.params["orientation"] == "landscape"
    assert asked.url.params["content_filter"] == "high"
    # Asked again at once: the same photo, and no second request.
    assert (await source.new()).photo == found
    assert len(server.asked) == 1


async def test_a_removed_key_takes_the_kept_photo_away(saved_key):
    source = photos(Server())
    await source.new()
    credentials.delete(credentials.PROVIDERS["unsplash"])
    assert (await source.new()).model_dump() == {"key": False, "photo": None, "message": ""}


@pytest.mark.parametrize(
    "server",
    [
        Server(status=401, data={"errors": [f"OAuth error {KEY}"]}),
        Server(status=403),
        Server(data={"urls": {}}),
        Server(data=answer(urls={"raw": "https://evil.example/photo.jpg"})),
        Server(data=answer(links={"download_location": "https://evil.example/download"})),
    ],
)
async def test_a_bad_answer_gives_no_photo_and_no_key(saved_key, server):
    result = await photos(server).new()
    assert result.key
    assert result.photo is None
    assert result.message
    assert KEY not in result.message


async def test_no_internet_gives_no_photo(saved_key):
    def fail(request):
        raise httpx.ConnectError("no network")

    assert (await photos(fail).new()).photo is None


async def test_tells_unsplash_that_the_photo_is_shown(saved_key):
    server = Server()
    assert await photos(server).used(DOWNLOAD)
    assert str(server.asked[0].url) == DOWNLOAD


@pytest.mark.parametrize(
    "address",
    [
        "https://evil.example/photos/a/download",
        "https://api.unsplash.com.evil.example/photos/a/download",
        "https://api.unsplash.com/photos/../me/download",
        "https://api.unsplash.com/me",
        "http://api.unsplash.com/photos/a/download",
    ],
)
async def test_the_key_goes_to_no_other_address(saved_key, address):
    server = Server()
    assert not await photos(server).used(address)
    assert server.asked == []


async def test_routes(saved_key):
    app = FastAPI()
    quotes = Sayings(
        httpx.MockTransport(lambda _: httpx.Response(429)),
        pause=0,
    )
    start_screen.add_routes(app, photos(Server()), quotes)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://api") as c:
        assert (await c.get("/start/photo")).json()["photo"]["author"] == "Ann Example"
        assert (await c.post("/start/photo/used", json={"download": DOWNLOAD})).json() is True
        assert (await c.get("/start/sayings")).json() == []
