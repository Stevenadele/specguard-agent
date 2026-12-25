# SpecGuard-Agent

![CI](https://github.com/Stevenadele/specguard-agent/actions/workflows/ci.yml/badge.svg)

**Enterprise Document Compliance Audit & Data/Log Diagnostics Multi-Agent Platform**

SpecGuard-Agent is a production-oriented enterprise AI engineering platform built with **LangGraph**, **Hybrid RAG (BM25 + Dense + RRF + Rerank)**, **LiteLLM Multi-Model Tiered Routing**, **Restricted SQL/Python Execution Sandboxes**, **PDF Upload & Incremental Indexing**, an **Interactive Web Workbench**, **FastAPI**, and a **60-Case CI-integrated AI Evaluation Suite**.

It unifies two high-frequency enterprise engineering workflows:
1. **Document & Spec Compliance Auditing**: Evaluates engineering specs, PR summaries, and quality reports against an incrementally updatable knowledge base (`.pdf`, `.md`, `.txt`) with mandatory `[doc_id:section]` citations and out-of-domain abstention guardrails.
2. **Quality Warehouse & CI Log Diagnostics**: Runs validated read-only SQL queries against a quality telemetry warehouse or analyzes CI/ECU error logs inside an AST-guarded, subprocess-isolated Python sandbox.

---

## Architecture

```mermaid
flowchart LR
    Client["Web Workbench / Client / CI"] --> API["FastAPI Microservice"]
    API --> Router["Intent Router Agent (Fast Tier)"]
    Router -->|doc_audit / hybrid| RAG["Hybrid RAG Engine (BM25 + Dense + RRF + Rerank)"]
    RAG --> Audit["Compliance Audit Agent (Reasoning Tier + Citation Guardrail)"]
    Router -->|data_triage / hybrid| Diag["Diagnostics Agent"]
    Audit -->|hybrid| Diag
    Diag --> SQL["Read-Only SQL Sandbox"]
    Diag --> Py["Isolated Python AST Sandbox"]
    Audit --> Synth["Synthesis Agent (Fast Tier)"]
    Diag --> Synth
    Synth --> API
    Router -.-> GW["LiteLLM Gateway + Cost Tracker"]
    Audit -.-> GW
    Diag -.-> GW
    Synth -.-> GW
    GW --> Prom["/metrics (Prometheus / Grafana)"]
```

---

## Key Engineering Highlights

- **Interactive Web Workbench** (`app/web/` served at `http://localhost:8000/`): Zero-build semantic web UI following **Modern Web Guidance** standards (accessible tabbed interface, responsive container-queried tables, and system-aware light/dark theming with manual override). Includes:
  - **Multi-Agent Audit & Triage**: Preset scenarios, visual LangGraph node trace stepper, executive report, and grounded citations.
  - **Sandbox Diagnostics**: 1-click warehouse SQL & ECU/CI log presets with guardrail badges.
  - **Knowledge Base & PDF Upload**: Upload `.pdf`/`.md`/`.txt` specs for page-aware indexing plus a live **side-by-side Hybrid RAG Inspector** (`BM25` vs `Dense` vs `Hybrid RRF+Rerank`).
  - **60-Case AI Eval & LLMOps**: Live KPI dashboard, 4-way retrieval ablation bars/tables, lexical vs. semantic paraphrase breakdown, and tiered cost savings.
- **Expanded Enterprise Knowledge Base** (6 docs, 39 sections): ASPICE SWE.4/SWE.5, Enterprise Logging/API Standards, Quality Data Warehouse Governance, ISO 26262 Functional Safety, AUTOSAR/CAN-FD Diagnostics, and CI/CD & Agent Harness Policy.
- **LangGraph Multi-Agent Orchestration** (`app/agents/graph.py`): Stateful workflow with conditional routing across `route_intent → doc_audit → data_triage → synthesize`, emitting per-node latency, model tier, and USD cost traces.
- **Enterprise Hybrid RAG & PDF Pipeline** (`app/rag/`): Page-aware PDF parsing (`pypdf`), structure-aware Markdown chunking, hash-based incremental upserts, BM25 + semantic concept-projected Dense vector **Reciprocal Rank Fusion (RRF, k=60)**, section/phrase/concept reranking, and confidence-gated abstention.
- **Tiered LLM Routing & Cost Governance** (`app/llm/`): Routes classification/SQL/synthesis to a fast tier and compliance reasoning to a reasoning tier with automatic fallback via **LiteLLM**, Markdown-fence-resilient JSON extraction, and Prometheus `/metrics` export.
- **Defense-in-Depth Execution Sandboxes** (`app/sandbox/`):
  - `SQLSandbox`: Read-only `SELECT`/`WITH` validation, DDL/DML/multi-statement injection blocking, SQLite `mode=ro`, and row limits.
  - `PythonSandbox`: AST static analysis (import whitelist, blocked builtins, dunder escape prevention) and isolated subprocess execution with wall-clock timeouts.

---

## Quickstart

```bash
# 1. Create environment and install dependencies (includes pypdf, python-multipart, litellm, dev tools)
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e ".[dev,llm]"

# 2. Seed sample automotive quality telemetry warehouse
.venv/bin/python scripts/seed_warehouse.py

# 3. Run unit, PDF upload, and sandbox security tests
.venv/bin/pytest -v

# 4. Run 60-case AI evaluation & CI quality gate
.venv/bin/python -m eval.run_eval --ci-gate

# 5. Start FastAPI service + Interactive Web Workbench at http://localhost:8000/
.venv/bin/uvicorn app.api.main:app --reload --port 8000
```

### Running the 60-Case Benchmark Against Real LLMs (LiteLLM)
Copy `.env.example` to `.env`, configure your API key (`OPENAI_API_KEY`, `DEEPSEEK_API_KEY`, `ANTHROPIC_API_KEY`, or `GEMINI_API_KEY`), and run:

```bash
# Full 60-case real LLM evaluation
LLM_MODE=litellm .venv/bin/python -m eval.run_eval --llm-mode litellm

# Quick low-cost smoke test on a balanced subset
LLM_MODE=litellm .venv/bin/python -m eval.run_eval --llm-mode litellm --limit 16
```

### Docker Compose & Pre-built GHCR Image (CD)
```bash
# Run locally with Prometheus monitoring
docker compose up --build

# Or pull the CI/CD-verified image published automatically to GHCR on every push to main
docker run -p 8000:8000 ghcr.io/stevenadele/specguard-agent:latest
```

---

## 60-Case Evaluation Summary (`eval/report.md`)

Dataset: **60 cases** — 40 compliance audits (20 `lexical` + 20 `semantic_paraphrase`), 10 out-of-domain abstentions, 8 SQL/log diagnostics, and 2 hybrid workflows across **39 indexed policy chunks**.

### 1. Retrieval Ablation — Overall (40 Compliance Queries)

| Retrieval Mode | Recall@1 | Recall@3 | Recall@5 | MRR |
| :--- | :---: | :---: | :---: | :---: |
| `bm25` | 90.00% | 92.50% | 95.00% | 0.9175 |
| `dense` | 85.00% | 100.00% | 100.00% | 0.9167 |
| `hybrid_rrf` | 92.50% | 97.50% | 97.50% | 0.9500 |
| **`hybrid` (RRF + Rerank)** | **97.50%** | **100.00%** | **100.00%** | **0.9875** |

### 2. Lexical vs. Semantic Paraphrase Breakdown

| Mode | Lexical R@3 | Lexical MRR | Semantic R@3 | Semantic MRR |
| :--- | :---: | :---: | :---: | :---: |
| `bm25` | 100.00% | 1.0000 | 85.00% | 0.8350 |
| `dense` | 100.00% | 1.0000 | 100.00% | 0.8333 |
| `hybrid_rrf` | 100.00% | 1.0000 | 95.00% | 0.9000 |
| **`hybrid` (RRF + Rerank)** | **100.00%** | **1.0000** | **100.00%** | **0.9750** |

### 3. End-to-End Multi-Agent & Cost Governance

| Metric | Result |
| :--- | :---: |
| Citation Accuracy | 100.00% |
| Compliance Verdict Accuracy | 97.50% |
| Unanswerable Abstention Accuracy | 100.00% |
| Sandbox SQL/Log Diagnostics Success | 100.00% |
| Hybrid Workflow Accuracy (SQL + Cite) | 100.00% |
| Tiered Routing Cost Savings (vs Always-Reasoning) | **48.12%** |

---

## Live Real-World Benchmark (Gemini 3.1 + `gemini-embedding-001`)

Full live report: [`eval/report_gemini_live.md`](eval/report_gemini_live.md) (60 cases, 162 live LiteLLM API calls, `fallback_count = 0`):

- **Prompt v1 → v2 Iteration (16-case smoke):** Added explicit compliance rubric and routing disambiguation, boosting **Verdict Accuracy `37.50% → 100.00%` (+62.50 pp)**, **Citation Accuracy `87.50% → 100.00%`**, and **Hybrid Workflow `0.00% → 100.00%`**, while cutting **P95 latency by 27.3%** (`9,105 → 6,619 ms`).
- **Real 3072-dim Neural RAG Ablation:** `gemini-embedding-001` Dense achieved **`1.0000` MRR** vs BM25 **`0.9175` MRR** (`+0.1650` on semantic paraphrases); `hybrid` RRF+Rerank reached **`0.9625` MRR / `97.50%` Recall@3**.
- **3-Way Cost/Reliability Trade-Off (60 cases):**

| Strategy | Citation Acc | Verdict Acc | Abstention Acc | Total Cost (USD) | P50 / P95 Latency |
| :--- | :---: | :---: | :---: | :---: | :---: |
| All-Flash-Lite (`gemini-3.1-flash-lite`) | 97.50% | 95.00% | 80.00% *(2 OOD misses)* | `$0.0177` | `1,537 / 3,171 ms` |
| **Tiered (Flash-Lite + Pro)** | **97.50%** | **95.00%** | **100.00%** *(0 OOD misses)* | **`$0.3513`** (**-46.87%** vs Pro) | `2,387 / 6,665 ms` |
| Always-Pro Baseline *(same tokens)* | — | — | — | `$0.6611` | — |

---

## API Endpoints

- `GET /` — Interactive Web Workbench
- `GET /health` — Service status, LLM mode, indexed document/chunk counts
- `GET /api/v1/documents` — Indexed document inventory
- `POST /api/v1/documents/ingest` — Incremental Markdown/text upsert
- `POST /api/v1/documents/upload` — Multipart `.pdf`/`.md`/`.txt` upload & page-aware indexing
- `GET /api/v1/rag/compare?q=...&top_k=4` — Live side-by-side `bm25` / `dense` / `hybrid` comparison
- `POST /api/v1/audit` — Compliance audit with `[doc_id:section]` citations
- `POST /api/v1/diagnose` — Warehouse SQL or Python AST log diagnostics
- `POST /api/v1/agent/run` — Auto-routed LangGraph multi-agent execution
- `GET /api/v1/eval/report` & `POST /api/v1/eval/run` — Evaluation report viewer & live runner
- `GET /api/v1/metrics/summary` & `GET /metrics` — Token/cost governance & Prometheus scrape endpoint
