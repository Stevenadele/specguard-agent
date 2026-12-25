# SpecGuard-Agent Live Benchmark Report (Gemini 3.1 + `gemini-embedding-001`)

All metrics below were measured against **live Gemini API endpoints** via LiteLLM using the 60-case Golden Dataset across 39 indexed enterprise policy chunks. No API keys or cached vectors are stored in this repository.

## Configuration
- **Fast Tier:** `gemini/gemini-3.1-flash-lite` (`$0.10 / $0.40` per 1M input/output tokens)
- **Reasoning Tier:** `gemini/gemini-3.1-pro-preview` (`$1.25 / $10.00` per 1M input/output tokens)
- **Neural Embeddings:** `gemini/gemini-embedding-001` (3072-dim unit-normalized cosine vectors)
- **Dataset:** 60 cases — 40 compliance audits (20 lexical + 20 semantic paraphrase), 10 out-of-domain abstentions, 8 SQL/log sandbox diagnostics, 2 hybrid workflows

---

## 1. Prompt Engineering Iteration (16-Case Live Smoke Subset)

Root-cause analysis of v1 failures revealed that `gemini-3.1-pro-preview` conservatively returned `ABSTAIN` on informational policy questions (`Q02`, `Q03`, `Q05`, `Q08`) and `route_intent` misrouted `Q06` into `data_triage` due to the word `"logs"`. Prompt v2 added an explicit evaluation rubric and disambiguated routing definitions:

| Metric (15-case balanced smoke slice) | Prompt v1 | Prompt v2 | Delta |
| :--- | :---: | :---: | :---: |
| Citation Accuracy | 87.50% | **100.00%** | **+12.50 pp** |
| Compliance Verdict Accuracy | 37.50% | **100.00%** | **+62.50 pp** |
| Hybrid Workflow Accuracy (SQL + Cite) | 0.00% | **100.00%** | **+100.00 pp** |
| Unanswerable Abstention Accuracy | 100.00% | **100.00%** | — |
| P95 LLM Call Latency | 9,105 ms | **6,619 ms** | **-27.3%** |

---

## 2. Live 60-Case RAG Retrieval Ablation (`gemini-embedding-001`)

| Retrieval Mode | Recall@1 | Recall@3 | Recall@5 | MRR | Semantic R@3 | Semantic MRR |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `bm25` (Lexical Sparse) | 90.00% | 92.50% | 95.00% | 0.9175 | 85.00% | 0.8350 |
| `dense` (`gemini-embedding-001`, 3072d) | **100.00%** | **100.00%** | **100.00%** | **1.0000** | **100.00%** | **1.0000** |
| `hybrid_rrf` (Unweighted BM25 + Dense RRF) | 92.50% | 97.50% | 97.50% | 0.9458 | 95.00% | 0.8917 |
| `hybrid` (RRF + Dense-Aware Rerank) | 95.00% | 97.50% | 97.50% | 0.9625 | 95.00% | 0.9250 |

**Key Engineering Finding:** On real 3072-dim neural embeddings, in-domain cosine similarity spans `0.69–0.855` while out-of-domain queries sit cleanly at `0.508–0.524`. Plain unweighted RRF allowed lexical noise on `Q36` (the word `"backoff"` matching `Idempotency and Retry Backoff`) to outrank `CAN-FD Bus-Off Recovery Strategy`, highlighting why dense-weighted reranking (`0.9625` MRR, `+0.0450` vs BM25) matters in production.

---

## 3. Model Routing Pareto Comparison (Full 60 Cases, 162 Real API Calls)

| Strategy | Citation Acc | Verdict Acc | **Abstention Acc** | Sandbox / Hybrid | Est. Total Cost | P50 / P95 Latency |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **All-Flash-Lite** (`gemini-3.1-flash-lite`) | 97.50% | 95.00% | 80.00% *(2 hallucinations)* | 100% / 100% | `$0.0177` | `1,537 / 3,171 ms` |
| **Tiered Routing** *(Flash-Lite + Pro)* | **97.50%** | **95.00%** | **100.00%** *(0 hallucinations)* | **100% / 100%** | **`$0.3513`** | `2,387 / 6,665 ms` |
| Always-Pro Baseline *(same tokens)* | — | — | — | — | `$0.6611` | — |

**Tiered Routing Breakdown (`fallback_count = 0`):**
- **Fast Tier** (`gemini-3.1-flash-lite`): 118 calls, 44,046 tokens, **`$0.0136`**
- **Reasoning Tier** (`gemini-3.1-pro-preview`): 44 calls, 54,112 tokens, **`$0.3377`**
- **Net Cost Savings vs Always-Pro Baseline:** **`46.87%`** while eliminating the 20 pp abstention drop seen with All-Flash-Lite.
