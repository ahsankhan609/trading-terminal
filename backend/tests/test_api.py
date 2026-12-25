import httpx
import pytest
from conftest import TOKEN

from macro_terminal.api import create_app
from macro_terminal.credentials import API_KEY, PROVIDERS, Field, Provider

AUTH = {"X-MT-Token": TOKEN}


@pytest.fixture
async def client(offline_config):
    transport = httpx.ASGITransport(create_app(offline_config))
    async with httpx.AsyncClient(transport=transport, base_url="http://api") as c:
        yield c


@pytest.mark.parametrize("headers", [{}, {"X-MT-Token": "wrong"}, {"X-MT-Token": "é"}])
@pytest.mark.parametrize("path", ["/health", "/credentials", "/settings", "/instruments"])
async def test_every_route_needs_the_token(client, path, headers):
    headers = {k: v.encode() for k, v in headers.items()}
    assert (await client.get(path, headers=headers)).status_code == 401


async def test_only_the_app_origins_pass_cors(client):
    for origin, allowed in {"http://tauri.localhost": True, "https://evil.example": False}.items():
        r = await client.get("/health", headers=AUTH | {"Origin": origin})
        assert ("access-control-allow-origin" in r.headers) is allowed


async def test_database_down_gives_503_with_a_readable_reason(client):
    r = await client.get("/instruments", headers=AUTH)
    assert r.status_code == 503
    assert r.json()["detail"]


async def test_credentials_are_stored_but_never_returned(client, memory_keyring):
    r = await client.put("/credentials/fred", headers=AUTH, json={"api_key": " my-secret "})
    assert r.json()["configured"] is True
    assert "my-secret" not in r.text
    assert memory_keyring.values == {("MacroTerminal:fred.api_key", "api_key"): "my-secret"}

    listing = await client.get("/credentials", headers=AUTH)
    assert "my-secret" not in listing.text

    r = await client.delete("/credentials/fred", headers=AUTH)
    assert r.json()["configured"] is False
    assert memory_keyring.values == {}


async def test_first_save_needs_every_field_then_blank_keeps_the_old_value(
    client, memory_keyring, monkeypatch
):
    fields = (API_KEY, Field("password", "Password"))
    monkeypatch.setitem(PROVIDERS, "two", Provider("two", "Two", "", "", fields))
    url = "/credentials/two"
    assert (await client.put(url, headers=AUTH, json={"api_key": "k"})).status_code == 422
    assert memory_keyring.values == {}

    full = {"api_key": "k", "password": "p"}
    assert (await client.put(url, headers=AUTH, json=full)).status_code == 200
    r = await client.put(url, headers=AUTH, json={"api_key": "k2", "password": ""})
    assert r.status_code == 200
    assert memory_keyring.values["MacroTerminal:two.api_key", "api_key"] == "k2"
    assert memory_keyring.values["MacroTerminal:two.password", "password"] == "p"


async def test_x_is_a_disabled_placeholder(client):
    r = await client.put("/credentials/x", headers=AUTH, json={"api_key": "k"})
    assert r.status_code == 404


async def test_testing_without_a_saved_key(client):
    assert (await client.post("/credentials/fred/test", headers=AUTH)).status_code == 409


async def test_the_broker_login_is_checked_and_never_sent_back(client):
    url = "/credentials/icmarkets"
    values = {"login": "12 34", "password": "investor-secret", "server": "B-Live"}
    assert (await client.put(url, headers=AUTH, json=values)).status_code == 422
    r = await client.put(url, headers=AUTH, json=values | {"login": " 987654 "})
    assert r.json()["configured"]
    everything = r.text + (await client.get("/credentials", headers=AUTH)).text
    assert "987654" not in everything
    assert "investor-secret" not in everything
    r = await client.put(url, headers=AUTH, json={"login": "x1"})
    assert r.status_code == 422


async def test_the_checklist_answers_while_the_database_is_down(client):
    r = await client.get("/startup", headers=AUTH)
    assert r.status_code == 200
    steps = {s["id"]: s for s in r.json()}
    assert steps["database"]["state"] != "ok"
    assert (await client.post("/startup/retry", headers=AUTH)).status_code == 200


async def test_the_task_routes(client):
    assert (await client.get("/tasks", headers=AUTH)).json() == []  # nothing was looked at yet
    assert (await client.post("/tasks/notices", headers=AUTH)).json() == []
    assert (await client.post("/tasks/unknown/run", headers=AUTH)).status_code == 404
    # Whether a task is paused is kept in the database, which is down here.
    r = await client.put("/tasks/news/paused", headers=AUTH, json=True)
    assert r.status_code == 503


async def test_the_clouds_are_found_without_signing_in(client):
    clouds = (await client.get("/clouds", headers=AUTH)).json()
    assert [c["id"] for c in clouds] == ["google", "onedrive", "dropbox"]
