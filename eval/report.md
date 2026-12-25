# SpecGuard-Agent Automated Evaluation Report

- **Generated:** `2026-12-25T05:42:57.957637+00:00`
- **LLM Mode:** `offline` | **Indexed Chunks:** 39
- **Dataset Size:** 60 cases (40 compliance audit [20 lexical + 20 semantic paraphrase], 10 unanswerable abstention, 8 SQL/log diagnostics, 2 hybrid workflows)

## 1. RAG Retrieval Ablation — Overall (40 Compliance Queries)

| Retrieval Mode | Recall@1 | Recall@3 | Recall@5 | MRR |
| :--- | :---: | :---: | :---: | :---: |
| `bm25` | 90.00% | 92.50% | 95.00% | 0.9175 |
| `dense` | 85.00% | 100.00% | 100.00% | 0.9167 |
| `hybrid_rrf` | 92.50% | 97.50% | 97.50% | 0.9500 |
| `hybrid` | 97.50% | 100.00% | 100.00% | 0.9875 |

## 2. Retrieval Breakdown: Lexical vs. Semantic Paraphrase

| Mode | Lexical Recall@3 | Lexical MRR | Semantic Recall@3 | Semantic MRR |
| :--- | :---: | :---: | :---: | :---: |
| `bm25` | 100.00% | 1.0000 | 85.00% | 0.8350 |
| `dense` | 100.00% | 1.0000 | 100.00% | 0.8333 |
| `hybrid_rrf` | 100.00% | 1.0000 | 95.00% | 0.9000 |
| `hybrid` | 100.00% | 1.0000 | 100.00% | 0.9750 |

## 3. End-to-End Multi-Agent & Cost Governance Metrics

| Metric | Value |
| :--- | :---: |
| Citation Accuracy | 100.00% |
| Compliance Verdict Accuracy | 97.50% |
| Unanswerable Abstention Accuracy | 100.00% |
| Sandbox SQL/Log Diagnostics Success | 100.00% |
| Hybrid Workflow Accuracy (SQL + Cite) | 100.00% |
| Tiered Routing Cost Savings (vs Always-Reasoning) | 49.12% |
| Total LLM Calls | 161 |
| P50 / P95 LLM Call Latency | 0.01 / 0.05 ms |
