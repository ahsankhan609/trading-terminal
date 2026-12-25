"""The free AI models: what each is good at, how much it may be asked, and who does which job.

The limits are those that Google AI Studio shows for a free key (December 2026). Google counts the
requests that got no answer too. The user can choose other models for a job in Settings.
"""

from dataclasses import dataclass
from typing import Literal, NamedTuple

LONG = 180.0  # seconds: a strong model needs about one minute for a report, and longer when busy


@dataclass(frozen=True)
class Model:
    id: str
    name: str
    about: str  # what was found when they were compared
    a_minute: int  # requests
    a_day: int | None
    tokens: int = 250_000  # of the questions in a minute
    provider: str = "google_ai"  # whose key it needs
    kind: Literal["text", "rating"] = "text"
    strong: bool = False
    thinking: str = "minimal"  # for short texts. Reports always use "medium"
    opens_links: bool = True
    one_by_one: bool = False  # it leaves out items when there are several in a request
    longest: float = 25.0  # seconds for a short text: some websites never answer
    old_seconds: float = 0  # between two groups of stored items
    old_at_once: int = 1

    @property
    def scarce(self) -> bool:
        return self.a_day is not None and self.a_day <= 50


# Compared on 25 December 2026 with the same facts and news. Carbon and Neon are not free. Gemma 4
# with 26B is left out, because it mixes up the letters of Urdu.
MODELS = {
    m.id: m
    for m in (
        Model(
            "gemini-helium",
            "Gemini Helium",
            "The best reports. It needs about a minute.",
            5,
            20,
            strong=True,
            thinking="low",
            longest=90,
        ),
        Model(
            "gemini-3.8-flash",
            "Gemini 3.8 Flash",
            "The second best reports. Sometimes busy.",
            5,
            20,
            strong=True,
            thinking="low",
            longest=90,
        ),
        Model(
            "gemini-3.6-flash",
            "Gemini 3.6 Flash",
            "Good reports.",
            5,
            20,
            strong=True,
            thinking="low",
            longest=90,
        ),
        Model(
            "gemini-3-flash-preview",
            "Gemini 3 Flash",
            "Strong too, but not compared yet.",
            5,
            20,
            strong=True,
            thinking="low",
            longest=90,
        ),
        Model(
            "gemini-4-hydrogen",
            "Gemini 4 Hydrogen",
            "It gave no answer in eight tries, so it is in no job yet.",
            5,
            20,
            strong=True,
            thinking="low",
            longest=90,
        ),
        Model(
            "gemini-3.5-flash-lite",
            "Gemini 3.5 Flash-Lite",
            "Fast, good Urdu, and it opens articles. Too simple for reports.",
            15,
            500,
        ),
        Model(  # Google ends it on 7 May 2027
            "gemini-3.1-flash-lite",
            "Gemini 3.1 Flash-Lite",
            "Like 3.5 Flash-Lite, with a limit of its own.",
            15,
            500,
        ),
        Model(
            "gemma-4-31b-it",
            "Gemma 4 31B",
            "Very good Urdu and a high limit, but often busy. Good for work that can wait.",
            30,
            14_400,
            tokens=16_000,
            thinking="high",
            opens_links=False,
            one_by_one=True,
            longest=90,
        ),
        Model(
            "gemini-decision-2",
            "Gemini Decision 2",
            "Made for ratings. It cannot write text.",
            200,
            10_000,
            tokens=50_000,
            kind="rating",
            old_at_once=3,
        ),
        Model(
            "jev-1.13-free",
            "Jev 1.13",
            "Ratings by OpenCode Zen, for when Google cannot.",
            60,
            None,
            provider="opencode_zen",
            kind="rating",
            old_seconds=30,
        ),
    )
}
REPORTS = ("gemini-helium", "gemini-3.8-flash", "gemini-3.6-flash")
LIGHT = ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite")
GEMMA = "gemma-4-31b-it"
MOST = 3  # models for one job


class Job(NamedTuple):
    id: str
    name: str
    about: str
    models: tuple[str, ...]  # the first one that can answer does it
    kind: Literal["text", "rating"] = "text"


JOBS = {
    j.id: j
    for j in (
        Job(
            "report",
            "Macro reports",
            "One request for the economy and one for each market.",
            REPORTS,
        ),
        Job(
            "explain",
            "Explain reports",
            "One to three requests, and one for each question.",
            REPORTS,
        ),
        Job("small", "Small model, now", "When you do not want to wait for a strong one.", LIGHT),
        Job(
            "top",
            "Better comments on top news",
            "The most important news is explained once more.",
            ("gemini-3.6-flash", "gemini-3-flash-preview"),
        ),
        Job("comments", "Comments on new news", "Up to some hundred a day.", (*LIGHT, GEMMA)),
        Job(
            "later", "Comments on older news", "This can wait for a free moment.", (GEMMA, LIGHT[1])
        ),
        Job("events", "Texts about calendar events", "Once for each event.", (GEMMA, LIGHT[1])),
        Job(
            "sentiment",
            "Ratings of news",
            "Each item for each market.",
            ("gemini-decision-2", "jev-1.13-free"),
            "rating",
        ),
    )
}


def clean(chosen: dict[str, list[str]]) -> dict[str, list[str]]:
    """Without what does not fit, because a model can disappear in a later version."""
    found = {}
    for id, models in chosen.items():
        if job := JOBS.get(id):
            fit = [m for m in dict.fromkeys(models) if m in MODELS and MODELS[m].kind == job.kind]
            if fit and tuple(fit[:MOST]) != job.models:
                found[id] = fit[:MOST]
    return found


class Plan:
    """Which models do a job, in this order: those of the user, or else ours."""

    def __init__(self) -> None:
        self.chosen: dict[str, list[str]] = {}

    def models(self, job: str) -> tuple[Model, ...]:
        return tuple(MODELS[m] for m in self.chosen.get(job) or JOBS[job].models)

    def writes_reports(self, model: str) -> bool:
        return any(m.id == model for job in ("report", "explain") for m in self.models(job))


PLAN = Plan()
