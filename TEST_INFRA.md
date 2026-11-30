# E2E Test Infrastructure (`TEST_INFRA.md`)

## 1. Philosophy & Opaque-Box Contract

This document defines the independent, requirement-driven, **opaque-box** End-to-End (E2E) test suite for **`startup-research-rag` ("Company Brain")**.

- **Requirement-Driven**: Every test derives strictly from `.agents/teamwork/ORIGINAL_REQUEST.md` and `PROJECT.md` (§ Feature Inventory & § Interface Contracts), NOT from internal implementation details.
- **Strictly Opaque-Box**: Tests interact exclusively with **public interfaces**:
  - HTTP REST & SSE APIs (`api.main:app` started in an isolated subprocess via `uvicorn` or `start.py` on an ephemeral `127.0.0.1:<port>`, exercised over real TCP/HTTP).
  - CLI entrypoints & scripts (`start.py`, `pipeline.py`, `ingestion/parse_tabular.py`, `ingestion/build_exam_results.py`, `scripts/sync_gdrive_backup.py`, `scripts/bootstrap_demo_tenant.py`).
  - `INK-Q/agy-fast` plugin runtime (`scripts/install.mjs doctor`, `dist/mcp-server.mjs` JSON-RPC 2.0 stdio in NDJSON & `Content-Length` framing, `dist/session-start.mjs` hook, `--cli` mode, manifests, `~/.gemini/config/config.json`, `.agents/environment.json`).
  - Google Drive read-only verification (`gdrive readonly search/ls/count`) and dry-run CLI validation with a mutation-trapping `PATH` sentinel.
  - Published deliverables & public configuration contracts (`docs/PRD.md`, `docs/TRD.md`, `README.md`, `pyproject.toml`, `uv.lock`, `Dockerfile`, `docker-compose.yml`, `.github/workflows/ci.yml`, `dashboard/`, `mobile/`, `bots/`, `auth/allowlist.json`).
- **Zero White-Box Coupling**: Tests NEVER import internal helper modules (`retrieval.*`, `ingestion.*`, `generation.*`, `auth.*`, `audit.*`) or monkeypatch private module globals.
- **Zero-Mutation & Hermetic Isolation**:
  - Every backend server/CLI test runs with `PROJECT_ROOT=<tmp_path>`, `ENCRYPTION_KEY_PATH=<tmp_path>/.encryption_key`, `ALLOW_EXTERNAL_LLM=0`, and a clean synthetic `auth/allowlist.json` inside `tmp_path`, guaranteeing repo `data/`, `auth/allowlist.json`, `validation_log.md`, and `corpus/out/` are NEVER modified.
  - Every `agy-fast` test sets `AGY_FAST_AUTO_UPDATE=off`, `AGY_FAST_CACHE_DIR=<tmp_path>/agy_cache`, and `AGY_FAST_SPILL=off` to prevent background network/updater activity or writes to `~/.gemini/cache/agy-fast`.
  - Every Google Drive test is **strictly zero-mutation**: `gdrive mutate` is NEVER called; dry-run tests prepend a sentinel `gdrive` wrapper on `PATH` that exits `99` if any `mutate` command is attempted.
  - Offline/deterministic LLM execution uses either a local stdlib `http.server` mock Ollama endpoint (responding to `/api/tags`, `/api/generate`, `/api/chat` in both JSON and NDJSON streaming modes) or an unreachable closed local port to exercise `ExtractiveFallbackProvider`.
- **Honest Acceptance Assertions**: Tests NEVER use tautological assertions (`assert True`), silent `except: pass`, or unconditional `pytest.skip` to hide unimplemented features. Pending milestone deliverables fail with clear, genuine acceptance assertions until implemented.

---

## 2. Test Runner & Custom Marker Registration

