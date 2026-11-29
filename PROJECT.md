# Project: startup-research-rag ("Company Brain")

## Executive Summary
Elevate `RohanExploit/startup-research-rag` ("Company Brain") to a true startup-grade, private-by-default, multi-surface institutional RAG platform while fulfilling every requirement in `.agents/teamwork/ORIGINAL_REQUEST.md`:
1. Install and globally auto-configure `INK-Q/agy-fast` (v0.3.3) so it runs automatically whenever starting any project.
2. Create a complete Google Drive copy of `startup-research-rag` (`My Drive/startup-research-rag` with lossless git bundle, zip snapshot, and mirrored browsable tree), refreshed upon completion.
3. Develop a startup-level PRD (`docs/PRD.md`) and TRD (`docs/TRD.md`), critiqued and refined via teamwork.
4. Iteratively improve the entire platform to its fullest startup-level potential across retrieval accuracy, hybrid search, pluggable LLM providers/streaming, unified end-to-end ingestion & adapters, security/governance & live audit engine, dashboard/mobile/bots parity, packaging/CI, and full opaque-box + adversarial verification.

## Architecture
- **Global Developer Accelerator Layer**: `INK-Q/agy-fast` v0.3.3 installed at `~/.gemini/config/plugins/agy-fast` (+ global npm bins `agy-fast`/`agy-fast-mcp` + `~/.gemini/config/config.json` enablement + repo `.agents/environment.json` DevBox auto-boot).
- **Backup / Distribution Layer**: Google Drive `My Drive/startup-research-rag` managed by `scripts/sync_gdrive_backup.py` (idempotent checkpointed tree mirror + `.bundle` + `.zip`).
- **Core Backend (Python 3.12 / FastAPI)**:
  - **Config & Security (`config.py`, `auth/`, `utils/`)**: Fail-safe auth on non-loopback binds, scoped tenant API keys (`Principal`), PII redaction & zero-egress default (`ALLOW_EXTERNAL_LLM=0`), Fernet encryption, hash-chained `data/audit.jsonl` middleware.
  - **Ingestion & Adapters (`pipeline.py`, `ingestion/`, `adapters/`, `models/`)**: Unified SQLite `manifest.db`, Docling/pdfplumber parsing, chunking, bulk-PII guard, dense embeddings (`embeddings.npy` + FAISS) + sparse BM25/FTS5 lexical index, checkpointed entity extraction + NetworkX graph + contextual community summaries, pluggable `SourceAdapter` protocol (DBATU PDF + generic CSV/XLSX/Markdown tables) → DuckDB (`tabular.duckdb`, `analytics.duckdb`), live `/upload/{id}/process` full indexing + router cache invalidation.
  - **Retrieval & Routing (`retrieval/`)**: Query polarity & synonym normalizer → 3-layer router (`FACT`, `LOCAL`, `GLOBAL`, `TABULAR`) → Hybrid Dense (FAISS) + Sparse (BM25/FTS5) RRF fusion + optional cross-encoder reranker → deterministic-first tabular engine with structured error types (`TabularResult`) and working `TABULAR→FACT` fallback → bounded LRU router cache & clean HTTP client lifecycle.
  - **Generation & Streaming (`generation/`)**: Pluggable `LLMProvider` (`OllamaProvider`, `OpenAICompatibleProvider` [NVIDIA NIM / Groq / OpenAI], `ExtractiveFallbackProvider` for zero-key/offline deployments) + async SSE streaming (`POST /query/stream`).
  - **Governance & Live Audit (`api/audit_router.py`, `audit/`)**: Real runtime checks across all 21 audits against live subsystems + normalized scorecard weights (`sum == 1.0`).
- **Multi-Surface Clients**:
  - **Operator Console & Mobile Web PWA (`dashboard/`)**: Next.js 16 + React 19 + Tailwind v4 with env-configurable API base, SSE streaming query UI, shared sortable `<DataTable>`, live tenant list & CRUD/re-index controls, honest multi-stage upload progress, review queue actions, and real audit dashboard.
  - **Android App (`mobile/`)**: Flutter offline-first SQLite FTS5 + `graph_edges` hybrid local retriever with backend-matching negation/synonym handling, data-driven curated answers, on-device Gemma + cloud fallback.
  - **Chat Bots (`bots/`)**: Env-configurable Telegram & WhatsApp bots with `X-API-Key` header forwarding and zero committed PII/hardcoded admin IDs.
