"""Measures how often the needed section is among the ones sent to the model. Costs almost nothing.

Run from backend/:  .venv/Scripts/python -m evals.retrieval
"""
import asyncio
import json
from pathlib import Path

from app.config import get_settings
from app.llm import make_client
from app.retrieval import Retriever, combine, embed


async def main() -> None:
    client = make_client(get_settings().gemini_api_key, get_settings().gemini_base_url)
    r = Retriever(client)
    cases = [c for c in json.loads((Path(__file__).parent / "questions.json").read_text("utf-8")) if "sections" in c]
    asked = [c.get("standalone", c["question"]) for c in cases]
    vectors = await embed(client, [f"task: question answering | query: {q}" for q in asked])
    ranks: dict[str, list[list[str]]] = {"words": [], "meaning": [], "both": []}
    for q, v in zip(asked, vectors):
        by_words = r.by_words.rank(q)
        by_meaning = sorted(r.vectors, key=lambda i: -sum(a * b for a, b in zip(v, r.vectors[i])))
        for name, ranking in (("words", by_words), ("meaning", by_meaning), ("both", combine(by_words, by_meaning))):
            ranks[name].append(ranking)
    for name, lists in ranks.items():
        line = []
        for k in (3, 4, 5, 6, 8):
            hits = sum(bool(set(c["sections"].split("|")) & set(l[:k])) for c, l in zip(cases, lists))
            size = sum(sum(len(r.sections[i].text) for i in l[:k]) for l in lists) / len(lists) / 4
            line.append(f"top {k}: {hits}/{len(cases)} (~{size:.0f} tokens)")
        print(f"{name:8}", "  ".join(line))
    for c, l in zip(cases, ranks["both"]):
        if not set(c["sections"].split("|")) & set(l[:5]):
            print("  missed in top 5:", c["question"], "needs", c["sections"], "got", l[:8])


asyncio.run(main())
