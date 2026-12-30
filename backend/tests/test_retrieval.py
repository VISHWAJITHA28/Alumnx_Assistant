import json

import pytest

from app.kb import load_sections
from app.llm import UsageLog
from app.retrieval import VECTORS_PATH, Retriever, combine, fingerprint


@pytest.mark.parametrize("question,section", [("Who got placed at EPAM?", "S37"), ("What is AgriGPT?", "S7"), ("prizes in the Talent Hunt", "S39")])
async def test_word_search_finds_names_without_the_embedding_service(question, section):
    assert section in [s.id for s in await Retriever(None).find(UsageLog(), question, 5)]


def test_combining_rewards_sections_both_searches_like():
    assert combine(["a", "b", "c"], ["b", "d", "a"])[0] == "b"


def test_saved_vectors_match_the_current_knowledge_base():
    """Fails when the Knowledge Base was edited but scripts.build_vectors was not run again."""
    saved = json.loads(VECTORS_PATH.read_text("utf-8"))
    assert {i: v["text"] for i, v in saved.items()} == {i: fingerprint(s) for i, s in load_sections().items()}
