from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.agents.graph import SpecGuardOrchestrator
from app.api.main import app, retriever
from app.config import settings
from app.llm.cost_tracker import CostTracker
from app.llm.router import LLMResponse, extract_json_object
from app.rag.retriever import HybridRetriever
from app.sandbox.python_sandbox import PythonSandbox
from app.sandbox.sql_sandbox import SQLSandbox
from scripts.seed_warehouse import seed


def _build_minimal_pdf(text_lines: list[str]) -> bytes:
    """Create a valid single-page PDF containing extractable Helvetica text lines."""
    stream_parts = ["BT", "/F1 12 Tf", "72 720 Td"]
    for i, line in enumerate(text_lines):
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        if i > 0:
            stream_parts.append("0 -18 Td")
        stream_parts.append(f"({escaped}) Tj")
    stream_parts.append("ET")
    stream = "\n".join(stream_parts).encode("latin-1")

    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>\nendobj\n"
        ),
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        (
            f"5 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode("latin-1")
            + stream
            + b"\nendstream\nendobj\n"
        ),
    ]

    buf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(buf))
        buf.extend(obj)

    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
    buf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("latin-1"))

    buf.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("latin-1")
    )
    return bytes(buf)


def test_extract_json_object_handles_fences() -> None:
    fenced = 'Sure! Here is the result:\n```json\n{"route": "hybrid", "confidence": 0.91}\n```'
    parsed = extract_json_object(fenced)
    assert parsed == {"route": "hybrid", "confidence": 0.91}

    raw = 'Prefix {"status": "PASS", "summary": "All good"} suffix'
    assert extract_json_object(raw)["status"] == "PASS"

    assert extract_json_object("no json here") == {}


def test_cost_tracker_uses_dynamic_reasoning_baseline() -> None:
    prev_reasoning = settings.reasoning_model
    try:
        settings.reasoning_model = "gemini/gemini-2.5-pro"
        tracker = CostTracker()
        rec = tracker.record(
            model="gemini/gemini-2.5-flash",
            tier="fast",
            task="intent_routing",
            prompt_tokens=1_000_000,
            completion_tokens=0,
            latency_ms=12.0,
        )
        # Flash input = $0.15/1M vs Pro input = $1.25/1M -> 88.0% savings
        assert rec.cost_usd == 0.15
        assert rec.baseline_cost_usd == 1.25
        summary = tracker.summary()
        assert summary["routing_savings_pct"] == 88.0
    finally:
        settings.reasoning_model = prev_reasoning


def test_sql_self_correction_recovers_in_one_retry(tmp_path: Path) -> None:
    db = tmp_path / "retry.db"
    seed(db)

    class FlakySQLRouter:
        def __init__(self) -> None:
            self.sql_calls = 0

        def complete(self, *, task: str, prompt: str, **_kwargs) -> LLMResponse:
            if task == "sql_generation":
                self.sql_calls += 1
                if self.sql_calls == 1:
                    content = '{"sql": "SELECT wrong_column FROM quality_telemetry"}'
                else:
                    assert "no such column: wrong_column" in prompt
                    content = '{"sql": "SELECT module, COUNT(*) AS cnt FROM quality_telemetry GROUP BY module"}'
            elif task == "synthesis":
                content = "Recovered after retry."
            else:
                content = '{"route": "data_triage"}'
            return LLMResponse(
                content=content,
                model="gemini/gemini-2.5-flash",
                tier="fast",
                prompt_tokens=20,
                completion_tokens=10,
                cost_usd=0.00001,
                latency_ms=1.0,
            )

    r = HybridRetriever()
    orch = SpecGuardOrchestrator(
        retriever=r,
        router=FlakySQLRouter(),  # type: ignore[arg-type]
        sql_sandbox=SQLSandbox(db_path=db),
    )
    res = orch.run("Count rows per module", force_route="data_triage")
    diag = res["diagnostics_result"]
    assert diag["ok"] is True
    assert diag["retries"] == 1
    assert diag["row_count"] == 5


def test_sql_sandbox_blocks_mutating_and_injection(tmp_path: Path) -> None:
    db = tmp_path / "test.db"
    seed(db)
    sb = SQLSandbox(db_path=db)

    for bad_sql in [
        "DROP TABLE quality_telemetry",
        "DELETE FROM quality_telemetry WHERE id = 1",
        "SELECT * FROM quality_telemetry; DROP TABLE quality_telemetry",
        "PRAGMA table_info(quality_telemetry)",
        "UPDATE quality_telemetry SET severity = 'LOW'",
    ]:
        res = sb.execute(bad_sql)
        assert not res.ok, f"Expected failure for: {bad_sql}"
        assert res.error is not None

    good = sb.execute("SELECT module, COUNT(*) AS cnt FROM quality_telemetry GROUP BY module")
    assert good.ok
    assert good.row_count == 5