Custom tier markers (`tier1`, `tier2`, `tier3`, `tier4`) are registered via `pytest_configure(config)` in `tests/e2e/conftest.py` (`config.addinivalue_line("markers", ...)`) so zero changes to `pytest.ini` or `pyproject.toml` are needed and `--strict-markers` produces zero warnings.

### Canonical Commands
```bash
# Collect all E2E tests (0 errors, 0 warnings)
uv run pytest --collect-only --strict-markers tests/e2e

# Run sequentially by tier (M6 Acceptance Protocol)
uv run pytest tests/e2e -m tier1 -v
uv run pytest tests/e2e -m tier2 -v
uv run pytest tests/e2e -m tier3 -v
uv run pytest tests/e2e -m tier4 -v

# Full E2E suite
uv run pytest tests/e2e -v

# Lint compliance (matches CI ruff.toml)
uv run ruff check tests/e2e
```

> **Note**: Because repository-level `tests/conftest.py` imports `duckdb`, always run collection/execution inside the project environment (`uv run pytest ...`). During pre-`.venv` syntax validation, `python3 -m py_compile tests/e2e/*.py` and `pytest --confcutdir=tests/e2e --collect-only --strict-markers tests/e2e` work with zero third-party imports because `tests/e2e/conftest.py` uses Python 3.12 stdlib only.

---

## 3. Suite Layout & Shared Fixtures (`tests/e2e/`)

| File | Marker | Purpose |
|---|---|---|
| `tests/e2e/__init__.py` | — | Package marker for clean imports |
| `tests/e2e/conftest.py` | Registers `tier1`–`tier4` | Hermetic subprocess server manager (`start_rag_server`), stdlib HTTP + SSE client (`E2EHttpClient`), local mock Ollama server (`MockOllamaServer`), synthetic PII-free corpus generators (MD, CSV, corrupt/valid PDFs, synthetic DuckDB seeder), `agy-fast` hermetic env helper, mutation-trapping `fake_gdrive` helper, and `audit.jsonl` hash-chain verifier |
| `tests/e2e/test_tier1_features.py` | `@pytest.mark.tier1` | Per-feature acceptance tests covering ALL 15 features from `PROJECT.md` (>= 5 tests per major requirement area) |
| `tests/e2e/test_tier2_boundaries.py` | `@pytest.mark.tier2` | Boundary, corner, negative, security, and robustness tests (SQLi, path traversal, auth/cross-tenant isolation, 413/empty/corrupt uploads, double negation, word boundaries, zero-result abstention, non-loopback guard, `ALLOW_EXTERNAL_LLM=0`, malformed MCP/`SessionStart`/CLI inputs) |
| `tests/e2e/test_tier3_combinations.py` | `@pytest.mark.tier3` | Pairwise cross-feature interaction tests (upload→index→hybrid query, CSV/MD tabular→negation+`debug_sql`, tenant→scoped key→query→`audit.jsonl`→scorecard, extractive fallback+SSE `/query/stream`, delete/reindex→cache invalidation, `TABULAR→FACT` fallback, CLI→API continuity, `agy-fast`+PRD/TRD) |
| `tests/e2e/test_tier4_scenarios.py` | `@pytest.mark.tier4` | >= 8 realistic multi-step end-user startup scenarios exercising full workflows end to end |

