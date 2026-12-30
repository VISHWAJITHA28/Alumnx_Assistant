"""Finds the few Knowledge Base sections that matter for a question.

Two searches run side by side and their rankings are combined:
  - meaning, with Gemini embeddings ("how much" finds "Fee")
  - exact words, with BM25 (names such as EPAM or AgriGPT)

There are only 43 sections, so their vectors sit in a small file and are compared in memory.
A vector database would add a network call and a service to run, for no gain at this size.
"""
import json
import math
import re
import time
from collections import Counter
from pathlib import Path

from google import genai
from google.genai import types

from .kb import Section, load_sections
from .llm import Usage, UsageLog
from .pricing import cost_usd

EMBED_MODEL = "gemini-embedding-2"
DIMENSIONS = 768
VECTORS_PATH = Path(__file__).resolve().parent.parent / "kb" / "vectors.json"

STOP = set("a an and are as at be by can do does for from has have how i in is it me my of on or our the their there "
           "alumnx labs this to was we what when where which who will with you your tell about much many".split())


def words(text: str) -> list[str]:
    found = re.findall(r"[a-z0-9]+", text.lower())
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in found if w not in STOP]


def chunk_text(s: Section) -> str:
    return f"title: {s.title} | text: {s.text}"


def normalise(vector: list[float]) -> list[float]:
    size = math.sqrt(sum(v * v for v in vector)) or 1.0
    return [v / size for v in vector]


class WordSearch:
    """BM25 over the sections. The heading counts three times, because it says what a section is about."""

    def __init__(self, sections: dict[str, Section]):
        self.counts = {i: Counter(words(s.title) * 3 + words(s.text)) for i, s in sections.items()}
        self.lengths = {i: sum(c.values()) for i, c in self.counts.items()}
        self.average = sum(self.lengths.values()) / len(self.lengths)
        seen_in = Counter(w for c in self.counts.values() for w in c)
        self.rarity = {w: math.log(1 + (len(sections) - n + 0.5) / (n + 0.5)) for w, n in seen_in.items()}

    def rank(self, question: str) -> list[str]:
        scores = {}
        for i, counts in self.counts.items():
            norm = 1.2 * (0.25 + 0.75 * self.lengths[i] / self.average)
            scores[i] = sum(self.rarity[w] * counts[w] * 2.2 / (counts[w] + norm) for w in set(words(question)) if w in counts)
        return [i for i in sorted(scores, key=lambda i: -scores[i]) if scores[i] > 0]


async def embed(client: genai.Client, texts: list[str]) -> list[list[float]]:
    result = await client.aio.models.embed_content(
        model=EMBED_MODEL, contents=[types.Content(parts=[types.Part(text=t)]) for t in texts],
        config=types.EmbedContentConfig(output_dimensionality=DIMENSIONS))
    vectors = [normalise(e.values) for e in result.embeddings]
    if len(vectors) != len(texts):
        raise RuntimeError("the embedding service returned the wrong number of vectors")
    return vectors


def combine(*rankings: list[str]) -> list[str]:
    """Reciprocal rank fusion: a section near the top of either list ends up near the top."""
    scores: Counter[str] = Counter()
    for ranking in rankings:
        for place, i in enumerate(ranking):
            scores[i] += 1 / (20 + place)
    return [i for i, _ in scores.most_common()]


class Retriever:
    def __init__(self, client: genai.Client | None):
        self.sections = load_sections()
        self.by_words = WordSearch(self.sections)
        self._client = client
        self.vectors: dict[str, list[float]] = {}
        if client and VECTORS_PATH.exists():
            saved = json.loads(VECTORS_PATH.read_text("utf-8"))
            # Only use vectors made from the current text, so an edited Knowledge Base cannot be searched with old ones.
            self.vectors = {i: v["vector"] for i, v in saved.items() if i in self.sections and v["text"] == fingerprint(self.sections[i])}

    async def find(self, log: UsageLog, question: str, limit: int) -> list[Section]:
        rankings = [self.by_words.rank(question)]
        if self._client and self.vectors:
            started = time.perf_counter()
            try:
                [q] = await embed(self._client, [f"task: question answering | query: {question}"])
                rankings.append(sorted(self.vectors, key=lambda i: -sum(a * b for a, b in zip(q, self.vectors[i]))))
                tokens = len(question) // 4 + 10  # the service does not report usage; this is an estimate
                log.calls.append(Usage("Find sections", EMBED_MODEL, input_tokens=tokens, latency_ms=int((time.perf_counter() - started) * 1000),
                                       cost=cost_usd(EMBED_MODEL, _today(), tokens, 0, 0)))
            except Exception as error:  # word search alone still works
                print(f"embedding failed: {type(error).__name__}", flush=True)
        return [self.sections[i] for i in combine(*rankings)[:limit]]


def _today():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).date()


def fingerprint(s: Section) -> str:
    import hashlib
    return hashlib.sha256(chunk_text(s).encode()).hexdigest()[:16]
