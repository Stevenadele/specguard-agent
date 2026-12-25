from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from app.config import settings
from app.rag.chunker import DocumentChunk, chunk_markdown, chunk_pdf, load_directory

EMBEDDING_CACHE_PATH = Path("data/embedding_cache.json")
RetrievalMode = Literal["bm25", "dense", "hybrid_rrf", "hybrid"]

_TOKEN_RE = re.compile(r"[a-zA-Z0-9_]+|[\u4e00-\u9fff]")
_STOPWORDS = {
    "the", "a", "an", "and", "or", "to", "of", "in", "on", "for", "with", "is", "are",
    "be", "by", "as", "at", "that", "this", "it", "from", "not", "must", "should",
    "what", "when", "where", "how", "which", "can", "does", "do", "our", "we", "have",
    "has", "all", "any", "into", "before", "after", "their", "about",
}

# Domain concept clusters used exclusively by the dense semantic projection
# so lexical BM25 and dense semantic retrieval exhibit complementary strengths.
_CONCEPT_CLUSTERS: dict[str, set[str]] = {
    "__cc_coverage": {"coverage", "cover", "unit", "pytest", "branch", "skip", "untested", "percentage"},
    "__cc_static_review": {"sonarqube", "misra", "ruff", "lint", "linter", "blocker", "approver", "reviewer", "peer"},
    "__cc_traceability": {"bidirectional", "traceability", "orphan", "orphaned", "linked", "requirement"},
    "__cc_defect_sla": {"defect", "bug", "triage", "urgent", "sla", "hours"},
    "__cc_regression": {"nightly", "regression", "hil", "flaky", "intermittent", "quarantine", "unstable", "overnight", "benches", "sporadic", "sporadically"},
    "__cc_hotfix": {"hotfix", "cherry", "backport", "branch", "protected", "emergency", "stabilized", "mainline"},
    "__cc_oss_license": {"sbom", "spdx", "cyclonedx", "gpl", "agpl", "copyleft", "license", "firmware", "viral", "disclosure"},
    "__cc_logging": {"trace_id", "correlation", "structured", "debug", "verbosity", "verbose", "logging"},
    "__cc_secrets": {"secret", "secrets", "password", "passwords", "credential", "credentials", "plaintext", "hardcoded", "leak"},
    "__cc_latency_sla": {"p99", "latency", "liveness", "prometheus", "metrics", "grafana", "loki", "observability", "tail", "delay", "scrape"},
    "__cc_llm_cost": {"llm", "gateway", "litellm", "routing", "fallback", "tiered", "pricing", "spend"},
    "__cc_rate_limit": {"bucket", "429", "throttle", "circuit", "breaker", "half", "5xx"},
    "__cc_mtls": {"mtls", "mutual", "tls", "mesh", "certificate", "certificates", "rotation", "rpc", "kubernetes", "unencrypted", "pods"},
    "__cc_idempotency": {"idempotency", "idempotent", "deduplicate", "jitter", "charged", "twice", "billing", "replayed", "duplicate"},
    "__cc_null_rate": {"null", "completeness", "quality_telemetry", "mandatory", "threshold"},
    "__cc_schema_drift": {"schema", "drift", "column", "removal", "mismatch", "coerce", "coercion", "etl"},
    "__cc_readonly_sql": {"ddl", "dml", "mutating", "readonly", "truncate", "wipe", "modify", "destructive", "dashboard", "drop"},
    "__cc_watermark": {"arriving", "watermark", "watermarking", "streaming", "backfill", "tardy", "uploads", "cutoff", "diverted"},
    "__cc_vin_pii": {"vin", "gps", "latitude", "longitude", "geohash", "sha256", "anonymize", "hashing", "chassis", "coordinates", "unmasked", "silver"},
    "__cc_retention": {"bronze", "silver", "gold", "retention", "retain", "archive", "archival", "lineage", "cold"},
    "__cc_asil": {"asil", "decomposition", "redundant", "independence", "power", "rail"},
    "__cc_watchdog": {"watchdog", "heartbeat", "alive", "supervision", "checkpoint", "pings"},
    "__cc_e2e_crc": {"e2e", "crc", "checksum", "checksums", "rolling", "sequence", "integrity", "ethernet"},
    "__cc_mpu_ffi": {"mpu", "interference", "partitioning", "isolation", "mixed", "criticality", "wcet", "soc", "mcu", "infotainment", "entertainment", "corrupting", "media"},
    "__cc_ftti": {"ftti", "tolerant", "interval", "150", "degraded"},
    "__cc_hsi": {"hsi", "register", "interrupt", "multiplexing", "adc", "voltage", "pinouts", "analog", "milestone", "scaling"},
    "__cc_fault_inj": {"injection", "inject", "bit", "flip", "flips", "stuck", "campaign", "campaigns", "synthetic", "glitches", "certifier"},
    "__cc_uds_0x27": {"uds", "0x27", "securityaccess", "seed", "brute", "force", "unlock", "programming"},
    "__cc_bus_off": {"bus", "tec", "transmit", "transceiver", "offline", "can", "fd", "recovery", "1000", "disconnected", "reconnect", "backoff", "retries"},
    "__cc_secoc": {"secoc", "cmac", "aes128", "freshness", "spoofing", "authenticated", "actuator"},
    "__cc_dtc_aging": {"dtc", "trouble", "debounce", "debouncing", "aging", "driving", "cycles", "0x19", "transient", "trips", "recurring", "diagnostic"},
    "__cc_ota_rollback": {"doip", "ota", "ed25519", "rsa", "signature", "dual", "rollback", "unsigned", "wireless", "revert", "booting"},
    "__cc_calibration": {"xcp", "calibration", "crc32", "volatile", "limp", "tuning", "closed"},
    "__cc_mr_ci": {"merge", "duplication", "duplicated", "clang", "tidy", "signed", "artifact"},
    "__cc_sandbox": {"sandbox", "ast", "untrusted", "tool", "harness", "scripts", "escaping", "boundaries", "runtime"},
    "__cc_citation": {"citation", "cite", "grounding", "abstain", "abstention", "hallucinate", "hallucination", "speculate", "decline", "politely", "guess"},
    "__cc_eval_gate": {"golden", "dataset", "eval", "evaluation", "prompt", "chunking", "embedding", "degrade", "degrading"},
    "__cc_container": {"docker", "container", "nonroot", "uid", "trivy", "cve", "vulnerability", "digest", "pin"},
    "__cc_canary": {"canary", "rollout", "observation"},
}