- **DevEx, Packaging & CI**: Reproducible `pyproject.toml` + `uv.lock` (including `pytest-asyncio`, `reportlab`), `Dockerfile` (`python:3.12-slim` + `uv`), full `docker-compose.yml`, clean CI covering Python + Next.js + Flutter, reproducible `demo_college` tenant bootstrap from committed 47-PDF `corpus/out/`.

## Feature Inventory
Every Survey feature from `explorer_survey_1`, `spec_miner_survey_2`, and `explorer_survey_3` is assigned a milestone (zero unassigned):

| # | Feature | Description | Milestone | Source |
|---|---------|-------------|-----------|--------|
| 1 | `INK-Q/agy-fast` Global Auto-Run Install | Install `agy-fast@0.3.3` to `~/.gemini/config/plugins/agy-fast` + global npm bins + `~/.gemini/config/config.json` enablement + `.agents/environment.json` DevBox auto-boot; pass all 5 live checks (`doctor`, manifests, MCP JSON-RPC, `SessionStart` hook, `--cli`). | M1 | `spec_miner_survey_2` |
| 2 | Google Drive Initial Repo Copy & Sync Script | Create `My Drive/startup-research-rag` with lossless `git bundle`, `.zip` snapshot, and checkpointed mirrored browsable source tree (390 tracked files / 69 subdirs); build reusable `scripts/sync_gdrive_backup.py`. | M1 | `explorer_survey_3` |
| 3 | Local Multi-Stack Dev Env Bootstrap | Provision `.venv` (`uv sync`), `dashboard/node_modules` (`npm ci`), and `mobile` (`flutter pub get`) so all build/test suites run locally. | M1 | `explorer_survey_1`, `explorer_survey_3` |
| 4 | Startup-Level Product Requirements Document (PRD) | Author & teamwork-critique `docs/PRD.md`: personas, JTBD, P0/P1/P2 functional requirements, SLAs, DPDP privacy/compliance, pricing/deployment tiers, KPIs, roadmap, risks. | M2 | `ORIGINAL_REQUEST`, `explorer_survey_1` |
| 5 | Startup-Level Technical Requirements Document (TRD) | Author & teamwork-critique `docs/TRD.md`: architecture, unified schemas, hybrid retrieval/RRF, pluggable LLM/streaming, `SourceAdapter`, threat model, 21-check audit engine, multi-surface contracts, CI/CD, benchmark plan. | M2 | `ORIGINAL_REQUEST`, `explorer_survey_1` |
| 6 | Query Polarity & Synonym Normalization | Fix TABULAR negation polarity inversion (`"did not pass"`, `"failed"`, `"not cleared"`), synonym gaps (`"paper"→"subject"`, `"scoring >= N"`), and word-boundary matching (`"top "` vs `"laptop "`/`"desktop "`). | M3 | `explorer_survey_1` |
| 7 | Tabular Engine Hardening & Sentinel-Free Fallback | Replace truthy error strings in `tabular_queries.py` with structured `TabularResult` so `TABULAR→FACT` fallback works; enforce `config.SQL_ALLOWED_TABLES` & `config.SQL_ROW_LIMIT`; deterministic roll/token match before LLM name match; preserve `original_qtype`, `debug_sql`, and `sources` (including `graph_miss_vector`). | M3 | `explorer_survey_1` |
| 8 | Hybrid Dense + Sparse BM25/FTS5 Search & Optional Reranker | Add SQLite FTS5/BM25 lexical search fused with FAISS dense search via Reciprocal Rank Fusion (`HYBRID_SEARCH_ENABLED`, `RRF_K`), optional config-gated cross-encoder reranker (`RERANK_ENABLED`), corpus-versioned query cache, and clean HTTP client lifecycle. | M3 | `explorer_survey_1` |
| 9 | Pluggable LLM Provider Abstraction & Streaming | Implement `generation/providers.py` (Ollama, OpenAI-compatible NVIDIA/Groq/OpenAI gated by `ALLOW_EXTERNAL_LLM=0`, and deterministic extractive/grounded offline fallback) + async streaming generator for `/query/stream`. | M3 | `explorer_survey_1`, `explorer_survey_3` |
| 10 | Unified Ingestion Pipeline & Live `/upload` Indexing | Unify `manifest.db` schema (`parse.py` canonical), fix `pipeline.py` end-to-end, remove dead `ingestion/pipeline.py` & `*_temp.py` stubs, stop overwriting repo-root `validation_log.md`, wire `/upload/{id}/process` to full parse→chunk→embed→FAISS+BM25→graph/tabular indexing + hot router cache invalidation. | M4 | `explorer_survey_1` |
| 11 | Entity Extraction, Community Summaries & Pluggable Adapters | Fix `extract_entities.py` (remove `"student"` file exclusion, align prompt examples to schema, add per-file checkpoint/resume); enrich `summarize_communities.py` with representative chunk context; add `adapters/base.py` (`SourceAdapter`), CLI-parameterize `parse_tabular.py`, populate `exam_results.department`, add generic CSV/XLSX/Markdown tabular adapter, and `scripts/bootstrap_demo_tenant.py` for 47-PDF `corpus/out/`. | M4 | `explorer_survey_1` |
| 12 | Security Hardening, Hash-Chained Audit Log & Live 21-Check Audit Engine | Enforce non-loopback `REQUIRE_API_KEY` fail-safe in `start.py`, env-configurable CORS, safe `keep_pickle=False` default, scrub personal PII from `auth/allowlist.json`, add append-only hash-chained `data/audit.jsonl` middleware + bounded LRU `routers` cache + `POST /query/stream` SSE endpoint + document/tenant management endpoints; replace mocked checks in `api/audit_router.py` with live runtime checks and fix scorecard weights (`sum == 1.0`). | M4 | `explorer_survey_1` |
| 13 | Dashboard / Web PWA Startup Upgrade | Env-configurable `NEXT_PUBLIC_API_BASE` & Ollama URL, SSE streaming answer UI, live tenant list from `/tenants` (no hardcoded dropdowns), honest multi-stage upload progress, shared sortable `<DataTable>`, document delete/re-index & review approve/reject actions, real audit dashboard. | M5 | `explorer_survey_1` |
| 14 | Mobile (Flutter) & Bots Parity & Hardening | Wire `graph_edges` into Flutter `LocalRetriever` (hybrid LOCAL route), align negation/synonym handling with backend, make curated answers data-driven; parameterize Telegram/WhatsApp bots (`API_URL`, `X-API-Key`, remove hardcoded `ADMIN_ID`/PII). | M5 | `explorer_survey_1` |
| 15 | Packaging, Docker, CI & Docs Hygiene | Declare `pytest-asyncio` and `reportlab` in `pyproject.toml` + `uv.lock` (remove CI workaround); upgrade `Dockerfile` to `python:3.12-slim` + `uv`; modernize `docker-compose.yml` with healthchecks; clean up broken zero-test files; update `README.md` with PRD/TRD & setup links. | M5 | `explorer_survey_1`, `explorer_survey_3` |
| 16 | Independent Opaque-Box E2E Test Suite (Tiers 1–4) | Build requirement-driven opaque-box E2E test infrastructure (`TEST_INFRA.md`) and 4-tier test suite covering all 15 product/system features (`tests/e2e/`), publishing `TEST_READY.md`. | E2E Track | Project Pattern |
| 17 | Final E2E Verification, Tier 5 Adversarial Hardening & Final Drive Sync | Pass 100% of E2E Tiers 1–4 sequentially, execute Tier 5 white-box adversarial Challenger loop until zero gaps remain, re-sync improved repo + PRD/TRD to Google Drive, and re-verify `INK-Q/agy-fast`. | M6 | `ORIGINAL_REQUEST`, Project Pattern |

