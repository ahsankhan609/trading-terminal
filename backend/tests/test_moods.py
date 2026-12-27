"""FinBERT with a tiny model of invented numbers. The real one has 438 MB."""

import asyncio
import hashlib
import json
from datetime import UTC, datetime, timedelta

import httpx
import numpy as np
import pytest

from macro_terminal import moods, news
from macro_terminal.finbert import MODEL, WORDS, FinBert, Words
from macro_terminal.jobs import JobFailed
from macro_terminal.moods import File, Moods

VOCABULARY = [
    *("[PAD]", "[UNK]", "[CLS]", "[SEP]", "oil", "fall", "##s", "after", "peace", "talk", "-", "$"),
    *("cafe", "5", "##5", "日", "gold", "."),
]
TEXTS = ["Oil falls after peace talks", "Gold", "gold - gold", ""]
# What the library "transformers" says about these texts with the same numbers.
RIGHT = [0.7386, -0.7841, 0.6673, -0.965]


def tiny_weights():
    """Of the same form as FinBERT, with 24 numbers for each word and not 768."""
    rng, wide, inner = np.random.default_rng(7), 24, 32
    shapes = {
        "bert.embeddings.word_embeddings.weight": (len(VOCABULARY), wide),
        "bert.embeddings.position_embeddings.weight": (512, wide),
        "bert.embeddings.token_type_embeddings.weight": (2, wide),
        "bert.pooler.dense.weight": (wide, wide),
        "classifier.weight": (3, wide),
    }
    norms = ["bert.embeddings."]
    for n in range(12):
        layer = f"bert.encoder.layer.{n}."
        for part in ("self.query", "self.key", "self.value", "output.dense"):
            shapes[f"{layer}attention.{part}.weight"] = (wide, wide)
        shapes[layer + "intermediate.dense.weight"] = (inner, wide)
        shapes[layer + "output.dense.weight"] = (wide, inner)
        norms += [layer + "attention.output.", layer + "output."]
    shapes |= {
        k.replace("weight", "bias"): v[:1] for k, v in shapes.items() if "embeddings" not in k
    }
    # Smaller numbers in the layers, or all texts would get nearly the same score.
    found = {
        k: rng.normal(0, 0.2 if ".layer." in k else 1, v).astype("f4") for k, v in shapes.items()
    }
    for name in norms:
        found[name + "LayerNorm.weight"] = rng.normal(1, 0.1, wide).astype("f4")
        found[name + "LayerNorm.bias"] = rng.normal(0, 0.1, wide).astype("f4")
    return found


@pytest.fixture(scope="session")
def folder(tmp_path_factory):
    """The two files, as they come from Hugging Face."""
    path, entries, data = tmp_path_factory.mktemp("models"), {"__metadata__": {"format": "pt"}}, b""
    for name, numbers in tiny_weights().items():
        raw = numbers.tobytes()
        ends = [len(data), len(data) + len(raw)]
        entries[name] = {"dtype": "F32", "shape": list(numbers.shape), "data_offsets": ends}
        data += raw
    head = json.dumps(entries).encode()
    (path / MODEL).write_bytes(len(head).to_bytes(8, "little") + head + data)
    (path / WORDS).write_text("\n".join(VOCABULARY) + "\n", encoding="utf-8")
    return path


def test_words_are_cut_as_the_model_learned_them():
    words = Words(VOCABULARY)

    def cut(text):
        return " ".join(VOCABULARY[n] for n in words.ids(text)[1:-1])

    assert cut("Oil FALLS") == "oil fall ##s"
    assert cut("Café-$55.") == "cafe - $ 5 ##5 ."
    assert cut("日日 unknown") == "日 日 [UNK]"
    assert cut("go\u200bld\x00") == "gold"
    assert cut("") == "[UNK]" == cut("x" * 200)
    assert len(words.ids("gold " * 900)) == 512


def test_it_says_the_same_as_the_original(folder):
    found = dict(pair for group in FinBert.load(folder).scores(TEXTS) for pair in group)
    assert [found[n] for n in range(len(TEXTS))] == pytest.approx(RIGHT, abs=1e-3)


