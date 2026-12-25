from __future__ import annotations

from typing import Any, TypedDict


class AgentState(TypedDict, total=False):
    query: str
    log_text: str | None
    force_route: str | None
    route: str
    retrieved_hits: list[dict[str, Any]]
    audit_result: dict[str, Any] | None
    diagnostics_result: dict[str, Any] | None
    final_report: str
    citations: list[str]
    trace: list[dict[str, Any]]
    total_cost_usd: float
    total_latency_ms: float
