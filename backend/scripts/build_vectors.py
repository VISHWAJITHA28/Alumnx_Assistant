"""Makes the Knowledge Base vectors. Run again whenever kb/knowledge_base.md changes.

Run from backend/:  .venv/Scripts/python -m scripts.build_vectors
"""
import asyncio
import json

from app.config import get_settings
from app.kb import load_sections
from app.llm import make_client
from app.retrieval import VECTORS_PATH, chunk_text, embed, fingerprint


async def main() -> None:
    client = make_client(get_settings().gemini_api_key, get_settings().gemini_base_url)
    sections = list(load_sections().values())
    vectors = await embed(client, [chunk_text(s) for s in sections])
    VECTORS_PATH.write_text(json.dumps({s.id: {"text": fingerprint(s), "vector": [round(x, 5) for x in v]} for s, v in zip(sections, vectors)}), "utf-8")
    print(f"Saved {len(vectors)} vectors, {VECTORS_PATH.stat().st_size // 1024} KB")


asyncio.run(main())
