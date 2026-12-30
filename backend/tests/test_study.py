from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest

from macro_terminal import index_members, official, study
from macro_terminal.candles import Candle
from macro_terminal.index_members import ListUnreadable, Spell
from macro_terminal.jobs import JobFailed
from macro_terminal.study import Study, same_company
from macro_terminal.study_home import SOURCES
from macro_terminal.study_markets import AMERICA, next_ready
from macro_terminal.yahoo import DailyBar, DailyBars, YahooRefused, YahooUnavailable, parse_daily

MEMBERS = """Text {| class="wikitable"
|}
{| class="wikitable sortable" id="constituents"
|-
! Ticker !! Company
|-
| {{NASDAQ link|AAPL}} || [[Apple Inc.|Apple]] || US03
|-
| ANT || [[Anthropic]] || US0
|-
| BKNG || [[Booking Holdings]]<ref name="x">{{Cite web |title=a | url=b}}</ref> || US1
|}
"""
CHANGES = """{| class="wikitable"
! rowspan="2" |Date
! colspan="2" |Added
|-
!Ticker
!Security
|-
|December 21, 2026
|ANT
|[[Anthropic]]
|ODFL
|[[Old Dominion Freight Line, Inc.|Old Dominion]]
|Quarterly. <ref name="n">{{Cite web |title=T {{!}} N |url=u}}</ref>
|-
|September 14, 2026
|
|
|KHC
|[[Kraft Heinz]]
|Moved to the NYSE.
|-
|October 29, 2009
|PCLN
|[[Priceline.com]]
|JAVA
|[[Sun Microsystems]]
|Taken over.
|}
"""


@pytest.fixture
def small(monkeypatch):
    """An index of three shares or so."""
    monkeypatch.setattr(index_members, "SIZES", range(2, 5))


def test_members_of_any_day_are_known(small):
    today = index_members.members(MEMBERS)
    assert today == {"AAPL": "Apple", "ANT": "Anthropic", "BKNG": "Booking Holdings"}
    changes = index_members.changes(CHANGES)
    assert [c.day.year for c in changes] == [2026, 2026, 2009]
    assert changes[1].joined is None, "a share can leave without a new one"
    assert set(index_members.spells(today, changes)) == {
        Spell("ANT", "Anthropic", date(2026, 12, 21), None),
        Spell("ODFL", "Old Dominion", None, date(2026, 12, 21)),
        Spell("KHC", "Kraft Heinz", None, date(2026, 9, 14)),
        Spell("BKNG", "Booking Holdings", date(2009, 10, 29), None),  # under its old ticker
        Spell("JAVA", "Sun Microsystems", None, date(2009, 10, 29)),
        Spell("AAPL", "Apple", None, None),
    }


def test_a_page_that_changed_its_form_is_refused(small, monkeypatch):
    for page in ("", MEMBERS.replace("constituents", "x")):
        with pytest.raises(ListUnreadable):
            index_members.members(page)
    with pytest.raises(ListUnreadable):
        index_members.changes("nothing here")
    monkeypatch.setattr(index_members, "SIZES", range(98, 110))
    with pytest.raises(ListUnreadable, match="3 shares"):
        index_members.members(MEMBERS)


@pytest.mark.parametrize(
    ("ours", "theirs", "same"),
    [
        ("Honeywell", "Honeywell International Inc.", True),
        ("Randgold Resources", "Barrick Gold Corporation", False),
        ("Altera", "Altair Engineering Inc.", False),
        ("Fox Corporation", "Fox Corporation", True),
        ("The Holding Company", "Another Holding Company", False),
        ("Apple", "", False),
        ("Randgold Resources", "Gold.com, Inc.", False),
        ("Life Technologies", "Ethos Technologies Inc.", False),
        ("Flextronics", "Flex Ltd.", True),
        ("Supermicro", "Super Micro Computer, Inc.", True),
        ("Ilumina", "Illumina, Inc.", True),
    ],
)
def test_an_old_ticker_can_belong_to_another_company(ours, theirs, same):
    assert same_company(ours, theirs) is same


