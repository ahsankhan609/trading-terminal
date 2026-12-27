"""FinBERT: how good or bad the event in a headline is, from -1 to +1. It runs on this laptop.

It judges the event and not a price. "Claims of attacks on oil tankers" is very bad, and oil may
rise from it. What the news means for each price is asked in sentiment.py.

The usual way needs PyTorch, which is bigger than the whole app. The model is only matrix
multiplications, so numpy does them here. As a process of its own it reads a list of texts as JSON
from its input, and writes lines like [[0, -0.94], [1, 0.12]]:

    python -m macro_terminal.finbert FOLDER
"""

import json
import sys
import unicodedata
from collections import defaultdict
from collections.abc import Iterator, Mapping
from pathlib import Path

import numpy as np
import psutil
from scipy.special import erf

MODEL, WORDS = "model.safetensors", "vocab.txt"
LONGEST = 512  # tokens, with the two at the ends. A headline has about 25
AT_ONCE = 32
LAYERS, HEADS = 12, 12
GOOD, BAD = 0, 1  # places in the answer. The third is neutral


class Words:
    """Cuts a text into the pieces of words that the model knows (WordPiece, without capitals)."""

    def __init__(self, vocabulary: list[str]) -> None:
        self._ids = {word: n for n, word in enumerate(vocabulary)}
        self._first, self._last = self._ids["[CLS]"], self._ids["[SEP]"]
        self._unknown = self._ids["[UNK]"]

    def ids(self, text: str) -> list[int]:
        found = [n for word in _words(text) for n in self._pieces(word)]
        return [self._first, *(found or [self._unknown])[: LONGEST - 2], self._last]

    def _pieces(self, word: str) -> list[int]:
        found, start = [], 0
        while start < len(word) <= 100:
            for end in range(len(word), start, -1):
                piece = ("##" if start else "") + word[start:end]
                if piece in self._ids:
                    found.append(self._ids[piece])
                    start = end
                    break
            else:
                return [self._unknown]
        return found or [self._unknown]


def _words(text: str) -> list[str]:
    clean = []
    for char in unicodedata.normalize("NFD", _spaced(text).lower()):
        kind = unicodedata.category(char)
        if kind != "Mn":  # accents
            clean.append(f" {char} " if _is_sign(char, kind) else char)
    return "".join(clean).split()


def _spaced(text: str) -> str:
    """Without control characters, and each Chinese character as a word of its own."""
    out = []
    for char in unicodedata.normalize("NFC", text):
        kind = unicodedata.category(char)
        if char in "\t\n\r" or kind == "Zs":
            out.append(" ")
        elif char in "\x00\ufffd" or kind.startswith("C"):
            continue
        elif "\u4e00" <= char <= "\u9fff" or "\u3400" <= char <= "\u4dbf":
            out.append(f" {char} ")
        else:
            out.append(char)
    return "".join(out)


def _is_sign(char: str, kind: str) -> bool:
    return kind.startswith("P") or (char.isascii() and char.isprintable() and not char.isalnum())


def read_weights(file: Path) -> dict[str, np.ndarray]:
    """The format safetensors: the length of a list, the list as JSON, and the numbers."""
    with file.open("rb") as f:
        size = int.from_bytes(f.read(8), "little")
        entries = json.loads(f.read(size))
    data = np.memmap(file, np.uint8, "r", offset=8 + size)
    return {
        name: data[slice(*e["data_offsets"])].view("<f4").reshape(e["shape"])
        for name, e in entries.items()
        if name != "__metadata__" and e["dtype"] == "F32"
    }


class FinBert:
    def __init__(self, weights: Mapping[str, np.ndarray], words: Words) -> None:
        self._w, self._words = weights, words

    @classmethod
    def load(cls, folder: Path) -> FinBert:
        vocabulary = (folder / WORDS).read_text(encoding="utf-8").splitlines()
        return cls(read_weights(folder / MODEL), Words(vocabulary))

    def scores(self, texts: list[str]) -> Iterator[list[tuple[int, float]]]:
        """In groups, each text with its place in the list. Texts of one length go together."""
        by_length = defaultdict(list)
        for place, text in enumerate(texts):
            ids = self._words.ids(text)
            by_length[len(ids)].append((place, ids))
        for same in by_length.values():
            for n in range(0, len(same), AT_ONCE):
                places, ids = zip(*same[n : n + AT_ONCE], strict=True)
                chances = self._chances(np.array(ids))
                found = chances[:, GOOD] - chances[:, BAD]
                yield [(p, round(float(s), 4)) for p, s in zip(places, found, strict=True)]

    def _chances(self, ids: np.ndarray) -> np.ndarray:
        w, start = self._w, "bert.embeddings."
        x = w[start + "word_embeddings.weight"][ids]
        x = x + w[start + "position_embeddings.weight"][: ids.shape[1]]
        x = x + w[start + "token_type_embeddings.weight"][0]
        x = self._even(x, start)
        for n in range(LAYERS):
            layer = f"bert.encoder.layer.{n}."
            x = self._even(
                x + self._attention(x, layer + "attention."), layer + "attention.output."
            )
            y = self._times(x, layer + "intermediate.dense")
            y = y * (0.5 * (1 + erf(y * np.float32(0.5**0.5))))
            x = self._even(x + self._times(y, layer + "output.dense"), layer + "output.")
        first = np.tanh(self._times(x[:, 0], "bert.pooler.dense"))
        return _shares(self._times(first, "classifier"))

    def _attention(self, x: np.ndarray, name: str) -> np.ndarray:
        texts, length, width = x.shape

        def heads(which: str) -> np.ndarray:
            y = self._times(x, f"{name}self.{which}")
            return y.reshape(texts, length, HEADS, width // HEADS).transpose(0, 2, 1, 3)

        q, k, v = heads("query"), heads("key"), heads("value")
        looks = _shares(q @ k.transpose(0, 1, 3, 2) / np.float32((width // HEADS) ** 0.5))
        y = (looks @ v).transpose(0, 2, 1, 3).reshape(texts, length, width)
        return self._times(y, name + "output.dense")

    def _times(self, x: np.ndarray, name: str) -> np.ndarray:
        # One big multiplication is twice as fast as one for each text.
        y = x.reshape(-1, x.shape[-1]) @ self._w[name + ".weight"].T + self._w[name + ".bias"]
        return y.reshape(*x.shape[:-1], -1)

    def _even(self, x: np.ndarray, name: str) -> np.ndarray:
        x = x - x.mean(-1, keepdims=True)
        x = x / np.sqrt((x * x).mean(-1, keepdims=True) + np.float32(1e-12))
        return x * self._w[name + "LayerNorm.weight"] + self._w[name + "LayerNorm.bias"]


def _shares(x: np.ndarray) -> np.ndarray:
    e = np.exp(x - x.max(-1, keepdims=True))
    return e / e.sum(-1, keepdims=True)


def main() -> None:
    low = psutil.BELOW_NORMAL_PRIORITY_CLASS if sys.platform == "win32" else 10
    psutil.Process().nice(low)
    texts = json.loads(sys.stdin.buffer.read())
    for found in FinBert.load(Path(sys.argv[1])).scores(texts):
        print(json.dumps(found), flush=True)


if __name__ == "__main__":
    main()
