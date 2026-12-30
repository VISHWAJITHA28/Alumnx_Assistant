"""Checks the connection to Alumnx Jobs and shows how its results are read. It only searches.

Run from backend/:  .venv/Scripts/python -m scripts.check_jobs "AI Engineer"
"""
import asyncio
import sys

from mcp import Client

from app.config import get_settings
from app.jobs import ALLOWED_TOOLS, KEYWORD_TOOL, RESUME_TOOL, parse_jobs, text_argument

SAMPLE = "AI engineer in Hyderabad with 3 years of Python, FastAPI, LangGraph, RAG, Docker and AWS."


async def main(keyword: str) -> None:
    url = get_settings().jobs_mcp_url
    if not url:
        sys.exit("JOBS_MCP_URL is not set in .env")
    async with Client(url, read_timeout_seconds=40) as client:
        for tool in (await client.list_tools()).tools:
            print(f"{tool.name} ({'used' if tool.name in ALLOWED_TOOLS else 'never called'}): {tool.input_schema.get('properties')}")
            if tool.name not in ALLOWED_TOOLS:
                continue
            query = {KEYWORD_TOOL: keyword, RESUME_TOOL: SAMPLE}[tool.name]
            result = await client.call_tool(tool.name, {text_argument(tool.input_schema): query})
            texts = [getattr(c, "text", "") for c in result.content]
            jobs = parse_jobs(result.structured_content, texts)
            print(f"  error={result.is_error}, jobs read={len(jobs)}")
            print(f"  first job: {jobs[0].to_dict() if jobs else 'none'}")
            print(f"  raw start: {(str(result.structured_content) if result.structured_content else ' '.join(texts))[:700]}\n")


asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "AI Engineer"))