### Core Fixtures Provided by `tests/e2e/conftest.py`
1. **`mock_ollama_server`**: Ephemeral localhost `ThreadingHTTPServer` implementing `/api/tags`, `/api/generate`, and `/api/chat` (both blocking JSON and streaming NDJSON) with deterministic grounded responses echoing context tokens and recording all outbound requests for zero-egress & prompt-PII inspection.
2. **`closed_local_port`**: Guaranteed closed ephemeral `127.0.0.1` port so offline/fallback tests fail fast (`<50 ms`, connection refused) without 10 s hangs.
3. **`isolated_project_root`**: Creates a fresh `tmp_path` containing `data/tenants/`, `data/staging/`, clean synthetic `auth/allowlist.json` (zero real PII), and optional `auth/api_keys.json` (admin + tenant-scoped keys).
4. **`rag_server_factory`**: Launches `[sys.executable, "-m", "uvicorn", "api.main:app", "--host", "127.0.0.1", "--port", str(port)]` with `PYTHONPATH=<repo_root>`, `PROJECT_ROOT=<isolated_root>`, `ENCRYPTION_KEY_PATH=<isolated_root>/.encryption_key`, `ALLOW_EXTERNAL_LLM=0`, `OLLAMA_BASE_URL=<mock_or_closed>`, `API_TIMEOUT=5`, plus caller env overrides. Polls `GET /health` until `200 {"status": "ok"}`, returns an `E2EHttpClient` handle + `isolated_root` path + server logs, and guarantees `SIGTERM` → `SIGKILL` cleanup on teardown.
5. **`synthetic_corpus_factory`**: Dynamically creates PII-free synthetic Markdown policies, CSV/Markdown exam & fee tables (synthetic roll numbers `9990000000001..5`, mixed `PASS`/`FAIL`/`FF`/`AB`/`AU` grades, departments `CSE`/`EXTC`), corrupt 0-byte/garbage PDFs, oversized payloads, and copies lightweight real PDFs from `corpus/out/` into `tmp_path`.
6. **`fake_gdrive_guard`**: Creates an executable `tmp_path/fake_bin/gdrive` wrapper that logs every invocation and exits `99` immediately if `mutate` is ever passed.

---

## 4. Feature Inventory → 4-Tier Coverage Matrix

