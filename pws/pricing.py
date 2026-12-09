"""List prices ($ per 1M tokens) of the models in the PWS results, used for the $5 run budget.

Add a row for any other model, or pass --price on the command line. A model with no price cannot run under a
dollar budget: the run loop refuses it rather than guess.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional, Tuple


@dataclass(frozen=True)
class Rates:
    input: float          # uncached input
    cached_input: float   # cache read
    output: float         # output, reasoning included
    long_prompt: Optional[Tuple[int, float]] = None   # (tokens, factor): a call with a longer prompt costs factor x


PRICES: Dict[str, Rates] = {
    "gpt-6.2-astra": Rates(8.00, 0.40, 40.00),
    "gpt-6.2-sol": Rates(2.00, 0.10, 10.00),
    "gpt-6-luna": Rates(0.10, 0.01, 0.50),
    "gemini-4-neon": Rates(3.00, 0.15, 15.00),
    "gemini-4-carbon": Rates(4.00, 0.20, 20.00),
    "claude-fable-5-2": Rates(8.00, 0.20, 40.00),
    "claude-opus-5-5": Rates(4.00, 0.20, 20.00),
    "claude-sonnet-5-5": Rates(2.00, 0.10, 10.00),
    "claude-haiku-5-5": Rates(0.10, 0.01, 0.50, long_prompt=(100_000, 5.0)),   # $0.50 / $2.50 beyond 100K
    "glm-5.3-flash": Rates(0.15, 0.03, 0.50),
    "deepseek-v4.1-flash": Rates(0.30, 0.006, 1.20),
}

ALIASES = {"fable-5.2": "claude-fable-5-2", "opus-5.5": "claude-opus-5-5", "sonnet-5.5": "claude-sonnet-5-5",
           "haiku-5.5": "claude-haiku-5-5", "deepseek-v4-1-flash": "deepseek-v4.1-flash"}


def canonical(model: str) -> str:
    m = model.strip().lower().rsplit("/", 1)[-1]
    return ALIASES.get(m, m)


def rates_for(model: str) -> Rates:
    key = canonical(model)
    if key not in PRICES:
        raise KeyError(f"no list price for {model!r}: add it to pws/pricing.py or pass "
                       "--price INPUT,CACHED,OUTPUT ($ per 1M tokens)")
    return PRICES[key]


def scale(r: Rates, input_tokens: int) -> float:
    """The factor on every rate of one call: above 1 when the model charges more for a long prompt."""
    return r.long_prompt[1] if r.long_prompt and input_tokens > r.long_prompt[0] else 1.0


def tokens_usd(r: Rates, input_tokens: int, cached_tokens: int, output_tokens: int) -> float:
    """One call. `input_tokens` includes the cached ones."""
    return scale(r, input_tokens) * (max(0, input_tokens - cached_tokens) * r.input + cached_tokens * r.cached_input
                                     + output_tokens * r.output) / 1e6
