from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any

from app.config import settings

# Approximate USD per 1M tokens (input, output)
MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "openai/gpt-4o-mini": (0.15, 0.60),
    "openai/gpt-4o": (2.50, 10.00),
    "deepseek/deepseek-chat": (0.27, 1.10),
    "anthropic/claude-3-5-sonnet-latest": (3.00, 15.00),
    "gemini/gemini-2.5-pro": (1.25, 10.00),
    "gemini/gemini-2.5-flash": (0.15, 0.60),
    "gemini/gemini-2.5-flash-lite": (0.10, 0.40),
    "gemini/gemini-2.0-flash": (0.10, 0.40),
    "gemini/gemini-3.1-flash-lite": (0.10, 0.40),
    "gemini/gemini-3-flash-preview": (0.15, 0.60),
    "gemini/gemini-3.1-pro-preview": (1.25, 10.00),
}
DEFAULT_PRICING = (1.00, 3.00)


@dataclass
class LLMCallRecord:
    model: str
    tier: str
    task: str
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    baseline_cost_usd: float
    latency_ms: float
    fallback_used: bool = False


class CostTracker:
    """Thread-safe token usage, cost routing savings, and latency tracker."""

    def __init__(self, baseline_model: str | None = None) -> None:
        self._lock = threading.Lock()
        self._records: list[LLMCallRecord] = []
        self._baseline_model = baseline_model

    @staticmethod
    def estimate_cost(model: str, prompt_tokens: int, completion_tokens: int) -> float:
        in_rate, out_rate = MODEL_PRICING_PER_1M.get(model, DEFAULT_PRICING)
        return (prompt_tokens / 1_000_000) * in_rate + (completion_tokens / 1_000_000) * out_rate

    def record(
        self,
        *,
        model: str,
        tier: str,
        task: str,
        prompt_tokens: int,
        completion_tokens: int,
        latency_ms: float,
        fallback_used: bool = False,
    ) -> LLMCallRecord:
        baseline_model = self._baseline_model or settings.reasoning_model
        cost = self.estimate_cost(model, prompt_tokens, completion_tokens)
        baseline_cost = self.estimate_cost(baseline_model, prompt_tokens, completion_tokens)
        rec = LLMCallRecord(
            model=model,
            tier=tier,
            task=task,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_usd=cost,
            baseline_cost_usd=baseline_cost,
            latency_ms=latency_ms,
            fallback_used=fallback_used,
        )
        with self._lock:
            self._records.append(rec)
        return rec

    def reset(self) -> None:
        with self._lock:
            self._records.clear()

    def summary(self) -> dict[str, Any]:
        with self._lock:
            records = list(self._records)

        if not records:
            return {
                "total_calls": 0,
                "total_prompt_tokens": 0,
                "total_completion_tokens": 0,
                "total_cost_usd": 0.0,
                "baseline_always_reasoning_cost_usd": 0.0,
                "routing_savings_pct": 0.0,
                "fallback_count": 0,
                "p50_latency_ms": 0.0,
                "p95_latency_ms": 0.0,
                "by_tier": {},
            }

        total_prompt = sum(r.prompt_tokens for r in records)
        total_completion = sum(r.completion_tokens for r in records)
        total_cost = sum(r.cost_usd for r in records)
        baseline_cost = sum(r.baseline_cost_usd for r in records)
        savings_pct = ((baseline_cost - total_cost) / baseline_cost * 100.0) if baseline_cost > 0 else 0.0

        latencies = sorted(r.latency_ms for r in records)
        p50 = latencies[int(0.50 * (len(latencies) - 1))]
        p95 = latencies[int(0.95 * (len(latencies) - 1))]

        by_tier: dict[str, dict[str, Any]] = {}
        for r in records:
            bucket = by_tier.setdefault(r.tier, {"calls": 0, "tokens": 0, "cost_usd": 0.0})
            bucket["calls"] += 1
            bucket["tokens"] += r.prompt_tokens + r.completion_tokens
            bucket["cost_usd"] = round(bucket["cost_usd"] + r.cost_usd, 6)

        return {
            "total_calls": len(records),
            "total_prompt_tokens": total_prompt,
            "total_completion_tokens": total_completion,
            "total_cost_usd": round(total_cost, 6),
            "baseline_always_reasoning_cost_usd": round(baseline_cost, 6),
            "routing_savings_pct": round(savings_pct, 2),
            "fallback_count": sum(1 for r in records if r.fallback_used),
            "p50_latency_ms": round(p50, 2),
            "p95_latency_ms": round(p95, 2),
            "by_tier": by_tier,
        }

    def to_prometheus(self) -> str:
        s = self.summary()
        lines = [
            "# HELP specguard_llm_calls_total Total LLM calls executed through the router",
            "# TYPE specguard_llm_calls_total counter",
            f"specguard_llm_calls_total {s['total_calls']}",
            "# HELP specguard_llm_cost_usd_total Cumulative LLM cost in USD",
            "# TYPE specguard_llm_cost_usd_total counter",
            f"specguard_llm_cost_usd_total {s['total_cost_usd']}",
            "# HELP specguard_llm_routing_savings_pct Percentage cost saved via tiered routing",
            "# TYPE specguard_llm_routing_savings_pct gauge",
            f"specguard_llm_routing_savings_pct {s['routing_savings_pct']}",
            "# HELP specguard_llm_latency_p95_ms P95 LLM call latency in milliseconds",
            "# TYPE specguard_llm_latency_p95_ms gauge",
            f"specguard_llm_latency_p95_ms {s['p95_latency_ms']}",
        ]
        for tier, stats in s["by_tier"].items():
            lines.append(f'specguard_llm_tier_calls_total{{tier="{tier}"}} {stats["calls"]}')
        return "\n".join(lines) + "\n"


cost_tracker = CostTracker()