## Milestones

| # | Name | Scope | Dependencies | Status | Sub-Orch Conv ID |
|---|------|-------|--------------|--------|------------------|
| M1 | `agy-fast` Global Auto-Run, Initial Drive Copy & Env Bootstrap | Features #1, #2, #3 | none | IN_PROGRESS | `04337d9f94f51916d53fd3d39c0ab3fb` |
| M2 | Startup-Level PRD & TRD + Teamwork Critique | Features #4, #5 | none | IN_PROGRESS | `60907f8b0c449bff19dd5a1385028643` |
| M3 | Core RAG Engine: Accuracy, Hybrid Search & Pluggable Providers | Features #6, #7, #8, #9 | M1, M2 | PLANNED | — |
| M4 | End-to-End Ingestion, Adapters, Security, API & Live Audit Engine | Features #10, #11, #12 | M3 | PLANNED | — |
| M5 | Dashboard, Mobile, Bots, Packaging, Docker & CI Modernization | Features #13, #14, #15 | M3 | PLANNED | — |
| E2E | Independent Opaque-Box E2E Test Track (`TEST_INFRA.md` → `TEST_READY.md`) | Feature #16 | none (parallel track; uses `.venv` once M1 completes) | IN_PROGRESS | `eb47c0c73ca95bbf076cb97dd2cdcd68` |
| M6 | Final Milestone: Tiers 1–4 E2E Pass, Tier 5 Adversarial Hardening & Final Drive Sync | Feature #17 | M4, M5, E2E (`TEST_READY.md`) | PLANNED | — |

