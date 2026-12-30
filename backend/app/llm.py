"""One small wrapper around Gemini. Every call returns checked data and its token usage."""
import asyncio
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Protocol, TypeVar

from google import genai
from google.genai import errors, types
from pydantic import BaseModel, ValidationError

from .pricing import cost_usd

T = TypeVar("T", bound=BaseModel)

DAILY_LIMIT_PAUSE = 600  # seconds to skip a model once its daily quota is gone
MINUTE_LIMIT_WAIT = 15  # seconds to wait when a per-minute limit is hit and no wait is given
LONGEST_WAIT = 30  # seconds to wait out a per-minute limit before giving up


@dataclass
class Usage:
    stage: str
    model: str
    input_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0
    thinking_tokens: int = 0
    latency_ms: int = 0
    cost: float = 0.0


@dataclass
class UsageLog:
    """Collects the usage of one run, including calls whose output was rejected."""
    calls: list[Usage] = field(default_factory=list)


class LLM(Protocol):
    async def generate(self, log: UsageLog, stage: str, model: str, system: str, prompt: str, schema: type[T]) -> T: ...


class LLMError(RuntimeError):
    pass


class LLMBusy(LLMError):
    """Every model is over its limit or overloaded."""


class BudgetUsedUp(LLMError):
    """The key has no money left this month, so trying again will not help."""


def make_client(api_key: str, base_url: str = "") -> genai.Client:
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            base_url=base_url or None,
            timeout=40_000,
            retry_options=types.HttpRetryOptions(attempts=2, initial_delay=1.0, max_delay=4.0,
                                                 http_status_codes=[500, 502, 503, 504]),
        ),
    )


class GeminiLLM:
    def __init__(self, api_key: str, fallback_model: str = "", base_url: str = ""):
        self._fallback = fallback_model
        self._paused: dict[str, float] = {}
        self.client = make_client(api_key, base_url)

    async def generate(self, log: UsageLog, stage: str, model: str, system: str, prompt: str, schema: type[T]) -> T:
        """Use the requested model, or the fallback when that one is over its limit or overloaded."""
        models = list(dict.fromkeys(filter(None, (model, self._fallback))))
        attempts = [*models, models[-1]]
        waits = 0
        for number, name in enumerate(attempts, start=1):  # the last model gets a second chance after a short wait
            if self._paused.get(name, 0) > time.monotonic():
                continue
            try:
                while True:
                    try:
                        return await self._call(log, stage, name, system, prompt, schema)
                    except errors.APIError as error:
                        # The Talent Hunt limit names no quota and covers every model, so another model would not help.
                        if error.code != 429 or "budget" in str(error).lower() or quota_details(error)[0]:
                            raise
                        if waits == 2:
                            raise LLMBusy(stage) from error
                        waits += 1
                        print(f"{stage}: over the per-minute limit, waiting", flush=True)
                        await asyncio.sleep(min(quota_details(error)[1], LONGEST_WAIT))
            except errors.APIError as error:
                if error.code == 429 and "budget" in str(error).lower():
                    raise BudgetUsedUp(stage) from error
                if error.code not in (429, 500, 502, 503, 504):
                    raise
                quota, wait = quota_details(error)
                if "PerDay" in quota:
                    self._paused[name] = time.monotonic() + DAILY_LIMIT_PAUSE
                print(f"{stage}: {name} unavailable ({error.code}) {quota}", flush=True)
                if name == models[-1] and number < len(attempts) and "PerDay" not in quota:
                    await asyncio.sleep(min(wait, LONGEST_WAIT))
        raise LLMBusy(stage)

    async def _call(self, log: UsageLog, stage: str, model: str, system: str, prompt: str, schema: type[T]) -> T:
        started = time.perf_counter()
        response = await self.client.aio.models.generate_content(
            model=model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=system,
                response_mime_type="application/json",
                response_json_schema=schema.model_json_schema(),
                thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW),
            ),
        )
        meta = response.usage_metadata
        usage = Usage(stage, model, latency_ms=int((time.perf_counter() - started) * 1000))
        if meta:
            usage.input_tokens = meta.prompt_token_count or 0
            usage.cached_tokens = meta.cached_content_token_count or 0
            usage.output_tokens = meta.candidates_token_count or 0
            usage.thinking_tokens = meta.thoughts_token_count or 0
        usage.cost = cost_usd(model, datetime.now(timezone.utc).date(), usage.input_tokens,
                              usage.cached_tokens, usage.output_tokens + usage.thinking_tokens)
        log.calls.append(usage)
        try:
            return schema.model_validate_json(response.text or "")
        except ValidationError as error:
            raise LLMError(f"{stage}: the model returned data in the wrong shape") from error


def quota_details(error: errors.APIError) -> tuple[str, float]:
    """Which limit was hit, and how many seconds Google asks us to wait."""
    body = error.details if isinstance(error.details, dict) else {}
    details = body.get("error", body).get("details", [])
    limits = "; ".join(f"{v.get('quotaId')}={v.get('quotaValue')}" for d in details for v in d.get("violations", []))
    delays = [float(d["retryDelay"].rstrip("s")) for d in details if d.get("retryDelay")]
    return limits, delays[0] + 1 if delays else MINUTE_LIMIT_WAIT if error.code == 429 else 2.0
