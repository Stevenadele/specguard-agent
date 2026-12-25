from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.agents.graph import SpecGuardOrchestrator
from app.config import settings
from app.llm.cost_tracker import CostTracker
from app.llm.router import LLMRouter
from app.rag.retriever import HybridRetriever, RetrievalMode
from scripts.seed_warehouse import seed

DATASET_PATH = Path("eval/golden_dataset.json")
REPORT_MD_PATH = Path("eval/report.md")
REPORT_JSON_PATH = Path("eval/report.json")


def eval_retrieval_mode(
    retriever: HybridRetriever, cases: list[dict[str, Any]], mode: RetrievalMode
) -> dict[str, float]:
    recall1 = 0
    recall3 = 0
    recall5 = 0
    mrr_sum = 0.0

    for c in cases:
        hits = retriever.search(c["query"], top_k=5, mode=mode)
        rank = None
        for idx, h in enumerate(hits, start=1):
            if h.doc_id == c["expected_doc"] and h.section == c["expected_section"]:
                rank = idx
                break
        if rank is not None:
            if rank == 1:
                recall1 += 1
            if rank <= 3:
                recall3 += 1
            if rank <= 5:
                recall5 += 1
            mrr_sum += 1.0 / rank

    n = max(1, len(cases))
    return {
        "recall_at_1": round(recall1 / n, 4),
        "recall_at_3": round(recall3 / n, 4),
        "recall_at_5": round(recall5 / n, 4),
        "mrr": round(mrr_sum / n, 4),
    }