@pytest.fixture
async def job(database, folder):
    now = datetime.now(UTC)
    await database.pool.executemany(
        "INSERT INTO news (published_at, title, source_api, content_hash)"
        " VALUES ($1, $2, 'fxstreet', $2)",
        [
            (now, TEXTS[0]),
            (now - timedelta(days=2), TEXTS[1]),
            (now - timedelta(days=40), "Too old to be read"),
        ],
    )
    return Moods(database, news.News(database, ()), folder)


async def saved(job):
    rows = await job._database.pool.fetch("SELECT title, event_mood FROM news")
    return {r["title"]: r["event_mood"] for r in rows}


async def test_each_headline_is_read_once(job, monkeypatch, caplog):
    await job.once()
    assert not job.error and job.result == {"message": "2 headlines read"}
    found = await saved(job)
    assert [found[t] for t in TEXTS[:2]] == pytest.approx(RIGHT[:2], abs=1e-3)
    assert found["Too old to be read"] is None
    assert await job._waiting() == 0 and job._news.version > 0
    listed = (await news.headlines(job._database.pool))[0]
    assert listed.event_mood == found[listed.title]

    async def never(*_):
        raise AssertionError("nothing is left to read")

    monkeypatch.setattr(moods, "read", never)
    await job.once()
    assert not job.error


async def test_a_new_headline_starts_it_unless_it_is_paused(job, monkeypatch):
    monkeypatch.setattr(moods, "LOOK", 0.05)
    job.after_start, job.paused = 0.0, True
    task = asyncio.create_task(job.run())
    await asyncio.sleep(0.4)
    assert (await saved(job))[TEXTS[0]] is None
    job.paused = False
    async with asyncio.timeout(30):
        while await job._waiting():
            await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_a_broken_model_is_reported(job, tmp_path, caplog):
    (tmp_path / WORDS).write_text("nothing", encoding="utf-8")
    (tmp_path / MODEL).write_bytes(b"12345678")
    job._folder = tmp_path
    await job.once()
    assert "FinBERT stopped" in job.error
    assert job.next > datetime.now(UTC) + timedelta(minutes=20)


# ------------------------------------------------------------------ the download
CONTENT = b"0123456789" * 50


def serving(content, *, ranges=True):
    asked = []

    def handle(request):
        start = request.headers.get("range")
        asked.append(start)
        if start and ranges:
            return httpx.Response(206, content=content[int(start[6:-1]) :])
        return httpx.Response(200, content=content)

    return httpx.AsyncClient(transport=httpx.MockTransport(handle)), asked


def a_file(content=CONTENT):
    return File("x", len(content), hashlib.sha256(content).hexdigest())


@pytest.mark.parametrize("ranges", [True, False])
async def test_a_download_goes_on_where_it_stopped(job, tmp_path, ranges):
    job._folder = tmp_path
    (tmp_path / "x.part").write_bytes(CONTENT[:120])
    client, asked = serving(CONTENT, ranges=ranges)
    await job._get(client, a_file())
    assert asked == ["bytes=120-"]
    assert (tmp_path / "x").read_bytes() == CONTENT and not (tmp_path / "x.part").exists()


async def test_only_the_tested_model_is_taken(job, tmp_path):
    job._folder = tmp_path
    for wrong in (b"y" * len(CONTENT), CONTENT + b"more"):
        client, _ = serving(wrong)
        with pytest.raises(JobFailed, match="not the FinBERT"):
            await job._get(client, a_file())
        assert not list(tmp_path.iterdir()), "it starts anew next time"


async def test_what_came_before_a_stop_is_kept(job, tmp_path):
    job._folder = tmp_path
    client, _ = serving(CONTENT[:200])
    with pytest.raises(JobFailed, match="goes on from there"):
        await job._get(client, a_file())
    assert (tmp_path / "x.part").stat().st_size == 200

    def fail(_request):
        raise httpx.ConnectError("no")

    client = httpx.AsyncClient(transport=httpx.MockTransport(fail))
    with pytest.raises(JobFailed, match="does not answer"):
        await job._get(client, a_file())