def test_python_sandbox_blocks_escapes_and_allows_safe_math() -> None:
    sb = PythonSandbox(timeout_sec=2)

    for bad_code in [
        "import os; print(os.listdir('.'))",
        "import subprocess; subprocess.run(['ls'])",
        "open('/etc/passwd').read()",
        "print(().__class__.__bases__[0].__subclasses__())",
        "while True: pass",
    ]:
        res = sb.execute(bad_code)
        assert not res.ok, f"Expected sandbox to block: {bad_code}"

    good = sb.execute("import statistics; print(statistics.mean([10, 20, 30]))")
    assert good.ok
    assert good.stdout == "20"


def test_api_end_to_end_flows() -> None:
    seed(settings.warehouse_db_path)
    retriever.load_from_dir(settings.knowledge_base_dir)

    with TestClient(app) as client:
        # Web UI HTML served
        home = client.get("/")
        assert home.status_code == 200
        assert "SpecGuard-Agent" in home.text

        # Health & Inventory
        h = client.get("/health")
        assert h.status_code == 200
        assert h.json()["indexed_chunks"] >= 35
        assert h.json()["document_count"] >= 6

        docs = client.get("/api/v1/documents")
        assert docs.status_code == 200
        assert len(docs.json()["documents"]) >= 6

        # Incremental Ingest (first insert updates, duplicate skips)
        doc = "# Custom Policy\n## Release Freeze\nNo deployments on Friday after 16:00 UTC."
        r1 = client.post(
            "/api/v1/documents/ingest", json={"doc_id": "release_policy", "content": doc}
        )
        assert r1.status_code == 200
        assert r1.json()["updated"] == 1
        r2 = client.post(
            "/api/v1/documents/ingest", json={"doc_id": "release_policy", "content": doc}
        )
        assert r2.status_code == 200
        assert r2.json()["updated"] == 0

        # Real PDF Upload & Page-Aware Indexing
        pdf_bytes = _build_minimal_pdf(
            [
                "THERMAL SAFETY POLICY",
                "Battery cells must remain below 55 C during fast charging.",
                "Exceeding 60 C triggers immediate contactor disconnect.",
            ]
        )
        up = client.post(
            "/api/v1/documents/upload",
            files={"file": ("thermal_policy.pdf", pdf_bytes, "application/pdf")},
        )
        assert up.status_code == 200
        assert up.json()["doc_id"] == "thermal_policy"
        assert up.json()["doc_chunks"] >= 1

        # Reject unsupported upload extension
        bad_up = client.post(
            "/api/v1/documents/upload",
            files={"file": ("malware.exe", b"MZ", "application/octet-stream")},
        )
        assert bad_up.status_code == 400

        # RAG side-by-side compare
        cmp_res = client.get(
            "/api/v1/rag/compare",
            params={"q": "battery cells fast charging contactor disconnect", "top_k": 3},
        )
        assert cmp_res.status_code == 200
        modes = cmp_res.json()["modes"]
        assert {"bm25", "dense", "hybrid"} <= set(modes.keys())
        assert modes["hybrid"]["hits"][0]["doc_id"] == "thermal_policy"

        # Compliance Audit
        audit = client.post(
            "/api/v1/audit",
            json={"query": "Production service has DEBUG logging enabled and missing trace_id."},
        )
        assert audit.status_code == 200
        body = audit.json()
        assert body["audit_result"]["status"] == "FAIL"
        assert len(body["citations"]) >= 1

        # Warehouse SQL Diagnostics
        diag = client.post(
            "/api/v1/diagnose",
            json={"query": "Find modules with sensor latency above 100 ms in quality_telemetry."},
        )
        assert diag.status_code == 200
        assert diag.json()["diagnostics_result"]["ok"] is True
        assert diag.json()["diagnostics_result"]["row_count"] > 0

        # Python Sandbox Log Analysis
        log_diag = client.post(
            "/api/v1/diagnose",
            json={
                "query": "Analyze CI log errors",
                "log_text": "INFO boot ok\nERROR timeout connecting to CAN bus\nCRITICAL watchdog reset",
            },
        )
        assert log_diag.status_code == 200
        assert log_diag.json()["diagnostics_result"]["ok"] is True
        assert log_diag.json()["diagnostics_result"]["data"]["level_counts"]["ERROR"] == 1

        # Eval Report endpoint
        ev = client.get("/api/v1/eval/report")
        assert ev.status_code == 200
        assert ev.json()["dataset_breakdown"]["total"] == 60
        assert "ablation_overall" in ev.json()

        # Prometheus metrics & cost summary
        m = client.get("/metrics")
        assert m.status_code == 200
        assert "specguard_llm_routing_savings_pct" in m.text
