"""Token prices in USD per million tokens, each with the date it takes effect.

Source: Gemini API pricing page, paid Standard tier, read on 29 and 30 December 2026.
Prompt caching here is implicit, so there is no cache storage charge.
"""
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Price:
    starts: date
    input: float
    cached: float
    output: float  # thinking tokens are billed as output


PRICES: dict[str, list[Price]] = {
    "gemini-3.8-flash": [
        Price(date(2020, 1, 1), 0.75, 0.075, 3.75),
        Price(date(2027, 1, 1), 1.50, 0.15, 7.50),
    ],
    "gemini-3.1-flash-lite": [Price(date(2020, 1, 1), 0.25, 0.025, 1.50)],
    "gemini-embedding-2": [Price(date(2020, 1, 1), 0.20, 0.20, 0.0)],
    "gemini-3.5-flash-lite": [Price(date(2020, 1, 1), 0.30, 0.03, 2.50)],
}


def cost_usd(model: str, day: date, input_tokens: int, cached_tokens: int, output_tokens: int) -> float:
    """Cost of one call. `input_tokens` includes the cached ones; `output_tokens` includes thinking."""
    if model not in PRICES:
        raise ValueError(f"No price is listed for {model}. Add it to pricing.py.")
    price = [p for p in PRICES[model] if p.starts <= day][-1]
    fresh = max(input_tokens - cached_tokens, 0)
    return (fresh * price.input + cached_tokens * price.cached + output_tokens * price.output) / 1_000_000