def test_prices_are_read_after_each_market_closes():
    friday = datetime(2026, 12, 25, 22, 30, tzinfo=UTC)
    after = Study(None, None, None).after
    tokyo = datetime(2026, 12, 28, 6, 30, tzinfo=UTC)
    assert after(friday) == next_ready(friday)
    assert after(friday) < tokyo + timedelta(minutes=1), "Sydney and Tokyo are first on Monday"
    assert after(datetime(2026, 12, 28, 19, tzinfo=UTC)) == friday + timedelta(days=3)


def chart(days, *, end, events=None, name="Apple Inc."):
    """`days` are New York days with their close. Each opens at 9:30."""
    times = [int(datetime(*d, 14, 30, tzinfo=UTC).timestamp()) for d, _ in days]
    prices = [close for _, close in days]
    return {
        "meta": {
            "exchangeTimezoneName": "America/New_York",
            "longName": name,
            "currentTradingPeriod": {"regular": {"end": end.timestamp()}},
        },
        "timestamp": times,
        "indicators": {
            "quote": [{k: prices for k in ("open", "high", "low", "close")} | {"volume": prices}]
        },
        "events": events or {},
    }


def test_only_days_that_are_over_are_kept():
    days = [((2026, 12, 22), 10.0), ((2026, 12, 23), None), ((2026, 12, 24), 12.0)]
    end = datetime(2026, 12, 24, 21, tzinfo=UTC)
    paid = {"dividends": {"1": {"date": int(end.timestamp()), "amount": 0.25}}}
    during = parse_daily(chart(days, end=end, events=paid), end - timedelta(hours=3))
    assert [b.day.day for b in during.bars] == [22], "without prices and not over are both left out"
    after = parse_daily(chart(days, end=end, events=paid), end + timedelta(hours=1))
    assert [(b.day.day, b.dividend) for b in after.bars] == [(22, None), (24, 0.25)]
    assert not after.split
    assert parse_daily(chart(days, end=end, events={"splits": {"1": {}}}), end).split


NOW = datetime.now(UTC)
LAST = AMERICA.last_ready(NOW).date()


def bars(*closes, dividend=None):
    """One for each of the last days, the newest at the end."""
    return [
        DailyBar(LAST - timedelta(days=n), c, c + 1, c - 1, c, 1000.0, dividend)
        for n, c in reversed(list(enumerate(reversed(closes))))
    ]


class FakeYahoo:
    def __init__(self):
        self.answers = {
            "AAPL": DailyBars("Apple Inc.", bars(100, 101, 102), split=False),
            "GOLD": DailyBars("Barrick Gold", bars(20, 21), split=False),
        }
        self.asked = []
        self.fails: Exception | None = None

    async def daily(self, symbol, start):
        if self.fails:
            raise self.fails
        self.asked.append((symbol, start))
        if symbol not in self.answers:
            raise YahooRefused(symbol)
        found = self.answers[symbol]
        return found._replace(bars=[b for b in found.bars if b.day >= start])


class FakePrices:
    def __init__(self, *symbols):
        self.offered = [SimpleNamespace(symbol=s) for s in symbols]
        self.asked = []

    async def days(self, symbol, count):
        self.asked.append(symbol)
        return [(b.day, Candle(NOW, b.open, b.high, b.low, b.close, 5, None)) for b in bars(50, 51)]


@pytest.fixture
def world(database, monkeypatch):
    spells = [
        Spell("AAPL", "Apple", None, None),
        Spell("GOLD", "Randgold Resources", date(2011, 12, 19), date(2013, 11, 18)),
    ]

    async def read(_client):
        if isinstance(spells[0], Exception):
            raise spells[0]
        return list(spells)

    monkeypatch.setattr(study.index_members, "read", read)
    monkeypatch.setattr(study, "PAUSE", 0)
    monkeypatch.setattr(study, "INDICES", (("USTEC", "^NDX", "Nasdaq 100"),))
    monkeypatch.setattr(study, "FACTORS", ())
    monkeypatch.setattr(study, "SOURCES", {})
    monkeypatch.setattr(study, "MIN_DAYS", 2)
    yahoo, prices = FakeYahoo(), FakePrices("AAPL.NAS-24", "AAPL.NAS", "USTEC")
    yahoo.answers["^NDX"] = DailyBars("NASDAQ 100", bars(50, 51), split=False)
    job = Study(database, yahoo, prices)
    return SimpleNamespace(db=database.pool, job=job, yahoo=yahoo, prices=prices, spells=spells)


