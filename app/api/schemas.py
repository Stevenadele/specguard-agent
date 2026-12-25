from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class IngestRequest(BaseModel):
    doc_id: str = Field(..., min_length=1, examples=["aspice_sw_quality_v2"])
    content: str = Field(..., min_length=10)


class IngestResponse(BaseModel):
    doc_id: str
    doc_chunks: int
    updated: int
    total_chunks: int
    filename: str | None = None


class DocumentSummary(BaseModel):
    doc_id: str
    chunk_count: int
    sections: list[str]
    page_count: int


class DocumentListResponse(BaseModel):
    total_chunks: int
    documents: list[DocumentSummary]


class AuditRequest(BaseModel):
    query: str = Field(
        ...,
        min_length=3,
        description="Specification excerpt, PR summary, or policy question to audit.",
    )


class DiagnoseRequest(BaseModel):
    query: str = Field(..., min_length=3, description="Data quality or incident diagnostic question.")
    log_text: str | None = Field(default=None, description="Optional raw CI or service log snippet.")


class AgentRunRequest(BaseModel):
    query: str = Field(..., min_length=3)
    log_text: str | None = None
    force_route: Literal["doc_audit", "data_triage", "hybrid"] | None = None


class AgentRunResponse(BaseModel):
    route: str
    final_report: str
    citations: list[str]
    audit_result: dict[str, Any] | None = None
    diagnostics_result: dict[str, Any] | None = None
    total_cost_usd: float
    total_latency_ms: float
    trace: list[dict[str, Any]]


class EvalRunRequest(BaseModel):
    limit: int | None = Field(default=None, ge=1, le=60)