## Interface Contracts

### 1. `retrieval/normalize.py` ↔ `retrieval/{sql_templates,intent,tabular_queries,router}.py`
- `NormalizedQuery(raw: str, canonical: str, negated: bool, negation_terms: list[str], synonyms_applied: dict[str, str])`
- `normalize_query(question: str) -> NormalizedQuery`
- Guarantee: Negated queries (`"did not pass"`, `"didn't pass"`, `"not passed"`, `"failed"`, `"not cleared"`, `"without"`, `"excluding"`) set `negated=True` and NEVER match positive pass-count templates without flipping polarity (`status="FAIL"`) or delegating safely.

### 2. `retrieval/tabular_queries.py` ↔ `retrieval/router.py`
- `TabularResult(ok: bool, answer: str, sql: str | None = None, row_count: int = 0, error_kind: str | None = None, error_message: str | None = None, allow_fact_fallback: bool = False)`
  - `error_kind` in `{None, "empty_result", "guardrail_rejected", "sql_error", "llm_unavailable", "no_db"}`
  - When `ok=False` and `allow_fact_fallback=True` (e.g., `empty_result`, `llm_unavailable`, `no_db`, or out-of-domain tabular miss), `router.py` triggers `TABULAR→FACT` fallback (when `config.TABULAR_FACT_FALLBACK=1`) while preserving `metadata["original_qtype"] = "TABULAR"` and `metadata["fallback_reason"]`.
- `router.py` returns `(qtype: str, context: str, metadata: dict)` where `metadata` ALWAYS includes `sources: list[dict]`, `original_qtype: str`, `route_trace: list[str]`, and when tabular: `debug_sql: str | None`, `tabular_short_circuit: bool`.

### 3. `retrieval/hybrid_search.py` ↔ `ingestion/vector_store.py` & `retrieval/vector_search.py`
- Per-tenant lexical index at `data/tenants/<tenant_id>/bm25.sqlite` (SQLite FTS5 table `chunks_fts(chunk_id UNINDEXED, source_file, text)`).
- `build_bm25_index(tenant_dir: Path, chunks: list[dict]) -> Path`
- `hybrid_search(tenant_dir: Path, query: str, dense_results: list[dict], top_k: int = 10, rrf_k: int = 60, enabled: bool = True) -> list[dict]`
- Each returned chunk dict preserves `text`, `source_file`, `chunk_id`, `score` (RRF or dense), and optional `rerank_score`.

### 4. `generation/providers.py` ↔ `generation/answer.py` & `api/main.py`
- `class LLMProvider(Protocol)`:
  - `name: str`
  - `async def generate(self, prompt: str, *, system: str | None = None, temperature: float = 0.0, max_tokens: int = 512, num_ctx: int | None = None) -> str`
  - `async def stream(self, prompt: str, *, system: str | None = None, temperature: float = 0.0, max_tokens: int = 512, num_ctx: int | None = None) -> AsyncIterator[str]`
  - `async def health(self) -> dict`
