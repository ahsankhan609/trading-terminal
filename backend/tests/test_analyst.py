"""The reports of the analyst: what is calculated for them, and how they are written and asked."""

import asyncio
import json
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest

from macro_terminal import analyst, analyst_facts, macro_report, rates
from macro_terminal.ai_models import LIGHT, PLAN, REPORTS
from macro_terminal.ai_use import USE
from macro_terminal.analyst_facts import Component
from macro_terminal.events import Past


@pytest.mark.parametrize(
    ("bought", "sold", "words"),
    [
        (100, 20, "more bullish, mostly by new buying"),
        (10, -80, "more bullish, mostly because sellers closed their bets (short covering)"),
        (10, 90, "more bearish, mostly by new selling"),
        (-90, -10, "more bearish, mostly because buyers closed their bets (long liquidation)"),
        (50, 50, "as many bought as sold"),
        (0, 0, "nothing changed"),
    ],
)
def test_new_bets_are_told_from_closed_ones(bought, sold, words):
    assert analyst_facts.what_they_did(bought, sold) == words


def test_futures_end_on_the_third_friday_of_a_quarter():
    assert analyst_facts.expiry_near(date(2026, 12, 21)) == date(2026, 12, 18)
    assert analyst_facts.expiry_near(date(2026, 12, 15)) is None
    assert analyst_facts.expiry_near(date(2026, 11, 24)) is None


def test_the_effect_on_the_chances_in_words():
    def moment(day: int, higher: float) -> rates.Moment:
        return rates.Moment(
            day=date(2026, 12, day), lower=0, same=1 - higher, higher=higher, rate=4
        )

    same = analyst_facts.what_it_did([moment(9, 0.761), moment(10, 0.763)])
    assert same.startswith("nothing") and "76 percent" in same
    moved = analyst_facts.what_it_did([moment(9, 0.5), moment(10, 0.76)])
    assert "50 percent at the close of 09 December, and 76 percent" in moved
    assert analyst_facts.what_it_did([moment(9, 0.5)]) == "not known here"


def _weeks(count: int, extremes: set[int]) -> list[tuple[date, float]]:
    """A net position that swings a little, and is far higher in the weeks named."""
    first = date(2015, 1, 6)
    return [
        (first + timedelta(days=7 * n), 1000.0 if n in extremes else float(n % 2))
        for n in range(count)
    ]


def test_what_followed_earlier_extremes():
    starts = range(200, 440, 30)
    nets = _weeks(460, {n + k for n in starts for k in (0, 1)})
    days = [(date(2015, 1, 1) + timedelta(days=n), 100 * 1.001**n) for n in range(3400)]
    times, up, average = analyst_facts.after_extremes(nets, [days], bullish=True)
    assert (times, up) == (len(starts), len(starts))  # two weeks in a row count once
    assert average == pytest.approx((1.001**28 - 1) * 100, abs=0.2)
    assert analyst_facts.after_extremes(nets[:230], [days], bullish=True) is None  # too few


def _report(day: date, funds: float, dealers: float) -> dict:
    return {"report_date": day, "sides": [("managed", funds, 0), ("swap", dealers, 0)]}


@pytest.mark.parametrize("against", [False, True])
def test_whom_the_price_followed(against):
    """The price rises in each second week, when the funds buy and the dealers sell."""
    first, price, reports, points = date(2024, 1, 2), 100.0, [], []
    for n in range(140):
        day = first + timedelta(days=7 * n)
        rises = n % 2 == 0
        price *= 1.01 if rises else 0.99
        points.append((day, price))
        reports.append(_report(day, 100.0 if rises else 50.0, 50.0 if rises else 100.0))
    points += [(points[-1][0] + timedelta(days=7 * n), 100.0 + n) for n in (1, 2, 3)]
    funds, dealers = analyst_facts.habits(reports, [points], against)
    assert (funds.who, dealers.who) == ("managed", "swap")
    followed, opposite = (dealers, funds) if against else (funds, dealers)
    assert followed.same_week == (139, 139) and not followed.same_week_is_luck
    assert opposite.same_week == (0, 139) and not opposite.same_week_is_luck
    words = analyst_facts._habit_words(opposite, "Gold")
    assert words["in_the_same_week"] == "Gold moved against them in 139 of 139 weeks"


