import pytest
from httpx import ASGITransport, AsyncClient

from macro_terminal.api import create_app
from tests.conftest import TOKEN


@pytest.fixture
async def browser(offline_config, tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app-1a2b.js").write_text("1")
    (tmp_path / "index.html").write_text("<html><head></head><body></body></html>")
    app = create_app(offline_config.model_copy(update={"pages": tmp_path}))
    async with AsyncClient(transport=ASGITransport(app), base_url="http://localhost:8420") as it:
        yield it


async def test_the_page_carries_the_token_and_the_api_still_needs_it(browser):
    first = await browser.get("/?charts")
    assert f'<meta name="mt-token" content="{TOKEN}">' in first.text
    assert first.headers["cache-control"] == "no-store"
    assert "frame-ancestors 'none'" in first.headers["content-security-policy"]
    script = await browser.get("/assets/app-1a2b.js")
    assert (script.status_code, "immutable" in script.headers["cache-control"]) == (200, True)
    assert (await browser.get("/api/health")).status_code == 401
    assert (await browser.get("/api/health", headers={"X-MT-Token": TOKEN})).status_code == 200


@pytest.mark.parametrize(
    "path",
    [
        "/chart/GOLD",
        "/charts/NVDA.NAS",
        "/instrument/SPCX.NAS-24?broker",
        "/news/12",
        "/macro/figures/cpi",
        "/sentiment",
        "/signals/12",
        "/signals/orb",
        "/paper/1",
    ],
)
async def test_each_screen_has_an_address(browser, path):
    answer = await browser.get(path)
    assert (answer.status_code, "mt-token" in answer.text) == (200, True)


async def test_another_name_for_this_laptop_gets_no_token(browser):
    answer = await browser.get("/", headers={"Host": "evil.example"})
    assert answer.status_code == 421
    assert TOKEN not in answer.text


@pytest.mark.parametrize("path", ["/assets/../index.html", "/assets/%2e%2e/%2e%2e/.env", "/.env"])
async def test_nothing_else_is_served(browser, path):
    assert (await browser.get(path)).status_code in (404, 401)