async def saved(db, symbol, source="yahoo"):
    rows = await db.fetch(
        "SELECT p.close FROM study_prices p JOIN study_series s ON s.id = p.series_id"
        " WHERE s.symbol = $1 AND p.source = $2 ORDER BY p.day",
        symbol,
        source,
    )
    return [r[0] for r in rows]


async def test_all_years_once_and_then_only_the_new_days(world):
    before = await world.db.fetchval("SELECT count(*) FROM instruments")
    called = []
    world.job.then = lambda: called.append(len(world.prices.asked))
    message = (await world.job.work())["message"]
    assert called == [0], "the predictions do not wait for the broker"
    assert "2 price series are up to date, 1 have no prices" in message
    assert "other prices than Yahoo for AAPL" in message, "50 there and 100 here"
    assert await saved(world.db, "AAPL") == [100, 101, 102]
    assert await saved(world.db, "AAPL", "icmarkets") == [50, 51]
    assert await saved(world.db, "GOLD") == [], "these are the prices of another company"
    assert "Barrick" in await world.db.fetchval(
        "SELECT problem FROM study_series WHERE symbol = 'GOLD' AND kind = 'share'"
    )
    assert sorted(world.prices.asked) == ["AAPL.NAS", "USTEC"], "the market with more history"
    assert await world.db.fetchval("SELECT count(*) FROM instruments") == before

    # The same evening there is nothing to do.
    world.yahoo.asked.clear()
    world.prices.asked.clear()
    await world.job.work()
    assert not world.yahoo.asked
    assert not world.prices.asked

    # The next day only those of today are asked, and only for the last days.
    await world.db.execute("UPDATE study_series SET yahoo_at = yahoo_at - interval '5 days'")
    world.yahoo.answers["AAPL"] = DailyBars("Apple Inc.", bars(101, 102, 103), split=False)
    await world.job.work()
    assert dict(world.yahoo.asked) == {s: LAST - study.OVERLAP for s in ("AAPL", "^NDX")}, (
        "the one that left is not asked again"
    )


async def test_a_company_with_a_new_name_and_ticker_is_found(world):
    world.spells.append(Spell("RIMM", "Research in Motion", None, date(2013, 12, 23)))
    world.yahoo.answers["BB"] = DailyBars("BlackBerry Limited", bars(7, 8), split=False)
    await world.job.work()
    assert await saved(world.db, "RIMM") == [7, 8]


@pytest.mark.parametrize("told", [True, False])
async def test_after_a_split_all_years_are_loaded_again(world, told):
    """Yahoo tells of a split, and if it does not, the old days have other prices."""
    await world.job.work()
    await world.db.execute("UPDATE study_series SET yahoo_at = yahoo_at - interval '5 days'")
    world.yahoo.asked.clear()
    world.yahoo.answers["AAPL"] = DailyBars("Apple Inc.", bars(50, 50.5, 51), split=told)
    await world.job.work()
    assert [s for s in world.yahoo.asked if s[0] == "AAPL"][-1] == ("AAPL", study.BEGINNING)
    assert await saved(world.db, "AAPL") == [50, 50.5, 51]


