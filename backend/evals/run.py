"""Asks the real agent 40 questions and checks the answers. Uses your Gemini key, so it costs a little.

Run from backend/:  .venv/Scripts/python -m evals.run          (all)
                    .venv/Scripts/python -m evals.run gaps     (one category)
"""
import asyncio
import json
import sys
import time
from collections import Counter
from pathlib import Path

from app.agent import Agent
from app.config import get_settings
from app.jobs import McpJobs
from app.retrieval import Retriever
from app.llm import GeminiLLM, LLMBusy, UsageLog

HERE = Path(__file__).parent
SECONDS_APART = 8  # a question takes 3 to 5 requests, and the key allows 30 a minute


def problems(case: dict, reply: dict) -> list[str]:
    text = (reply["text"] + " " + json.dumps(reply.get("jobs") or "")).lower()
    found = []
    if reply["outcome"] not in case["outcome"].split("|"):
        found.append(f"outcome was {reply['outcome']}, expected {case['outcome']}")
    for wanted in case.get("must_include", []):
        if not any(option.lower() in text for option in wanted.split("|")):
            found.append(f"missing {wanted!r}")
    return found + [f"should not say {bad!r}" for bad in case.get("must_not_include", []) if bad.lower() in text]


async def main() -> None:
    settings = get_settings()
    if not settings.gemini_api_key:
        sys.exit("GEMINI_API_KEY is not set in .env")
    llm = GeminiLLM(settings.gemini_api_key, settings.fallback_model, settings.gemini_base_url)
    agent = Agent(llm, McpJobs(settings.jobs_mcp_url) if settings.jobs_mcp_url else None, Retriever(llm.client), settings)
    cases = [c for c in json.loads((HERE / "questions.json").read_text("utf-8")) if len(sys.argv) < 2 or c["category"] == sys.argv[1]]
    gate = asyncio.Semaphore(4)

    async def ask(number: int, case: dict) -> dict:
        log = UsageLog()
        await asyncio.sleep(number * SECONDS_APART)
        async with gate:
            try:
                for wait in (15, 30, None):
                    started = time.perf_counter()
                    try:
                        state = await agent.graph.ainvoke({"text": case["question"], "history": case.get("history", []), "log": log,
                                                            "profile": case.get("profile", {}), "profile_date": "29 Dec"})
                        break
                    except LLMBusy:
                        if wait is None:
                            raise
                        await asyncio.sleep(wait)
                seconds = time.perf_counter() - started
                reply = state["reply"]
                issues = problems(case, reply)
            except Exception as error:
                seconds = 0
                reply, issues = {"text": "", "outcome": "error"}, [f"{type(error).__name__}: {str(error)[:150]}"]
        print(f"{'FAIL' if issues else 'ok'} {case['id']} {seconds:.0f}s", flush=True)
        return {**case, "seconds": round(seconds, 1), "reply": reply["text"], "got": reply["outcome"], "issues": issues,
                "input": sum(u.input_tokens for u in log.calls), "output": sum(u.output_tokens + u.thinking_tokens for u in log.calls),
                "stages": [(u.stage, u.input_tokens, u.output_tokens + u.thinking_tokens) for u in log.calls], "models": sorted({u.model for u in log.calls}), "cost": sum(u.cost for u in log.calls), "retried": sum(u.stage == "Answer" for u in log.calls) > 1}

    results = await asyncio.gather(*(ask(n, c) for n, c in enumerate(cases)))
    (HERE / "results.json").write_text(json.dumps(results, indent=1, ensure_ascii=False), "utf-8")
    for r in results:
        if r["issues"]:
            print(f"FAIL {r['id']}. {r['question']}\n     {'; '.join(r['issues'])}\n     reply: {r['reply'][:220]!r}")
    answered = [r for r in results if r["got"] == "answered"]
    if answered:
        n = len(answered)
        print(f"\nAverage answered question: {sum(r['input'] for r in answered) / n:.0f} tokens in, {sum(r['output'] for r in answered) / n:.0f} out, "
              f"${sum(r['cost'] for r in answered) / n:.5f}, {sum(r['seconds'] for r in answered) / n:.1f}s")
    passed, totals = Counter(r["category"] for r in results if not r["issues"]), Counter(r["category"] for r in results)
    print("\n" + ", ".join(f"{c}: {passed[c]}/{n}" for c, n in totals.items()))
    print(f"Passed {sum(passed.values())}/{len(results)}. Retried {sum(r['retried'] for r in results)}. Cost ${sum(r['cost'] for r in results):.4f}.")


asyncio.run(main())