def test_no_habits_without_a_price():
    reports = [_report(date(2024, 1, 2) + timedelta(days=7 * n), n % 3, 1) for n in range(140)]
    assert analyst_facts.habits(reports, [], False) == []


def test_the_curve_as_a_table():
    nets = [(date(2025, 12, 23) + timedelta(days=7 * n), float(n)) for n in range(53)]
    prices = [(day, 2.0 + net) for day, net in nets[10:]]
    table = analyst_facts._sampled(nets, [prices], 364, 28)
    assert len(table) == 14
    assert (table[0]["net"], table[0]["price"]) == (0, None)  # no price so long ago
    assert table[-1] == {"day": "22 December 2026", "net": 52, "price": 54.0}


def _past(*results: tuple[float, float | None]) -> list[Past]:
    return [
        Past(
            at=datetime(2026, 1, 1, tzinfo=UTC) + timedelta(days=30 * n),
            actual=actual,
            forecast=forecast,
            text=f"{actual}%",
            forecast_text=None if forecast is None else f"{forecast}%",
        )
        for n, (actual, forecast) in enumerate(results)
    ]


def test_the_course_of_a_monthly_result():
    past = _past(*[(0.2, 0.2)] * 9, (0.4, 0.3), (0.3, 0.4), (-0.1, 0.1))
    facts = analyst_facts.course(past, True)
    assert facts["average_of_the_last_3"] == 0.2
    assert facts["last_3_months_as_a_yearly_rate_percent"] == pytest.approx(2.4)
    assert facts["this_is"] == "the lowest of the last 12 results"
    assert facts["size_of_the_surprise"] == "larger than 11 of the 11 surprises before it"
    assert facts["the_last_results_against_their_forecasts"] == {
        "above": 1,
        "below": 2,
        "equal": 9,
    }
    assert "last_3_months_as_a_yearly_rate_percent" not in analyst_facts.course(past, False)


