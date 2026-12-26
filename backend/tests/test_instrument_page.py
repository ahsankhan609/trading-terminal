"""The card and the small page of an instrument. MetaTrader 5 and Finnhub are never asked."""

import sys
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest

from macro_terminal import credentials, instrument_page, mt5, news
from macro_terminal.candles import ICMARKETS_CLOCK, utc_to_server
from macro_terminal.instrument_page import Unknown, card, company, page
from macro_terminal.mt5 import Mt5Link
from macro_terminal.news_sources import Item
from macro_terminal.prices import Broker, Offered, Prices, Quote
from macro_terminal.yahoo import Yahoo

NOW = datetime.now(UTC)
WORKER = """
import json, sys
asked = []
for line in sys.stdin:
    name, *arguments = json.loads(line)
    asked.append(name)
    day = [[NOW - n * 86400, 10.0, 12.0 + n, 9.0 - n / 100, 11.0, 500, None] for n in (2, 1, 0)]
    answer = {
        "connect": {"ok": True, "message": "Connected."},
        "look": [NOW, 11.0, 11.1, 10.0, True],
        "candles_before": day if "1d" in arguments else [[NOW - 60, 10, 12, 9, 11, 5, None]],
        "forget": arguments[0] if arguments else [],
    }[name]
    if name == "forget":
        open(sys.argv[1], "w").write(" ".join(asked + answer))
    print(json.dumps({"result": answer}), flush=True)
"""
TESLA = Offered(
    symbol="TSLA.NAS", label="TSLA.NAS", source="icmarkets", name="Tesla Inc CFD",
    asset_class="stock", price_decimals=2,
)  # fmt: skip


@pytest.fixture
async def prices(database, tmp_path, monkeypatch):
    monkeypatch.setattr(mt5, "is_running", lambda _: True)
    terminal, script = tmp_path / "terminal64.exe", tmp_path / "worker.py"
    terminal.touch()
    script.write_text(WORKER.replace("NOW", str(utc_to_server(NOW, ICMARKETS_CLOCK))))
    link = Mt5Link(terminal, [sys.executable, str(script), str(tmp_path / "log.txt")])
    service = Prices(
        database, [Broker("icmarkets", "IC Markets", ICMARKETS_CLOCK, link, None)], Yahoo()
    )
    service._offered = [TESLA]
    yield service
    await service._main.stop()
    await service._yahoo.close()


async def test_an_instrument_outside_the_watchlist(database, prices, tmp_path):
    found = await card(database.pool, prices, "TSLA.NAS", watched=False)
    assert (found.price, found.points, found.percent) == (11.0, 1.0, 10.0)
    assert (found.open, found.volume) == (10.0, 500)
    assert (found.year_low, found.year_high) == (8.98, 14.0)
    assert (found.offered_as, found.watched) == ("TSLA.NAS", False)
    assert abs(found.time - NOW) < timedelta(seconds=2)
    assert await database.pool.fetchval("SELECT count(*) FROM candles") == 0, "nothing is stored"
    whole = await page(database.pool, prices, "TSLA.NAS", watched=False)
    assert len(whole.days) == 3
    assert len(whole.moods) == instrument_page.PAGE_DAYS

    await prices.stop_looking()
    assert not prices._main.look_link.connected
    asked = (tmp_path / "log.txt").read_text().split()
    assert asked.count("look") == 1, "the second question came too soon after it"
    assert asked[-2:] == ["forget", "TSLA.NAS"], "MT5's list is as it was before"
    with pytest.raises(Unknown):
        await card(database.pool, prices, "NOPE", watched=False)


async def test_days_of_any_instrument_for_the_models(prices, tmp_path):
    days = await prices.days("TSLA.NAS", 120)
    today = datetime.fromtimestamp(utc_to_server(NOW, ICMARKETS_CLOCK), UTC).date()
    assert [d for d, _ in days] == [today - timedelta(days=n) for n in (2, 1, 0)]
    assert days[0][1].close == 11.0
    assert (tmp_path / "log.txt").read_text().split()[-2:] == ["forget", "TSLA.NAS"]


async def test_an_instrument_of_the_watchlist(database, prices):
    db = database.pool
    gold = await db.fetchval("SELECT id FROM instruments WHERE symbol = 'GOLD'")
    midnight = NOW.replace(hour=0, minute=0, second=0, microsecond=0)
    await db.executemany(
        "INSERT INTO candles (instrument_id, timeframe, source, ts, bid_open, bid_high, bid_low,"
        " bid_close, volume) VALUES ($1, '1d', 'icmarkets', $2, 1, 5, 0.5, 2, 7)",
        [(gold, midnight - timedelta(days=n)) for n in range(3)],
    )
    prices._order = ["GOLD"]
    prices._quotes["GOLD"] = Quote(
        symbol="GOLD", source="icmarkets", bid=110.0, ask=111.0, change_pct=10.0, time=NOW
    )
    collector = news.News(database, ())
    await collector.store(
        "fxstreet",
        [Item(t, f"https://a.com/{t}", NOW, "A") for t in ("Gold rises", "Gold falls")],
    )
    await db.execute(
        "UPDATE news_instruments SET sentiment = CASE WHEN news_id ="
        " (SELECT id FROM news WHERE title = 'Gold rises') THEN 0.9 ELSE -0.3 END"
    )
    found = await card(db, prices, "GOLD", watched=True)
    assert (found.price, found.points) == (110.0, 10.0)
    assert (found.mood, found.news) == (pytest.approx(0.3), 2)
    assert found.next_earnings is None
    whole = await page(db, prices, "GOLD", watched=True)
    assert whole.moods[-1].news == 2
    assert whole.moods[-1].day == NOW.date()
    assert sum(d.news for d in whole.moods) == 2
    assert await company(db, prices, "GOLD", watched=True) is None, "gold is not a company"
    with pytest.raises(Unknown):
        await card(db, prices, "TSLA.NAS", watched=True)


async def test_the_figures_of_a_company_are_asked_once(database, prices, monkeypatch):
    monkeypatch.setattr(credentials, "read", lambda _p: {"api_key": "secret-key"})
    monkeypatch.setattr(instrument_page, "_kept", {})
    soon = str(date.today() + timedelta(days=9))
    asked = []

    def finnhub(request):
        assert "secret-key" not in str(request.url)
        asked.append(request.url.path)
        return httpx.Response(
            200,
            json={
                "metric": {"metric": {"peTTM": 40.5}},
                "profile2": {
                    "name": "Tesla Inc",
                    "marketCapitalization": 1500.0,
                },
                "recommendation": [
                    {"buy": 3, "strongBuy": 2, "hold": 4, "sell": 1, "period": "2026-12-01"}
                ],
                "earnings": [{"actual": 0.5, "estimate": 0.4, "quarter": 3, "year": 2026}],
            }.get(
                request.url.path.rsplit("/", 1)[1]
                if "calendar" not in request.url.path
                else "calendar",
                {"earningsCalendar": [{"date": soon, "hour": "amc", "epsEstimate": 0.6}]},
            ),
        )

    transport = httpx.MockTransport(finnhub)
    for _ in range(2):
        found = await company(database.pool, prices, "TSLA.NAS", watched=False, transport=transport)
    assert len(asked) == 5
    assert (found.market_value, found.pe) == (1_500_000_000, 40.5)
    assert (found.buy, found.hold, found.sell) == (5, 4, 1)
    assert found.last_quarter == "Q3 2026"
    assert str(found.next_earnings.day) == soon
    assert found.next_earnings.when == "after the market closes"
