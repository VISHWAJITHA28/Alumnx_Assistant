import pytest
from google.genai import errors

from app.llm import BudgetUsedUp, GeminiLLM, LLMBusy, UsageLog, quota_details
from app.schemas import Summary


def llm(monkeypatch, down, code=503, message="x", details=()):
    client, tried = GeminiLLM("key", "lite"), []

    async def call(log, stage, model, *rest):
        tried.append(model)
        if model in down:
            raise errors.APIError(code, {"error": {"message": message, "details": list(details)}})
        return Summary(summary=model)

    monkeypatch.setattr(client, "_call", call)
    monkeypatch.setattr("app.llm.LONGEST_WAIT", 0)
    return client, tried


async def test_falls_back_when_the_main_model_is_overloaded(monkeypatch):
    client, _ = llm(monkeypatch, {"main"})
    assert (await client.generate(UsageLog(), "s", "main", "", "", Summary)).summary == "lite"


async def test_a_busy_proxy_falls_back_and_an_empty_budget_stops(monkeypatch):
    client, _ = llm(monkeypatch, {"main"}, 502)
    assert (await client.generate(UsageLog(), "s", "main", "", "", Summary)).summary == "lite"
    client, tried = llm(monkeypatch, {"main", "lite"}, 429, "Monthly budget used up")
    with pytest.raises(BudgetUsedUp):
        await client.generate(UsageLog(), "s", "main", "", "", Summary)
    assert tried == ["main"]


async def test_a_limit_on_the_whole_key_waits_instead_of_trying_another_model(monkeypatch):
    client, tried = llm(monkeypatch, {"main", "lite"}, 429, "requests per minute")
    with pytest.raises(LLMBusy):
        await client.generate(UsageLog(), "s", "main", "", "", Summary)
    assert tried == ["main"] * 3


async def test_all_busy_and_real_errors(monkeypatch):
    client, tried = llm(monkeypatch, {"main", "lite"}, 429, details=[{"violations": [{"quotaId": "PerMinute", "quotaValue": "15"}]}])
    with pytest.raises(LLMBusy):
        await client.generate(UsageLog(), "s", "main", "", "", Summary)
    assert tried == ["main", "lite", "lite"]
    client, tried = llm(monkeypatch, {"main"}, 400)
    with pytest.raises(errors.APIError):
        await client.generate(UsageLog(), "s", "main", "", "", Summary)
    assert tried == ["main"]  # a bad request is our bug, so it is not hidden by the fallback


def test_reads_the_quota_and_the_wait():
    body = {"error": {"details": [{"violations": [{"quotaId": "PerMinute", "quotaValue": "15"}]}, {"retryDelay": "12s"}]}}
    assert quota_details(errors.APIError(429, body)) == ("PerMinute=15", 13.0)
