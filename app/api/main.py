from __future__ import annotations

import json
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from app.agents.graph import SpecGuardOrchestrator
from app.api.schemas import (
    AgentRunRequest,
    AgentRunResponse,
    AuditRequest,
    DiagnoseRequest,
    DocumentListResponse,
    EvalRunRequest,
    IngestRequest,
    IngestResponse,
)
from app.config import settings
from app.llm.cost_tracker import cost_tracker
from app.rag.retriever import HybridRetriever
from scripts.seed_warehouse import seed

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
EVAL_REPORT_JSON = Path("eval/report.json")

retriever = HybridRetriever()
orchestrator = SpecGuardOrchestrator(retriever=retriever)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if settings.knowledge_base_dir.exists():
        retriever.load_from_dir(settings.knowledge_base_dir)
    if not settings.warehouse_db_path.exists():
        seed(settings.warehouse_db_path)
    yield


app = FastAPI(
    title="SpecGuard-Agent",
    description="Enterprise Document Compliance Audit & Data/Log Diagnostics Multi-Agent Platform",
    version="0.2.0",
    lifespan=lifespan,
)

if WEB_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")


def _sanitize_doc_id(filename: str) -> str:
    stem = Path(filename).stem.lower()
    cleaned = re.sub(r"[^a-z0-9_-]+", "_", stem).strip("_")
    return cleaned or "uploaded_doc"


@app.get("/", include_in_schema=False)
def serve_web_demo() -> FileResponse:
    index_path = WEB_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="Web UI assets not found.")
    return FileResponse(index_path)


@app.get("/health")
def health() -> dict[str, object]:
    return {
        "status": "ok",
        "llm_mode": settings.llm_mode,
        "indexed_chunks": len(retriever.chunks),
        "document_count": len(retriever.list_documents()),
    }


@app.get("/api/v1/documents", response_model=DocumentListResponse)
def list_documents() -> DocumentListResponse:
    docs = retriever.list_documents()
    return DocumentListResponse(total_chunks=len(retriever.chunks), documents=docs)


@app.post("/api/v1/documents/ingest", response_model=IngestResponse)
def ingest_document(req: IngestRequest) -> IngestResponse:
    stats = retriever.upsert_document(doc_id=req.doc_id, content=req.content)
    return IngestResponse(doc_id=req.doc_id, **stats)


@app.post("/api/v1/documents/upload", response_model=IngestResponse)
async def upload_document(file: Annotated[UploadFile, File(...)]) -> IngestResponse:
    filename = file.filename or "document.txt"
    suffix = Path(filename).suffix.lower()
    if suffix not in {".pdf", ".md", ".txt"}:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{suffix}'. Allowed: .pdf, .md, .txt.",
        )

    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    doc_id = _sanitize_doc_id(filename)
    try:
        if suffix == ".pdf":
            stats = retriever.upsert_pdf(doc_id=doc_id, pdf_bytes=raw_bytes)
        else:
            text = raw_bytes.decode("utf-8", errors="replace")
            stats = retriever.upsert_document(doc_id=doc_id, content=text)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to parse document: {exc}") from exc

    return IngestResponse(doc_id=doc_id, filename=filename, **stats)


@app.get("/api/v1/rag/compare")
def compare_rag(
    q: str = Query(..., min_length=2, description="Query to compare across retrieval strategies."),
    top_k: int = Query(4, ge=1, le=8),
) -> dict[str, Any]:
    results: dict[str, Any] = {}
    for mode in ("bm25", "dense", "hybrid"):
        t0 = time.perf_counter()
        hits = retriever.search(q, top_k=top_k, mode=mode)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        results[mode] = {
            "latency_ms": elapsed_ms,
            "hits": [
                {
                    "chunk_id": h.chunk_id,
                    "doc_id": h.doc_id,
                    "section": h.section,
                    "page": h.page,
                    "score": h.score,
                    "bm25_score": h.bm25_score,
                    "dense_score": h.dense_score,
                    "snippet": h.text[:220],
                }
                for h in hits
            ],
        }
    return {"query": q, "top_k": top_k, "modes": results}


@app.post("/api/v1/audit", response_model=AgentRunResponse)
def run_audit(req: AuditRequest) -> AgentRunResponse:
    res = orchestrator.run(req.query, force_route="doc_audit")
    return AgentRunResponse(
        route=res["route"],
        final_report=res["final_report"],
        citations=res.get("citations", []),
        audit_result=res.get("audit_result"),
        diagnostics_result=res.get("diagnostics_result"),
        total_cost_usd=res.get("total_cost_usd", 0.0),
        total_latency_ms=res.get("total_latency_ms", 0.0),
        trace=res.get("trace", []),
    )


@app.post("/api/v1/diagnose", response_model=AgentRunResponse)
def run_diagnose(req: DiagnoseRequest) -> AgentRunResponse:
    res = orchestrator.run(req.query, log_text=req.log_text, force_route="data_triage")
    return AgentRunResponse(
        route=res["route"],
        final_report=res["final_report"],
        citations=res.get("citations", []),
        audit_result=res.get("audit_result"),
        diagnostics_result=res.get("diagnostics_result"),
        total_cost_usd=res.get("total_cost_usd", 0.0),
        total_latency_ms=res.get("total_latency_ms", 0.0),
        trace=res.get("trace", []),
    )


@app.post("/api/v1/agent/run", response_model=AgentRunResponse)
def run_agent(req: AgentRunRequest) -> AgentRunResponse:
    res = orchestrator.run(req.query, log_text=req.log_text, force_route=req.force_route)
    return AgentRunResponse(
        route=res["route"],
        final_report=res["final_report"],
        citations=res.get("citations", []),
        audit_result=res.get("audit_result"),
        diagnostics_result=res.get("diagnostics_result"),
        total_cost_usd=res.get("total_cost_usd", 0.0),
        total_latency_ms=res.get("total_latency_ms", 0.0),
        trace=res.get("trace", []),
    )


@app.get("/api/v1/eval/report")
def get_eval_report() -> dict[str, Any]:
    if EVAL_REPORT_JSON.exists():
        return json.loads(EVAL_REPORT_JSON.read_text(encoding="utf-8"))
    from eval.run_eval import execute_eval_suite

    return execute_eval_suite(retriever=retriever)


@app.post("/api/v1/eval/run")
def trigger_eval_run(req: EvalRunRequest | None = None) -> dict[str, Any]:
    from eval.run_eval import execute_eval_suite

    limit = req.limit if req else None
    return execute_eval_suite(limit=limit, retriever=retriever)


@app.get("/api/v1/metrics/summary")
def metrics_summary() -> dict[str, object]:
    return cost_tracker.summary()


@app.get("/metrics", response_class=PlainTextResponse)
def prometheus_metrics() -> str:
    return cost_tracker.to_prometheus()