Every feature in `PROJECT.md § Feature Inventory` (Features #1 through #15) is mapped to explicit tests across Tiers 1–4:

| # | Feature (`PROJECT.md`) | Tier 1 (Features) | Tier 2 (Boundaries) | Tier 3 (Combinations) | Tier 4 (Scenarios) |
|---|---|---|---|---|---|
| 1 | `INK-Q/agy-fast` Global Auto-Run Install | Manifests + config + `.agents/environment.json`, `doctor`, MCP NDJSON `initialize`/`tools/list`/`batch_search`, MCP `Content-Length` + `quick_outline`, `SessionStart` (`<=1500` B), `--cli search` | Malformed/empty `SessionStart` fail-open, plugin-dir `cwd` guard, MCP `-32700`/`-32601`/`-32602`, invalid `--cli` args, git write allowlist rejection | `agy-fast --cli search` over `docs/PRD.md` & `docs/TRD.md` | Scenario 5 (`agy-fast` + DevBox Workflow) |
| 2 | Google Drive Initial Repo Copy & Sync Script | `sync_gdrive_backup.py` exists & `--help`, `--dry-run` zero-mutation guard, `gdrive readonly` folder + `.bundle`/`.zip` + tree, non-trivial item count | Invalid CLI flags zero-mutation, missing/unauthenticated `gdrive` clean error handling | Backup dry-run + PRD/TRD & git cleanliness check | Scenario 8 (Google Drive Backup & DR Verification) |
| 3 | Local Multi-Stack Dev Env Bootstrap | `.venv` + `pytest`, `dashboard/node_modules`, `flutter` toolchain, `corpus/out/` 47 PDFs, `pyproject.toml` + `uv.lock` | Subprocess isolation leaves repo clean | Bootstrap + CLI pipeline + API query | Scenario 5 & Scenario 10 |
| 4 | Startup-Level PRD (`docs/PRD.md`) | Exists & substantive (no placeholders), personas/JTBD/P0-P2/routes/SLAs/DPDP/pricing/KPIs/roadmap/risks, internal links resolve | No hardcoded secrets or personal PII in PRD | `agy-fast` search over PRD + README cross-link | Scenario 6 (Startup Docs & Release Gate) |
| 5 | Startup-Level TRD (`docs/TRD.md`) | Exists & substantive with tables + architecture diagram, schemas/RRF/providers/adapters/threat model/21-check audit/multi-surface/CI/benchmark, links resolve | No hardcoded secrets or personal PII in TRD | PRD ↔ TRD contract alignment + `README.md` links | Scenario 6 (Startup Docs & Release Gate) |
| 6 | Query Polarity & Synonym Normalization | Negated pass/fail count (`"did not pass"`, `"failed"`, `"not cleared"`), synonym `"paper"→"subject"`, `"scoring >= N"`, word boundary `"top "` vs `"laptop "`/`"desktop "` | Double negation (`"not failed"`), mixed-case/punctuation edge queries, `"desktop"`/`"laptop"` non-tabular routing | CSV/MD upload → negated tabular query + `debug_sql` | Scenario 2 (Registrar Exam Audit Workflow) |
| 7 | Tabular Engine Hardening & Sentinel-Free Fallback | Structured tabular response with `debug_sql`, `original_qtype`, `sources`, `TABULAR→FACT` fallback on miss/no-db, SQL allowlist & row limit enforcement, deterministic roll match | SQL injection payloads (`DROP TABLE`, `UNION SELECT`, stacked `;`), out-of-domain tabular queries, missing DuckDB graceful fallback | Tabular miss → `TABULAR→FACT` fallback preserving `original_qtype` & `sources` | Scenario 2 & Scenario 3 |
| 8 | Hybrid Dense + Sparse BM25/FTS5 Search & Reranker | `bm25.sqlite` (`chunks_fts`) creation, exact rare-token lexical recall + dense semantic recall, `HYBRID_SEARCH_ENABLED` & `RRF_K`, cache invalidation on corpus update | Zero-result / unrelated query strict abstention, special FTS5 punctuation tokens (`"foo:bar (baz)*"`) | Upload → live index (FAISS + BM25) → hybrid query + citations | Scenario 1 & Scenario 10 |
| 9 | Pluggable LLM Provider Abstraction & Streaming | `OllamaProvider` via mock Ollama, `ExtractiveFallbackProvider` offline grounded synthesis + `provider` field, `POST /query/stream` SSE (`metadata`, `token`, `done`), `ALLOW_EXTERNAL_LLM=0` gate | External LLM blocked when `ALLOW_EXTERNAL_LLM=0` (even if API key set), unreachable Ollama offline fallback without 500, SSE error event on bad input | Offline `ExtractiveFallbackProvider` + `POST /query/stream` SSE | Scenario 4 (Offline DR & SSE Streaming) |
| 10 | Unified Ingestion Pipeline & Live `/upload` Indexing | `POST /upload` → `POST /upload/{id}/process` → `GET /upload/{id}/status` with `stages` dict, canonical `manifest.db` schema, dead `ingestion/pipeline.py` & `*_temp.py` removed, `validation_log.md` untouched, CLI `pipeline.py` idempotent | Empty upload, corrupt PDF/binary upload (`FAILED` status, batch survives), oversized upload `413`, path traversal filename/tenant/upload_id `400`, empty raw dir | Upload → full index → immediate query & delete/reindex → cache invalidation; CLI `pipeline.py` → API `/query` | Scenario 1 & Scenario 7 |
| 11 | Entity Extraction, Community Summaries & Pluggable Adapters | `GenericTabularAdapter` CSV & Markdown table ingestion, `parse_tabular.py --help` CLI parameterized, `build_exam_results.py` populates `department` & `FF`-only `is_fail`, `bootstrap_demo_tenant.py` CLI on `corpus/out/`, no `"student"` exclusion in entity extraction | Missing `tabular.duckdb` clean failure in `build_exam_results.py`, malformed CSV/MD rows routed to `needs_review` | CSV/MD upload + `build_exam_results.py` + `/review` resolution + `/audit/run` | Scenario 2, Scenario 7 & Scenario 10 |
| 12 | Security Hardening, Hash-Chained Audit Log & Live 21-Check Audit Engine | `REQUIRE_API_KEY=1` + scoped `X-API-Key` (`admin` vs `tenant`), hash-chained `data/audit.jsonl` middleware, live 21-check `/audit/run` + `/audit/stream` + `/audit/scorecard` (`sum(weights)==1.0`), `POST /tenants`, `DELETE /documents`, `POST /documents/{t}/reindex`, `POST /review/{t}/{id}/resolve`, `auth/allowlist.json` zero PII, `keep_pickle=False`, env-configurable CORS | Non-loopback `start.py --host 0.0.0.0` refused without `REQUIRE_API_KEY=1`, `REQUIRE_API_KEY=1` with no keys `500`, missing/bad key `401`, cross-tenant/IDOR `403`, audit log tamper detection | Tenant create → scoped key → query → `audit.jsonl` hash-chain verify → live `/audit/scorecard`; CORS preflight + auth | Scenario 3 & Scenario 9 |
| 13 | Dashboard / Web PWA Startup Upgrade | `NEXT_PUBLIC_API_BASE` env config, no hardcoded Ollama URL, live `/tenants` fetch (no hardcoded dropdowns), SSE `/query/stream` client, shared `<DataTable>`, upload `stages` UI, doc delete/reindex & review resolve controls, zero committed personal names | TypeScript/lint configuration validity & no hardcoded localhost-only secrets | Dashboard API contract ↔ live FastAPI endpoints | Scenario 1 & Scenario 6 |
| 14 | Mobile (Flutter) & Bots Parity & Hardening | Flutter `LocalRetriever` wires `graph_edges` (`LOCAL` route), negation/synonym/word-boundary parity, data-driven `curated_answers`, Telegram & WhatsApp bots env-configurable `API_URL` + `X-API-Key` forwarding + zero hardcoded `ADMIN_ID`/PII | Zero committed phone numbers/admin IDs in `bots/` and `mobile/test/`, Flutter test suite passes when environment ready | Bot `X-API-Key` contract ↔ live API auth gate | Scenario 3 & Scenario 6 |
| 15 | Packaging, Docker, CI & Docs Hygiene | `pyproject.toml` + `uv.lock` declare `pytest-asyncio` & `reportlab`, `ci.yml` has no temporary `uv pip install` workaround, `Dockerfile` uses `python:3.12-slim` + `uv`, `docker-compose.yml` has `healthcheck`, `README.md` links PRD/TRD, zero broken zero-test `tests/test_*.py` scripts | Valid TOML/YAML parsing for all manifests & workflows; zero real student names in `tests/test_*.py` | CI/Docker/packaging + PRD/TRD + `README.md` release readiness | Scenario 6 (Startup Docs & Release Gate) |

---

## 5. Verification & Gate Criteria

Before publishing `TEST_READY.md`, this test suite MUST pass the full independent verification gate:
1. **Syntax & Lint**: `python3 -m py_compile tests/e2e/*.py` exits `0`; `ruff check tests/e2e` exits `0` (matching repo `ruff.toml`).
2. **Clean Collection**: `pytest --collect-only --strict-markers tests/e2e` (via `uv run pytest` once `.venv` is ready, or `--confcutdir=tests/e2e` prior) exits `0` with zero collection errors and zero unknown-marker warnings across all 4 tiers (`-m tier1`, `-m tier2`, `-m tier3`, `-m tier4`).
3. **Hermetic Execution**: Already-implemented baseline tests pass cleanly; pending M1–M5 tests fail solely with clear acceptance assertions (zero fixture crashes, zero unhandled timeouts, zero leaked subprocesses, zero repo/Drive mutations).
4. **Independent Review & Forensic Audit**: 2 Reviewers (`APPROVE`), 2 Challengers (`APPROVE`), and 1 Forensic Auditor (`CLEAN` — zero tautological assertions, zero skips/stubs, strict opaque-box & scope compliance).
