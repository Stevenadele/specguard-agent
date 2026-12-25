from __future__ import annotations

import json
import time
from typing import Any

from langgraph.graph import END, START, StateGraph

from app.agents.state import AgentState
from app.config import settings
from app.llm.router import LLMRouter, extract_json_object, llm_router
from app.rag.retriever import HybridRetriever
from app.sandbox.python_sandbox import PythonSandbox
from app.sandbox.sql_sandbox import SQLSandbox


class SpecGuardOrchestrator:
    """
    LangGraph-based Multi-Agent orchestrator coordinating:
      1. Intent Router Agent (fast tier)
      2. RAG Compliance Audit Agent (Hybrid RRF + reasoning tier + abstention guardrail)
      3. Sandboxed Data/Log Diagnostics Agent (read-only SQL / isolated Python sandbox)
      4. Synthesis Agent (fast tier, structured cited output)
    """

    def __init__(
        self,
        retriever: HybridRetriever,
        router: LLMRouter | None = None,
        sql_sandbox: SQLSandbox | None = None,
        py_sandbox: PythonSandbox | None = None,
    ) -> None:
        self.retriever = retriever
        self.router = router or llm_router
        self.sql_sandbox = sql_sandbox or SQLSandbox()
        self.py_sandbox = py_sandbox or PythonSandbox()
        self.graph = self._build_graph()

    def _build_graph(self):
        builder = StateGraph(AgentState)
        builder.add_node("route_intent", self._route_node)
        builder.add_node("doc_audit", self._doc_audit_node)
        builder.add_node("data_triage", self._data_triage_node)
        builder.add_node("synthesize", self._synthesize_node)

        builder.add_edge(START, "route_intent")
        builder.add_conditional_edges(
            "route_intent",
            self._select_first_branch,
            {
                "doc_audit": "doc_audit",
                "data_triage": "data_triage",
            },
        )
        builder.add_conditional_edges(
            "doc_audit",
            self._after_doc_audit,
            {
                "data_triage": "data_triage",
                "synthesize": "synthesize",
            },
        )
        builder.add_edge("data_triage", "synthesize")
        builder.add_edge("synthesize", END)
        return builder.compile()

    @staticmethod
    def _select_first_branch(state: AgentState) -> str:
        return "data_triage" if state.get("route") == "data_triage" else "doc_audit"

    @staticmethod
    def _after_doc_audit(state: AgentState) -> str:
        return "data_triage" if state.get("route") == "hybrid" else "synthesize"

    def _route_node(self, state: AgentState) -> dict[str, Any]:
        trace = list(state.get("trace", []))
        forced = state.get("force_route")
        if forced in {"doc_audit", "data_triage", "hybrid"}:
            trace.append({"node": "route_intent", "route": forced, "forced": True})
            return {"route": forced, "trace": trace}

        resp = self.router.complete(
            prompt=state["query"],
            system_prompt=(
                "Classify the user request into strictly one route:\n"
                '- "doc_audit": Policy/standard lookup questions, compliance audits, or reviews of a described configuration/PR/logging setup (even if words like logs, SQL, or warehouse appear, choose doc_audit if no live table query or raw log parsing is requested).\n'
                '- "data_triage": Requests to execute a live query/aggregation against the quality_telemetry warehouse table (e.g. find modules, count defects, average latency, check missing/null rows) OR to analyze raw log lines.\n'
                '- "hybrid": Requests that ask to BOTH query the quality_telemetry warehouse table AND verify/audit results against a policy/SLA standard.\n'
                'Return strict JSON only: {"route": "doc_audit"|"data_triage"|"hybrid", "confidence": 0.0-1.0}.'
            ),
            tier="fast",
            task="intent_routing",
        )
        parsed = extract_json_object(resp.content)
        route = parsed.get("route", "doc_audit")
        if route not in {"doc_audit", "data_triage", "hybrid"}:
            route = "doc_audit"

        trace.append(
            {
                "node": "route_intent",
                "route": route,
                "model": resp.model,
                "tier": resp.tier,
                "cost_usd": resp.cost_usd,
                "latency_ms": round(resp.latency_ms, 2),
            }
        )
        return {
            "route": route,
            "trace": trace,
            "total_cost_usd": state.get("total_cost_usd", 0.0) + resp.cost_usd,
        }

    def _doc_audit_node(self, state: AgentState) -> dict[str, Any]:
        trace = list(state.get("trace", []))
        t0 = time.perf_counter()
        hits = self.retriever.search(
            state["query"],
            top_k=5,
            mode="hybrid",
            min_score=settings.rag_min_score_threshold,
        )
        rag_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        evidence = [
            {
                "chunk_id": h.chunk_id,
                "doc_id": h.doc_id,
                "section": h.section,
                "page": h.page,
                "text": h.text,
                "score": h.score,
                "bm25_score": h.bm25_score,
                "dense_score": h.dense_score,
            }
            for h in hits
        ]

        if not evidence:
            audit_result = {
                "status": "ABSTAIN",
                "summary": (
                    "No relevant policy clauses found above confidence threshold; "
                    "abstaining to prevent hallucination."
                ),
                "findings": [],
            }
            trace.append(
                {"node": "doc_audit", "rag_hits": 0, "rag_ms": rag_ms, "abstained": True}
            )
            return {
                "retrieved_hits": [],
                "audit_result": audit_result,
                "citations": [],
                "trace": trace,
            }

        evidence_block = "\n\n".join(
            f"[{e['doc_id']}:{e['section']}]\n{e['text']}" for e in evidence[:3]
        )
        resp = self.router.complete(
            prompt=f"Query/Submission:\n{state['query']}\n\nPolicy Evidence:\n{evidence_block}",
            system_prompt=(
                "You are an enterprise compliance auditor. Evaluate the query/submission strictly against "
                "the provided policy evidence using this rubric:\n"
                '- Set status="PASS" if EITHER (a) the described submission complies with the policy clauses, '
                "OR (b) the user is asking an informational policy/requirement question (e.g., 'What...', 'How...', "
                "'When...', 'Which...', 'Do/Does...', 'Should...') that is answered by the evidence without "
                "reporting an actual violation.\n"
                '- Set status="FAIL" if the user describes a concrete PR, system, configuration, pipeline, '
                "or incident that violates a cited rule or numeric threshold (e.g., lower coverage, higher latency, "
                "longer triage time, disabled safeguard, missing header/checksum, plaintext secret, unmasked PII, "
                "forbidden license, direct branch commit, mutating SQL by BI bot).\n"
                '- Set status="ABSTAIN" ONLY when the provided policy evidence does not address the topic at all.\n'
                "Every finding must cite an exact [doc_id:section] from the evidence. "
                "Return strict JSON only: "
                '{"status": "PASS"|"FAIL"|"ABSTAIN", "summary": "...", '
                '"findings": [{"rule_reference": "[doc_id:section]", "verdict": "PASS"|"FAIL", "rationale": "..."}]}.'
            ),
            tier="reasoning",
            task="doc_audit",
            context={"evidence": evidence, "query": state["query"]},
        )
        parsed = extract_json_object(resp.content)
        audit_result = (
            parsed
            if parsed and "status" in parsed
            else {"status": "REVIEW", "summary": resp.content, "findings": []}
        )

        citations = [f"[{e['doc_id']}:{e['section']}]" for e in evidence[:3]]
        trace.append(
            {
                "node": "doc_audit",
                "rag_hits": len(evidence),
                "rag_ms": rag_ms,
                "model": resp.model,
                "tier": resp.tier,
                "cost_usd": resp.cost_usd,
                "latency_ms": round(resp.latency_ms, 2),
            }
        )
        return {
            "retrieved_hits": evidence,
            "audit_result": audit_result,
            "citations": citations,
            "trace": trace,
            "total_cost_usd": state.get("total_cost_usd", 0.0) + resp.cost_usd,
        }

    def _data_triage_node(self, state: AgentState) -> dict[str, Any]:
        trace = list(state.get("trace", []))
        log_text = state.get("log_text")

        if log_text:
            escaped = json.dumps(log_text)
            code = (
                "import json, re\n"
                "from collections import Counter\n"
                f"text = {escaped}\n"
                "lines = [l for l in text.splitlines() if l.strip()]\n"
                "levels = Counter(re.findall(r'\\b(ERROR|CRITICAL|WARN|WARNING|TIMEOUT)\\b', text, re.I))\n"
                "errors = [l for l in lines if re.search(r'(ERROR|CRITICAL|Exception|Timeout)', l, re.I)]\n"
                "print(json.dumps({'total_lines': len(lines), 'level_counts': dict(levels), 'sample_errors': errors[:5]}))\n"
            )
            sb = self.py_sandbox.execute(code)
            parsed = json.loads(sb.stdout) if sb.ok and sb.stdout else {}
            diag = {
                "mode": "python_sandbox_log_analysis",
                "ok": sb.ok,
                "row_count": parsed.get("total_lines", 0),
                "data": parsed,
                "highlights": (
                    f"Detected {parsed.get('level_counts', {})} across "
                    f"{parsed.get('total_lines', 0)} log lines."
                    if sb.ok
                    else f"Sandbox error: {sb.error}"
                ),
                "latency_ms": sb.latency_ms,
            }
            trace.append(
                {
                    "node": "data_triage",
                    "mode": "python_sandbox",
                    "ok": sb.ok,
                    "latency_ms": sb.latency_ms,
                }
            )
            return {"diagnostics_result": diag, "trace": trace}

        sql_system_prompt = (
            "Generate a single read-only SQLite SELECT query for table "
            "quality_telemetry(id, module, severity, sensor_latency_ms, defect_code, recorded_at). "
            'Return strict JSON only: {"sql": "SELECT ..."}.'
        )
        resp = self.router.complete(
            prompt=state["query"],
            system_prompt=sql_system_prompt,
            tier="fast",
            task="sql_generation",
        )
        parsed = extract_json_object(resp.content)
        sql = parsed.get(
            "sql",
            "SELECT module, severity, COUNT(*) AS defect_count "
            "FROM quality_telemetry GROUP BY module, severity",
        )

        total_sql_cost = resp.cost_usd
        total_sql_llm_ms = resp.latency_ms
        retries = 0

        sql_res = self.sql_sandbox.execute(sql)
        if not sql_res.ok:
            retries = 1
            retry_prompt = (
                f"Original request: {state['query']}\n"
                f"Failed SQL: {sql}\n"
                f"SQLite/Sandbox error: {sql_res.error}\n"
                "Fix the SQL for table quality_telemetry(id, module, severity, sensor_latency_ms, "
                'defect_code, recorded_at). Return strict JSON only: {"sql": "SELECT ..."}.'
            )
            retry_resp = self.router.complete(
                prompt=retry_prompt,
                system_prompt=sql_system_prompt,
                tier="fast",
                task="sql_generation",
            )
            total_sql_cost += retry_resp.cost_usd
            total_sql_llm_ms += retry_resp.latency_ms
            retry_parsed = extract_json_object(retry_resp.content)
            retry_sql = retry_parsed.get("sql", "").strip()
            if retry_sql:
                sql = retry_sql
                sql_res = self.sql_sandbox.execute(sql)

        highlights = (
            f"Top result: {sql_res.rows[0]}"
            if sql_res.ok and sql_res.rows
            else (sql_res.error or "No anomalies found.")
        )
        diag = {
            "mode": "sql_sandbox_warehouse",
            "ok": sql_res.ok,
            "sql": sql_res.sql,
            "columns": sql_res.columns,
            "rows": sql_res.rows,
            "row_count": sql_res.row_count,
            "highlights": highlights,
            "error": sql_res.error,
            "retries": retries,
            "latency_ms": sql_res.latency_ms,
        }
        trace.append(
            {
                "node": "data_triage",
                "mode": "sql_sandbox",
                "ok": sql_res.ok,
                "retries": retries,
                "model": resp.model,
                "tier": resp.tier,
                "cost_usd": round(total_sql_cost, 6),
                "latency_ms": round(total_sql_llm_ms + sql_res.latency_ms, 2),
            }
        )
        return {
            "diagnostics_result": diag,
            "trace": trace,
            "total_cost_usd": state.get("total_cost_usd", 0.0) + total_sql_cost,
        }

    def _synthesize_node(self, state: AgentState) -> dict[str, Any]:
        trace = list(state.get("trace", []))
        resp = self.router.complete(
            prompt=state["query"],
            system_prompt=(
                "Synthesize compliance audit findings and sandbox diagnostics "
                "into a concise executive report preserving all [doc_id:section] citations."
            ),
            tier="fast",
            task="synthesis",
            context={
                "audit_result": state.get("audit_result"),
                "diagnostics_result": state.get("diagnostics_result"),
            },
        )
        trace.append(
            {
                "node": "synthesize",
                "model": resp.model,
                "tier": resp.tier,
                "cost_usd": resp.cost_usd,
                "latency_ms": round(resp.latency_ms, 2),
            }
        )
        return {
            "final_report": resp.content,
            "trace": trace,
            "total_cost_usd": round(state.get("total_cost_usd", 0.0) + resp.cost_usd, 6),
        }

    def run(
        self,
        query: str,
        *,
        log_text: str | None = None,
        force_route: str | None = None,
    ) -> AgentState:
        start = time.perf_counter()
        initial: AgentState = {
            "query": query,
            "log_text": log_text,
            "force_route": force_route,
            "trace": [],
            "total_cost_usd": 0.0,
            "citations": [],
        }
        result = self.graph.invoke(initial)
        result["total_latency_ms"] = round((time.perf_counter() - start) * 1000.0, 2)
        return result