- Implementations: `OllamaProvider`, `OpenAICompatibleProvider` (strictly blocked unless `config.ALLOW_EXTERNAL_LLM=1` and API key set), `ExtractiveFallbackProvider` (deterministic grounded synthesis from retrieved context chunks when no LLM is available, preserving strict institutional abstention).
- `get_provider(provider_name: str | None = None) -> LLMProvider`

### 5. `adapters/base.py` ↔ `ingestion/parse_tabular.py` & `pipeline.py`
- `class SourceAdapter(Protocol)`:
  - `name: str`
  - `def can_handle(self, file_path: Path) -> bool`
  - `def extract_records(self, file_path: Path) -> tuple[list[dict], list[dict]]` (returns `(valid_records, review_records)`)
- Built-in adapters: `DBATUResultPDFAdapter` (`adapters/result_pdf_adapter.py`) and `GenericTabularAdapter` (`adapters/generic_tabular_adapter.py` supporting `.csv`, `.xlsx`, `.md` tables).

### 6. `api/main.py` ↔ `dashboard/` & `bots/`
- Existing endpoints preserved backward-compatibly: `GET /health`, `POST /query`, `GET /admin/status`, `GET /tenants`, `GET /review`, `GET /documents`, `POST /upload`, `POST /upload/{upload_id}/process`, `GET /upload/{upload_id}/status`, `GET /audit/{status,scorecard}`, `POST /audit/run`, `GET /audit/stream`.
- New additive startup endpoints:
  - `POST /query/stream` — SSE stream (`event: metadata`, `event: token`, `event: done`, `event: error`).
  - `POST /tenants` — Create/initialize tenant directory & metadata (`admin` role).
  - `DELETE /documents/{tenant_id}/{filename}` & `POST /documents/{tenant_id}/reindex` — Document lifecycle controls (`admin` role).
  - `POST /review/{tenant_id}/{record_id}/resolve` — Approve/reject quarantined tabular review items (`admin` role).
- `QueryResponse` includes backward-compatible fields plus `debug_sql: str | None`, `original_qtype: str | None`, `provider: str | None`.
- Upload status (`GET /upload/{upload_id}/status`) returns structured `stages: {parse, chunk, embed, index, tabular, graph}` and honest completion status only after indexing + router cache invalidation complete.

### 7. `api/audit_router.py` & `audit/scorecard.py`
- `CATEGORY_WEIGHTS` in both `audit/scorecard.py` and `api/audit_router.py` share a single source of truth summing to `1.00` (within `1e-9`).
- Append-only hash-chained `data/audit.jsonl` written by FastAPI middleware on every request (`timestamp, request_id, method, path, status_code, tenant_id, role, latency_ms, prev_hash, entry_hash`).

## Code Layout
- **Root**: `config.py`, `start.py`, `pipeline.py`, `pyproject.toml`, `uv.lock`, `requirements.txt`, `Dockerfile`, `docker-compose.yml`, `README.md`, `PROJECT.md`, `TEST_INFRA.md`, `TEST_READY.md`
- **Backend**: `api/`, `auth/`, `ingestion/`, `adapters/`, `models/`, `retrieval/`, `generation/`, `audit/`, `scheduler/`, `utils/`, `bots/`, `corpus/`
- **Docs**: `docs/PRD.md`, `docs/TRD.md`, `docs/`
- **Clients**: `dashboard/` (Next.js 16), `mobile/` (Flutter/Dart)
- **Scripts**: `scripts/sync_gdrive_backup.py`, `scripts/bootstrap_demo_tenant.py`, `scripts/`
- **Tests**: `tests/` (unit & integration), `tests/e2e/` (opaque-box E2E Tiers 1–4), `tests/adversarial/` (Tier 5 adversarial hardening tests)
- **Agent Metadata ONLY**: `.agents/teamwork/` (NEVER place source code, tests, or data here); `.agents/environment.json` (DevBox repo environment hook)