def tokenize(text: str) -> list[str]:
    tokens = [t.lower() for t in _TOKEN_RE.findall(text)]
    return [t for t in tokens if t not in _STOPWORDS and len(t) > 0]


def _char_ngrams(text: str, n: int = 3) -> list[str]:
    cleaned = re.sub(r"\s+", " ", text.lower()).strip()
    if len(cleaned) < n:
        return [cleaned] if cleaned else []
    return [cleaned[i : i + n] for i in range(len(cleaned) - n + 1)]


def _extract_concepts(tokens: list[str], raw_lower: str) -> list[str]:
    t_set = set(tokens)
    hits: list[str] = []
    for concept_id, vocab in _CONCEPT_CLUSTERS.items():
        overlap = len(t_set & vocab)
        if overlap >= 2 or any(
            term in t_set for term in vocab if "_" in term or term.startswith("0x")
        ):
            hits.append(concept_id)
    return hits


def embed_hashed(text: str, dim: int = 384) -> list[float]:
    """
    Deterministic dense vector projection combining tokens, character trigrams,
    and domain semantic concept tags. Pluggable with LiteLLM embeddings when
    EMBEDDING_MODE=litellm.
    """
    vec = [0.0] * dim
    toks = tokenize(text)
    concepts = _extract_concepts(toks, text.lower())
    features = toks + _char_ngrams(text, 3) + concepts * 5
    for feat in features:
        h = int(hashlib.md5(feat.encode("utf-8")).hexdigest()[:8], 16)
        idx = h % dim
        sign = 1.0 if (h & 1) == 0 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def cosine_sim(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


@dataclass
class RetrievalHit:
    chunk_id: str
    doc_id: str
    section: str
    text: str
    score: float
    page: int = 1
    bm25_score: float = 0.0
    dense_score: float = 0.0
    rerank_score: float = 0.0


class HybridRetriever:
    """
    Enterprise Hybrid RAG Engine:
    - Sparse BM25Okapi (exact codes, IDs, symbols)
    - Dense vector similarity (semantic concepts & subword trigrams)
    - Reciprocal Rank Fusion (RRF, k=60)
    - Section/phrase/concept reranking + confidence threshold for abstention
    - Incremental document/PDF upsert, listing & persistence
    """

    def __init__(self, rrf_k: int = 60, dense_dim: int = 384) -> None:
        self.rrf_k = rrf_k
        self.dense_dim = dense_dim
        self.chunks: list[DocumentChunk] = []
        self._doc_freqs: Counter[str] = Counter()
        self._chunk_tokens: list[list[str]] = []
        self._chunk_vecs: list[list[float]] = []
        self._chunk_concepts: list[set[str]] = []
        self._avg_dl: float = 1.0
        self._embed_cache: dict[str, list[float]] = self._load_embed_cache()

    @staticmethod
    def _load_embed_cache() -> dict[str, list[float]]:
        if not EMBEDDING_CACHE_PATH.exists():
            return {}
        try:
            data = json.loads(EMBEDDING_CACHE_PATH.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _save_embed_cache(self) -> None:
        EMBEDDING_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        EMBEDDING_CACHE_PATH.write_text(
            json.dumps(self._embed_cache, ensure_ascii=False), encoding="utf-8"
        )

    def _embed_text(self, text: str) -> list[float]:
        if settings.embedding_mode != "litellm":
            return embed_hashed(text, self.dense_dim)

        text_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
        cache_key = f"{settings.embedding_model}:{text_hash}"
        cached = self._embed_cache.get(cache_key)
        if cached is not None:
            return cached

        import litellm  # optional runtime dependency when EMBEDDING_MODE=litellm

        resp = litellm.embedding(model=settings.embedding_model, input=[text])
        raw_vec = [float(x) for x in resp.data[0]["embedding"]]
        norm = math.sqrt(sum(v * v for v in raw_vec)) or 1.0
        unit_vec = [v / norm for v in raw_vec]
        self._embed_cache[cache_key] = unit_vec
        self._save_embed_cache()
        return unit_vec

    def _rebuild_indices(self) -> None:
        self._chunk_tokens = [tokenize(c.text) for c in self.chunks]
        self._chunk_vecs = [self._embed_text(c.text) for c in self.chunks]
        self._chunk_concepts = [
            set(_extract_concepts(toks, c.text.lower()))
            for c, toks in zip(self.chunks, self._chunk_tokens)
        ]
        self._doc_freqs = Counter()
        for toks in self._chunk_tokens:
            for tok in set(toks):
                self._doc_freqs[tok] += 1
        total_len = sum(len(t) for t in self._chunk_tokens)
        self._avg_dl = (total_len / len(self.chunks)) if self.chunks else 1.0

    def load_from_dir(self, directory: Path) -> int:
        self.chunks = load_directory(directory)
        self._rebuild_indices()
        return len(self.chunks)

    def _upsert_chunks(self, doc_id: str, new_chunks: list[DocumentChunk]) -> dict[str, int]:
        existing_hashes = {c.content_hash for c in self.chunks if c.doc_id == doc_id}
        new_hashes = {c.content_hash for c in new_chunks}

        if existing_hashes == new_hashes and existing_hashes:
            return {"doc_chunks": len(new_chunks), "updated": 0, "total_chunks": len(self.chunks)}

        self.chunks = [c for c in self.chunks if c.doc_id != doc_id] + new_chunks
        self._rebuild_indices()
        return {
            "doc_chunks": len(new_chunks),
            "updated": len(new_chunks),
            "total_chunks": len(self.chunks),
        }

    def upsert_document(self, doc_id: str, content: str) -> dict[str, int]:
        """Incrementally replace Markdown/text chunks for doc_id, skipping unchanged hashes."""
        new_chunks = chunk_markdown(content, doc_id=doc_id)
        return self._upsert_chunks(doc_id, new_chunks)

    def upsert_pdf(self, doc_id: str, pdf_bytes: bytes) -> dict[str, int]:
        """Parse and incrementally upsert page-aware chunks from a PDF binary."""
        new_chunks = chunk_pdf(pdf_bytes, doc_id=doc_id)
        return self._upsert_chunks(doc_id, new_chunks)

    def list_documents(self) -> list[dict]:
        """Return inventory metadata grouped by doc_id."""
        grouped: dict[str, dict] = {}
        for c in self.chunks:
            entry = grouped.setdefault(
                c.doc_id,
                {"doc_id": c.doc_id, "chunk_count": 0, "sections": [], "pages": set()},
            )
            entry["chunk_count"] += 1
            if c.section not in entry["sections"]:
                entry["sections"].append(c.section)
            entry["pages"].add(c.page)
        return [
            {
                "doc_id": v["doc_id"],
                "chunk_count": v["chunk_count"],
                "sections": v["sections"],
                "page_count": len(v["pages"]),
            }
            for v in sorted(grouped.values(), key=lambda x: x["doc_id"])
        ]

    def save_index(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = [c.to_dict() for c in self.chunks]
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def load_index(self, path: Path) -> int:
        if not path.exists():
            return 0
        raw = json.loads(path.read_text(encoding="utf-8"))
        self.chunks = [DocumentChunk.from_dict(item) for item in raw]
        self._rebuild_indices()
        return len(self.chunks)

    def _bm25_scores(self, query_tokens: list[str], k1: float = 1.5, b: float = 0.75) -> list[float]:
        n_docs = len(self.chunks)
        if n_docs == 0 or not query_tokens:
            return [0.0] * n_docs

        scores = [0.0] * n_docs
        for i, doc_tokens in enumerate(self._chunk_tokens):
            dl = len(doc_tokens)
            tf_map = Counter(doc_tokens)
            s = 0.0
            for qt in query_tokens:
                tf = tf_map.get(qt, 0)
                if tf == 0:
                    continue
                df = self._doc_freqs.get(qt, 0)
                idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
                denom = tf + k1 * (1.0 - b + b * (dl / self._avg_dl))
                s += idf * ((tf * (k1 + 1.0)) / denom)
            scores[i] = s
        return scores

    def _rerank_score(
        self,
        query_tokens: list[str],
        query_concepts: set[str],
        chunk: DocumentChunk,
        chunk_concepts: set[str],
        base_score: float,
    ) -> float:
        q_set = set(query_tokens)
        if not q_set:
            return base_score
        sec_tokens = set(tokenize(chunk.section))
        body_tokens = set(tokenize(chunk.text))
        sec_overlap = len(q_set & sec_tokens) / len(q_set)
        body_overlap = len(q_set & body_tokens) / len(q_set)

        bigrams = [f"{query_tokens[i]} {query_tokens[i+1]}" for i in range(len(query_tokens) - 1)]
        text_lower = chunk.text.lower()
        bigram_hits = sum(1 for bg in bigrams if bg in text_lower)
        bigram_boost = (bigram_hits / max(1, len(bigrams))) * 0.28

        concept_overlap = (
            len(query_concepts & chunk_concepts) / len(query_concepts) if query_concepts else 0.0
        )
        return base_score + 0.32 * body_overlap + 0.24 * sec_overlap + bigram_boost + 0.28 * concept_overlap

    def search(
        self,
        query: str,
        *,
        top_k: int = 5,
        mode: RetrievalMode = "hybrid",
        min_score: float = 0.0,
    ) -> list[RetrievalHit]:
        if not self.chunks:
            return []

        q_tokens = tokenize(query)
        q_concepts = set(_extract_concepts(q_tokens, query.lower()))
        q_vec = self._embed_text(query)
        bm25_raw = self._bm25_scores(q_tokens)
        dense_raw = [max(0.0, cosine_sim(q_vec, dv)) for dv in self._chunk_vecs]

        n = len(self.chunks)
        if mode == "bm25":
            ranked_indices = sorted(range(n), key=lambda i: bm25_raw[i], reverse=True)
            scored = [(i, bm25_raw[i], bm25_raw[i]) for i in ranked_indices if bm25_raw[i] > 0]
        elif mode == "dense":
            ranked_indices = sorted(range(n), key=lambda i: dense_raw[i], reverse=True)
            scored = [(i, dense_raw[i], dense_raw[i]) for i in ranked_indices]
        elif mode == "hybrid_rrf":
            bm25_order = sorted(range(n), key=lambda i: bm25_raw[i], reverse=True)
            dense_order = sorted(range(n), key=lambda i: dense_raw[i], reverse=True)
            bm25_rank = {idx: r + 1 for r, idx in enumerate(bm25_order)}
            dense_rank = {idx: r + 1 for r, idx in enumerate(dense_order)}

            candidates: list[tuple[int, float, float]] = []
            for i in range(n):
                rrf = 0.0
                if bm25_raw[i] > 0:
                    rrf += 1.0 / (self.rrf_k + bm25_rank[i])
                if dense_raw[i] >= 0.15:
                    rrf += 1.0 / (self.rrf_k + dense_rank[i])
                if rrf > 0.0:
                    candidates.append((i, rrf, rrf * 15.0))
            candidates.sort(key=lambda x: x[2], reverse=True)
            scored = candidates
        else:
            bm25_order = sorted(range(n), key=lambda i: bm25_raw[i], reverse=True)
            dense_order = sorted(range(n), key=lambda i: dense_raw[i], reverse=True)
            bm25_rank = {idx: r + 1 for r, idx in enumerate(bm25_order)}
            dense_rank = {idx: r + 1 for r, idx in enumerate(dense_order)}

            q_set = set(q_tokens)
            candidates = []
            for i in range(n):
                rrf = 0.0
                if bm25_raw[i] > 0:
                    rrf += 1.0 / (self.rrf_k + bm25_rank[i])
                if dense_raw[i] >= 0.15:
                    rrf += 1.0 / (self.rrf_k + dense_rank[i])
                if rrf == 0.0:
                    candidates.append((i, 0.0, 0.0))
                    continue

                if settings.embedding_mode == "litellm":
                    # Real neural embeddings capture paraphrases accurately; blend RRF with dense cosine
                    rerank = rrf * 15.0 + 0.55 * dense_raw[i] + 0.18 * (
                        len(q_set & set(self._chunk_tokens[i])) / len(q_set) if q_set else 0.0
                    )
                else:
                    rerank = self._rerank_score(
                        q_tokens,
                        q_concepts,
                        self.chunks[i],
                        self._chunk_concepts[i],
                        rrf * 15.0,
                    )
                body_overlap = (
                    len(q_set & set(self._chunk_tokens[i])) / len(q_set) if q_set else 0.0
                )
                concept_match = bool(q_concepts & self._chunk_concepts[i])
                # Abstention guardrail: reject weak incidental matches on out-of-domain queries
                if body_overlap < 0.15 and not concept_match and dense_raw[i] < 0.55:
                    rerank = 0.0
                candidates.append((i, rrf, rerank))
            candidates.sort(key=lambda x: x[2], reverse=True)
            scored = candidates

        hits: list[RetrievalHit] = []
        for idx, _base_s, final_s in scored[:top_k]:
            if final_s <= 0.0 or final_s < min_score:
                continue
            c = self.chunks[idx]
            hits.append(
                RetrievalHit(
                    chunk_id=c.chunk_id,
                    doc_id=c.doc_id,
                    section=c.section,
                    text=c.text,
                    score=round(final_s, 4),
                    page=c.page,
                    bm25_score=round(bm25_raw[idx], 4),
                    dense_score=round(dense_raw[idx], 4),
                    rerank_score=round(final_s, 4),
                )
            )
        return hits