def test_a_part_of_a_release():
    months = [date(2025 + (n // 12), n % 12 + 1, 1) for n in range(23)]
    points = [(day, 100.0 + n) for n, day in enumerate(months)]
    part = Component("X", "Petrol", "percent", "%")
    fact = analyst_facts.component_fact(part, points, date(2026, 11, 1))
    assert (fact["value"], fact["before_that"]) == (0.8, 0.8)
    assert fact["change_to_a_year_ago_percent"] == pytest.approx(10.9)
    assert analyst_facts.component_fact(part, points, date(2026, 12, 31)) is None  # not there yet


def test_topics():
    known = ("positions", "position/088691", "fed", "figure/DGS10", "event/v277494")
    assert all(analyst.known(t) for t in known)
    wrong = (
        "",
        "gold",
        "figure/",
        "figure/NOPE",
        "event/277494",
        "event/vx",
        "positions/1",
        "position/1",
    )
    assert not any(analyst.known(t) for t in wrong)


FACTS = {
    "today": "Friday, 25 December 2026",
    "markets": [{"market": name, "net": 4.25} for name in ("Gold", "Silver", "Copper")],
}
WORDS = {"urdu": "عدد 4.25 ہے۔", "english": "It is 4.25."}


def _filled(schema: dict) -> object:
    """An answer that fits the schema, as Google would give it."""
    if "enum" in schema:
        return schema["enum"][0]
    if schema["type"] == "string":
        return WORDS["english"]
    if "urdu" in schema.get("properties", {}):
        return WORDS
    if schema["type"] == "array":
        names = schema["items"].get("properties", {}).get("market", {}).get("enum")
        if names:
            return [{**_filled(schema["items"]), "market": name} for name in names]
        return [_filled(schema["items"])]
    return {k: _filled(v) for k, v in schema["properties"].items()}


class Google:
    def __init__(self, status: int = 200) -> None:
        self.asked: list[str] = []
        self.status = status
        self.odd = 0  # so many texts of an answer have a word in Hindi
        self.busy = 0  # so many questions are refused first
        self.limited_after: int | None = None  # so many answers, and then the limit of the day

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request.content.decode())
        if self.busy:
            self.busy -= 1
            return httpx.Response(503, text="secret-key")
        if self.limited_after is not None:
            if self.limited_after == 0:
                return httpx.Response(429, text="quota_exceeded per day, limit: 20 secret-key")
            self.limited_after -= 1
        if self.status != 200:
            return httpx.Response(self.status, text="secret-key")
        schema = _schema_in(json.loads(request.content))
        text = json.dumps(_filled(schema), ensure_ascii=False)
        text = text.replace(WORDS["urdu"], "दर " + WORDS["urdu"], self.odd)
        content = [{"type": "text", "text": text}]
        return httpx.Response(200, json={"steps": [{"type": "model_output", "content": content}]})


def _schema_in(body: object) -> dict | None:
    """The schema of the answer, wherever the request holds it."""
    if isinstance(body, dict):
        if body.get("type") == "object" and "properties" in body:
            return body
        body = list(body.values())
    if isinstance(body, list):
        return next((s for s in map(_schema_in, body) if s), None)
    return None


@pytest.fixture
def google(monkeypatch):
    answers, real = Google(), httpx.AsyncClient
    monkeypatch.setattr(
        analyst.httpx,
        "AsyncClient",
        lambda **_: real(transport=httpx.MockTransport(answers)),
    )

    async def collect(db, topic):
        return FACTS

    async def state(db, topic):
        return state.value

    state.value = "1"

    async def nothing(*_args, **_named):
        pass

    monkeypatch.setattr(macro_report, "LOOK", 0.02)
    monkeypatch.setattr(analyst.unfinished, "remember", nothing)
    monkeypatch.setattr(analyst.unfinished, "forget", nothing)
    monkeypatch.setattr(analyst.analyst_facts, "collect", collect)
    monkeypatch.setattr(analyst.analyst_facts, "state", state)
    answers.state = state
    return answers


async def _finished(work: analyst.Analyst) -> None:
    async with asyncio.timeout(20):
        while work._tasks:
            await asyncio.sleep(0.01)


async def test_a_report_about_all_markets(google):
    work = analyst.Analyst()
    assert (await work.read(None, "positions")).status == "none"
    assert work.start(None, "secret-key", "positions").status == "writing"
    work.start(None, "secret-key", "positions")  # a second click does not write it twice
    await _finished(work)
    shown = await work.read(None, "positions")
    assert (shown.status, shown.error, shown.outdated) == ("ready", "", False)
    assert len(google.asked) == 3  # the report, and the markets in two halves
    assert [v.market for v in shown.report.views] == ["Gold", "Silver", "Copper"]
    assert [s.id for s in shown.report.sections] == list(analyst.POSITIONS.sections)
    assert shown.report.unknown == []
    google.state.value = "2"
    assert (await work.read(None, "positions")).outdated


async def test_a_report_about_one_chart(google, monkeypatch):
    async def collect(db, topic):
        return {"the_chart": {"market": "Gold"}, "net": 4.25}

    monkeypatch.setattr(analyst.analyst_facts, "collect", collect)
    work = analyst.Analyst()
    work.start(None, "secret-key", "position/088691")
    await _finished(work)
    report = (await work.read(None, "position/088691")).report
    assert [v.market for v in report.views] == ["Gold"]
    assert [s.id for s in report.sections] == list(analyst.POSITION.sections)


async def test_questions_about_a_report(google, monkeypatch):
    monkeypatch.setattr(analyst, "MOST_ASKED", 2)
    work = analyst.Analyst()
    assert work.ask("secret-key", "fed", "Why?") is None  # nothing is written yet
    work.start(None, "secret-key", "fed")
    await _finished(work)
    for question in ("First question?", "Second question?"):
        assert work.ask("secret-key", "fed", question)
        await _finished(work)
    shown = await work.read(None, "fed")
    assert [q.answer.english for q in shown.questions] == [WORDS["english"]] * 2
    assert "First question?" in google.asked[-1]  # it knows what was asked before
    assert work.ask("secret-key", "fed", "Third question?") is None


async def test_only_the_newest_reports_are_kept(google, monkeypatch):
    monkeypatch.setattr(analyst, "MOST_KEPT", 2)
    work = analyst.Analyst()
    for topic in ("fed", "figure/DGS10", "figure/DGS2"):
        work.start(None, "secret-key", topic)
        await _finished(work)
    assert (await work.read(None, "fed")).status == "none"
    assert (await work.read(None, "figure/DGS2")).status == "ready"


async def test_a_failed_report_says_why_without_the_key(google):
    google.status = 401
    work = analyst.Analyst()
    for topic in ("positions", "fed"):
        work.start(None, "secret-key", topic)
        await _finished(work)
        shown = await work.read(None, topic)
        assert shown.status == "none"
        assert shown.error and "secret" not in shown.error


async def test_one_odd_word_does_not_cost_the_report(google):
    google.odd = 1
    work = analyst.Analyst()
    work.start(None, "secret-key", "fed")
    await _finished(work)
    assert (await work.read(None, "fed")).status == "ready"
    google.odd = 50
    work.start(None, "secret-key", "fed")
    await _finished(work)
    assert "not in Urdu" in (await work.read(None, "fed")).error


async def _waiting(work: analyst.Analyst, topic: str) -> analyst.Analysis:
    async with asyncio.timeout(20):
        while (shown := await work.read(None, topic)).status != "waiting":
            await asyncio.sleep(0.01)
    return shown


async def test_the_next_strong_model_helps_and_a_small_one_only_when_asked(google):
    google.busy = 1
    work = analyst.Analyst()
    work.start(None, "secret-key", "fed")
    await _finished(work)
    shown = await work.read(None, "fed")
    assert (shown.model, shown.small) == (REPORTS[1], False)
    google.status = 503
    work.start(None, "secret-key", "fed")
    shown = await _waiting(work, "fed")
    assert shown.again_at > datetime.now(UTC)
    google.status, asked = 200, len(google.asked)
    work.start(None, "secret-key", "fed")  # it is on its way already
    await asyncio.sleep(0.1)
    assert len(google.asked) == asked  # nothing before the time
    work.start(None, "secret-key", "fed", "small")
    await _finished(work)
    shown = await work.read(None, "fed")
    assert (shown.model, shown.small) == (LIGHT[0], True)
    assert work.ready == []


async def test_a_report_waits_by_itself_and_keeps_its_finished_parts(google):
    google.limited_after = 2
    work = analyst.Analyst()
    work.start(None, "secret-key", "positions", title="Big traders")
    shown = await _waiting(work, "positions")
    assert shown.again_at > datetime.now(UTC)
    google.limited_after, asked = None, len(google.asked)
    USE.__init__()  # the next day
    PLAN.chosen = {"explain": ["gemini-3.8-flash"]}  # another model is tried at once
    await _finished(work)
    shown = await work.read(None, "positions")
    assert (shown.status, shown.small) == ("ready", False)
    assert len(google.asked) == asked + 1
    assert [(a.lines, a.macro) for a in work.ready] == [(["Big traders"], "positions")]


async def test_waiting_can_be_stopped(google):
    google.status = 503
    work = analyst.Analyst()
    work.start(None, "secret-key", "fed")
    await _waiting(work, "fed")
    assert work.stop("fed").status == "none"
    assert (await work.read(None, "fed")).status == "none"


async def test_nothing_is_written_before_the_data_is_there(database):
    work = analyst.Analyst()
    for topic in ("positions", "position/088691"):
        work.start(database.pool, "secret-key", topic)
        await _finished(work)
        assert (await work.read(database.pool, topic)).error == analyst.NO_NUMBERS