def execute_eval_suite(
    *,
    llm_mode: str | None = None,
    limit: int | None = None,
    retriever: HybridRetriever | None = None,
    out_md: Path | None = None,
    out_json: Path | None = None,
    verbose: bool = False,
) -> dict[str, Any]:
    prev_mode = settings.llm_mode
    if llm_mode in {"offline", "litellm"}:
        settings.llm_mode = llm_mode

    md_target = out_md or REPORT_MD_PATH
    json_target = out_json or REPORT_JSON_PATH

    try:
        if not settings.warehouse_db_path.exists():
            seed(settings.warehouse_db_path)

        active_retriever = retriever or HybridRetriever()
        if not active_retriever.chunks:
            active_retriever.load_from_dir(settings.knowledge_base_dir)
        n_chunks = len(active_retriever.chunks)

        dataset = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
        if limit is not None and limit > 0:
            # Keep balanced slice when --limit is used
            doc_all = [c for c in dataset if c["category"] == "doc_audit"]
            ref_all = [c for c in dataset if c["category"] == "unanswerable"]
            data_all = [c for c in dataset if c["category"] == "data_triage"]
            hyb_all = [c for c in dataset if c["category"] == "hybrid"]
            half = max(2, limit // 2)
            dataset = doc_all[:half] + ref_all[: max(1, limit // 5)] + data_all[: max(1, limit // 5)] + hyb_all[:1]

        doc_cases = [c for c in dataset if c["category"] == "doc_audit"]
        lexical_cases = [c for c in doc_cases if c.get("query_style") == "lexical"]
        semantic_cases = [c for c in doc_cases if c.get("query_style") == "semantic_paraphrase"]
        unanswerable_cases = [c for c in dataset if c["category"] == "unanswerable"]
        data_cases = [c for c in dataset if c["category"] == "data_triage"]
        hybrid_cases = [c for c in dataset if c["category"] == "hybrid"]

        modes: tuple[RetrievalMode, ...] = ("bm25", "dense", "hybrid_rrf", "hybrid")
        ablation = {m: eval_retrieval_mode(active_retriever, doc_cases, m) for m in modes}
        ablation_lexical = (
            {m: eval_retrieval_mode(active_retriever, lexical_cases, m) for m in modes}
            if lexical_cases
            else {}
        )
        ablation_semantic = (
            {m: eval_retrieval_mode(active_retriever, semantic_cases, m) for m in modes}
            if semantic_cases
            else {}
        )

        # End-to-End Multi-Agent Evaluation + Tiered Cost Tracking
        tracker = CostTracker()
        router = LLMRouter(tracker=tracker)
        orchestrator = SpecGuardOrchestrator(retriever=active_retriever, router=router)

        citation_hits = 0
        verdict_hits = 0
        for c in doc_cases:
            res = orchestrator.run(c["query"])
            expected_cite = f"[{c['expected_doc']}:{c['expected_section']}]"
            got_cites = res.get("citations", [])
            got_status = (res.get("audit_result") or {}).get("status")
            cite_ok = expected_cite in got_cites
            verdict_ok = got_status == c["expected_status"]
            if cite_ok:
                citation_hits += 1
            if verdict_ok:
                verdict_hits += 1
            if verbose and (not cite_ok or not verdict_ok):
                print(
                    f"[MISS {c['id']}] cite_ok={cite_ok} verdict={got_status} (expected {c['expected_status']}) "
                    f"| expected={expected_cite} | got={got_cites[:2]}"
                )

        refusal_hits = 0
        for c in unanswerable_cases:
            res = orchestrator.run(c["query"], force_route="doc_audit")
            got_status = (res.get("audit_result") or {}).get("status")
            if got_status == "ABSTAIN":
                refusal_hits += 1
            elif verbose:
                print(f"[MISS {c['id']}] expected ABSTAIN, got {got_status} | {c['query']}")

        sandbox_hits = 0
        for c in data_cases:
            res = orchestrator.run(c["query"], log_text=c.get("log_text"))
            diag = res.get("diagnostics_result") or {}
            if diag.get("ok") and diag.get("row_count", 0) > 0:
                sandbox_hits += 1
            elif verbose:
                print(f"[MISS {c['id']}] sandbox failed: error={diag.get('error')} sql={diag.get('sql')}")

        hybrid_hits = 0
        for c in hybrid_cases:
            res = orchestrator.run(c["query"])
            diag = res.get("diagnostics_result") or {}
            expected_cite = f"[{c['expected_doc']}:{c['expected_section']}]"
            if diag.get("ok") and diag.get("row_count", 0) > 0 and expected_cite in res.get("citations", []):
                hybrid_hits += 1

        cost_stats = tracker.summary()
        citation_acc = round(citation_hits / max(1, len(doc_cases)), 4)
        verdict_acc = round(verdict_hits / max(1, len(doc_cases)), 4)
        refusal_acc = round(refusal_hits / max(1, len(unanswerable_cases)), 4)
        sandbox_acc = round(sandbox_hits / max(1, len(data_cases)), 4)
        hybrid_acc = round(hybrid_hits / max(1, len(hybrid_cases)), 4) if hybrid_cases else 1.0

        report: dict[str, Any] = {
            "generated_at": datetime.now(UTC).isoformat(),
            "llm_mode": settings.llm_mode,
            "indexed_chunks": n_chunks,
            "dataset_breakdown": {
                "total": len(dataset),
                "doc_audit": len(doc_cases),
                "lexical": len(lexical_cases),
                "semantic_paraphrase": len(semantic_cases),
                "unanswerable": len(unanswerable_cases),
                "data_triage": len(data_cases),
                "hybrid": len(hybrid_cases),
            },
            "ablation_overall": ablation,
            "ablation_lexical": ablation_lexical,
            "ablation_semantic": ablation_semantic,
            "agent_metrics": {
                "citation_accuracy": citation_acc,
                "verdict_accuracy": verdict_acc,
                "abstention_accuracy": refusal_acc,
                "sandbox_success_rate": sandbox_acc,
                "hybrid_workflow_accuracy": hybrid_acc,
            },
            "cost_governance": cost_stats,
        }

        md = [
            "# SpecGuard-Agent Automated Evaluation Report",
            "",
            f"- **Generated:** `{report['generated_at']}`",
            f"- **LLM Mode:** `{report['llm_mode']}` | **Indexed Chunks:** {n_chunks}",
            (
                f"- **Dataset Size:** {len(dataset)} cases "
                f"({len(doc_cases)} compliance audit [{len(lexical_cases)} lexical + {len(semantic_cases)} semantic paraphrase], "
                f"{len(unanswerable_cases)} unanswerable abstention, "
                f"{len(data_cases)} SQL/log diagnostics, {len(hybrid_cases)} hybrid workflows)"
            ),
            "",
            "## 1. RAG Retrieval Ablation — Overall (40 Compliance Queries)",
            "",
            "| Retrieval Mode | Recall@1 | Recall@3 | Recall@5 | MRR |",
            "| :--- | :---: | :---: | :---: | :---: |",
        ]
        for mode in modes:
            m = ablation[mode]
            md.append(
                f"| `{mode}` | {m['recall_at_1']:.2%} | {m['recall_at_3']:.2%} | {m['recall_at_5']:.2%} | {m['mrr']:.4f} |"
            )

        if ablation_lexical and ablation_semantic:
            md.extend(
                [
                    "",
                    "## 2. Retrieval Breakdown: Lexical vs. Semantic Paraphrase",
                    "",
                    "| Mode | Lexical Recall@3 | Lexical MRR | Semantic Recall@3 | Semantic MRR |",
                    "| :--- | :---: | :---: | :---: | :---: |",
                ]
            )
            for mode in modes:
                lx = ablation_lexical[mode]
                sm = ablation_semantic[mode]
                md.append(
                    f"| `{mode}` | {lx['recall_at_3']:.2%} | {lx['mrr']:.4f} | {sm['recall_at_3']:.2%} | {sm['mrr']:.4f} |"
                )

        md.extend(
            [
                "",
                "## 3. End-to-End Multi-Agent & Cost Governance Metrics",
                "",
                "| Metric | Value |",
                "| :--- | :---: |",
                f"| Citation Accuracy | {citation_acc:.2%} |",
                f"| Compliance Verdict Accuracy | {verdict_acc:.2%} |",
                f"| Unanswerable Abstention Accuracy | {refusal_acc:.2%} |",
                f"| Sandbox SQL/Log Diagnostics Success | {sandbox_acc:.2%} |",
                f"| Hybrid Workflow Accuracy (SQL + Cite) | {hybrid_acc:.2%} |",
                f"| Tiered Routing Cost Savings (vs Always-Reasoning) | {cost_stats['routing_savings_pct']:.2f}% |",
                f"| Total LLM Calls | {cost_stats['total_calls']} |",
                f"| P50 / P95 LLM Call Latency | {cost_stats['p50_latency_ms']:.2f} / {cost_stats['p95_latency_ms']:.2f} ms |",
                "",
            ]
        )

        json_target.parent.mkdir(parents=True, exist_ok=True)
        md_target.parent.mkdir(parents=True, exist_ok=True)
        json_target.write_text(json.dumps(report, indent=2), encoding="utf-8")
        md_target.write_text("\n".join(md), encoding="utf-8")
        return report
    finally:
        settings.llm_mode = prev_mode


def run_evaluation(
    *,
    ci_gate: bool = False,
    llm_mode: str | None = None,
    limit: int | None = None,
    out_md: Path | None = None,
    out_json: Path | None = None,
    verbose: bool = False,
) -> int:
    md_target = out_md or REPORT_MD_PATH
    report = execute_eval_suite(
        llm_mode=llm_mode,
        limit=limit,
        out_md=md_target,
        out_json=out_json,
        verbose=verbose,
    )
    print(md_target.read_text(encoding="utf-8"))

    if ci_gate:
        ab = report["ablation_overall"]
        am = report["agent_metrics"]
        failures = []
        if ab["hybrid"]["recall_at_5"] < 0.90:
            failures.append(f"Hybrid Recall@5 {ab['hybrid']['recall_at_5']} < 0.90")
        if ab["hybrid"]["mrr"] <= ab["bm25"]["mrr"]:
            failures.append(
                f"Hybrid MRR {ab['hybrid']['mrr']} did not outperform BM25 MRR {ab['bm25']['mrr']}"
            )
        if am["citation_accuracy"] < 0.88:
            failures.append(f"Citation Accuracy {am['citation_accuracy']} < 0.88")
        if am["abstention_accuracy"] < 0.90:
            failures.append(f"Refusal Accuracy {am['abstention_accuracy']} < 0.90")
        if am["sandbox_success_rate"] < 1.0:
            failures.append(f"Sandbox Diagnostics Accuracy {am['sandbox_success_rate']} < 1.00")
        if failures:
            print("CI QUALITY GATE FAILED:", "; ".join(failures), file=sys.stderr)
            return 1
        print("CI QUALITY GATE PASSED.")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run SpecGuard-Agent AI Evaluation Suite")
    parser.add_argument(
        "--ci-gate",
        action="store_true",
        help="Fail with exit code 1 if metrics drop below quality gate thresholds.",
    )
    parser.add_argument(
        "--llm-mode",
        choices=["offline", "litellm"],
        default=None,
        help="Override LLM_MODE for this evaluation run.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Run a smaller balanced subset (useful when testing real API keys).",
    )
    parser.add_argument(
        "--out-md",
        type=Path,
        default=None,
        help="Custom output path for the Markdown evaluation report.",
    )
    parser.add_argument(
        "--out-json",
        type=Path,
        default=None,
        help="Custom output path for the JSON evaluation report.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print details for any missed citations, wrong verdicts, abstentions, or SQL errors.",
    )
    args = parser.parse_args()
    raise SystemExit(
        run_evaluation(
            ci_gate=args.ci_gate,
            llm_mode=args.llm_mode,
            limit=args.limit,
            out_md=args.out_md,
            out_json=args.out_json,
            verbose=args.verbose,
        )
    )