async def test_members_change_by_themselves(world):
    await world.job.work()
    world.spells[0] = Spell("AAPL", "Apple", None, LAST)
    world.spells.append(Spell("GM", "General Motors", LAST, None))
    world.yahoo.answers["GM"] = DailyBars("General Motors Company", bars(1, 2), split=False)
    assert "GM" not in (await world.job.work())["message"], "the list is read once a week"
    await world.db.execute("UPDATE task_runs SET last_ok = last_ok - interval '8 days'")
    message = (await world.job.work())["message"]
    assert "GM joined and AAPL left" in message
    assert await saved(world.db, "GM") == [1, 2]
    assert await saved(world.db, "AAPL") == [100, 101, 102], "its prices stay"

    # A list that cannot be read changes nothing.
    await world.db.execute("UPDATE task_runs SET last_ok = last_ok - interval '8 days'")
    world.spells[0] = ListUnreadable("It is wrong.")
    assert "was not read" in (await world.job.work())["message"]
    assert await world.db.fetchval("SELECT count(*) FROM index_members WHERE gone IS NULL") == 1


async def test_it_goes_on_where_yahoo_stopped_it(world):
    world.yahoo.fails = YahooUnavailable("Yahoo asks us to wait: too many requests.", limited=True)
    with pytest.raises(JobFailed, match="asks us to wait"):
        await world.job.work()
    world.yahoo.fails = None
    await world.job.work()
    assert await saved(world.db, "AAPL") == [100, 101, 102]


async def test_without_the_broker_the_rest_is_done(world):
    world.prices.offered = []
    assert "IC Markets is not connected" in (await world.job.work())["message"]
    assert await saved(world.db, "AAPL") == [100, 101, 102]


async def test_what_moves_an_index_at_home(world, monkeypatch):
    """From Yahoo and from those who publish it. One that is silent stops nothing."""
    chosen = {s: SOURCES[s] for s in ("^STOXX", "GB10Y", "GB5Y", "V1X")}
    monkeypatch.setattr(study, "SOURCES", chosen)
    world.yahoo.answers["^STOXX"] = DailyBars("STOXX 600", bars(600, 601), split=False)
    asked, silent = [], {"stoxx"}

    async def read(_client, origin, code, since):
        asked.append((code, since))
        if origin in silent:
            raise official.OfficialUnavailable("STOXX does not answer.")
        return [(LAST - timedelta(days=1), 4.5), (LAST, 4.6)]

    monkeypatch.setattr(study.official, "read", read)
    message = (await world.job.work())["message"]
    assert "STOXX does not answer" in message and "price series are up to date" in message
    assert await saved(world.db, "^STOXX") == [600, 601]
    assert await saved(world.db, "GB10Y", "official") == [4.5, 4.6]
    assert await world.db.fetchval("SELECT yahoo_at FROM study_series WHERE symbol = 'V1X'") is None
    assert {c for c, _ in asked} == {"GBGVB10Y", "GBGVB5Y", "h_v1x"}

    assert world.job.after(NOW) == NOW + timedelta(minutes=30), "V1X was never read"
    # Soon after, only the silent one is asked again. Later all of them, for the last days.
    asked.clear()
    silent.clear()
    await world.job.work()
    assert asked == [("h_v1x", study.BEGINNING)]
    assert world.job.after(NOW) == next_ready(NOW)
    await world.db.execute("UPDATE study_series SET yahoo_at = yahoo_at - interval '4 hours'")
    asked.clear()
    await world.job.work()
    assert {since for _, since in asked} == {LAST - study.OVERLAP}


async def test_new_series_are_read_at_the_start_and_not_after_the_next_close(world, monkeypatch):
    """A new version of the app can look at more. On a Saturday the next close is far away."""
    monkeypatch.setattr(study, "SOURCES", {"GB10Y": SOURCES["GB10Y"]})
    soon = NOW + timedelta(seconds=45)
    await world.job._restore()
    assert world.job._due(soon) == soon, "the first time"
    await world.db.execute("INSERT INTO task_runs (task, last_ok) VALUES ('study', $1)", NOW)
    await world.job._restore()
    assert world.job._due(soon) == soon, "GB10Y was never read"
    await world.db.execute(
        "INSERT INTO study_series (symbol, yahoo_symbol, name, kind, origin, yahoo_at)"
        " VALUES ('GB10Y', 'x', 'x', 'home', 'riksbank', $1)",
        NOW,
    )
    await world.job._restore()
    assert world.job._due(soon) == max(soon, next_ready(NOW))
