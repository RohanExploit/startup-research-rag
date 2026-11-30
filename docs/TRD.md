# Company Brain (`startup-research-rag`) — Technical Requirements Document (TRD)

---

## 1. Document Metadata, Scope & PRD-to-TRD Traceability Matrix

| Field | Value |
|---|---|
| **System Name** | Company Brain (`startup-research-rag`) |
| **Document Type** | Startup-Level Technical Requirements Document (TRD) |
| **Version** | `1.0.0` |
| **Status** | Approved Architecture & Interface Specification |
| **Owner** | Principal Architecture & Engineering Team (`RohanExploit`) |
| **Upstream PRD** | [docs/PRD.md](PRD.md) (`FR-01`..`FR-24`, NFRs & SLAs) |
| **Interface Contracts Source** | [PROJECT.md § Interface Contracts](../PROJECT.md#interface-contracts) (100% verbatim alignment) |
| **Last Updated** | 2026-11-29 |

### Artifact Status Convention
- **`(Existing)`** — Present in the pre-M3 repository codebase (defects and upgrades are noted explicitly).
- **`(Target — M3/M4/M5)`** — New module, endpoint, adapter, schema change, or config knob scheduled in `PROJECT.md` Milestones M3–M5.
- **`[Measured Baseline]`** vs. **`[Target — v1.0]`** — Strictly separates observed system metrics from forward engineering SLAs.

### PRD-to-TRD Traceability Matrix

| PRD ID | Requirement Summary | TRD Section | Primary Modules & Contracts | Milestone |
|---|---|---|---|---|
| `FR-01` | 4-Route Query & Provenance (`sources`, `original_qtype`, `debug_sql`) | §4.2, §4.5, §8.1 | `retrieval/router.py`, `api/main.py` (Contract #2, #6) | M3 / M4 |
| `FR-02` | Dual-Branch Institutional Abstention | §5.3 | `generation/answer.py`, `generation/providers.py (Target — M3)` | M3 |
| `FR-03` | Hybrid Dense+Sparse BM25/FTS5 RRF & Optional Reranker | §3.4, §4.4 | `retrieval/hybrid_search.py (Target — M3)`, `bm25.sqlite` (Contract #3) | M3 |
| `FR-04` | Corpus-Versioned Query Cache & Bounded Router Lifecycle | §4.4, §4.6 | `retrieval/vector_search.py`, `retrieval/router.py`, `api/main.py` | M3 / M4 |
| `FR-05` | Query Polarity, Synonym & Word-Boundary Normalization | §4.1, §4.3 | `retrieval/normalize.py (Target — M3)`, `sql_templates.py`, `router.py` (Contract #1) | M3 |
| `FR-06` | Structured `TabularResult` & `TABULAR→FACT` Fallback | §4.5 | `retrieval/tabular_queries.py`, `retrieval/router.py` (Contract #2) | M3 |
| `FR-07` | Deterministic-First Student Lookup & Disambiguation | §4.5 | `retrieval/tabular_queries.py::get_student_by_name` | M3 |
| `FR-08` | Guarded Text-to-SQL & DBATU Grade Scale (`AB=8.5 PASS`) | §3.2, §4.5 | `retrieval/tabular_queries.py::_sanitize_sql`, `models/grades.py`, `config.py` | M3 |
| `FR-09` | Quarantine Review Queue Resolution | §3.2, §8.1, §8.2 | `POST /review/{tenant_id}/{record_id}/resolve (Target — M4)`, `dashboard/src/app/review/` | M4 / M5 |
| `FR-10` | Pluggable `LLMProvider` w/ Zero-Egress & Extractive Fallback | §5.1 | `generation/providers.py (Target — M3)`, `generation/answer.py` (Contract #4) | M3 |
| `FR-11` | Async SSE Token Streaming (`POST /query/stream`) | §5.2, §8.1 | `api/main.py`, `generation/providers.py (Target — M3)` (Contract #4, #6) | M3 / M4 |
| `FR-12` | Unified `manifest.db` & End-to-End Incremental Pipeline | §3.1, §6.1 | `pipeline.py`, `ingestion/parse.py` (removes dead stubs & `/tmp/manifest.db` bug) | M4 |
| `FR-13` | Honest Multi-Stage Upload Indexing & Hot Cache Invalidation | §6.2, §8.1 | `api/main.py::_process_upload`, `GET /upload/{id}/status` (Contract #6) | M4 / M5 |
| `FR-14` | Checkpointed Entity Graph & Contextual Community Summaries | §3.5, §6.3 | `ingestion/extract_entities.py`, `build_graph.py`, `summarize_communities.py` | M4 |
| `FR-15` | Pluggable `SourceAdapter` (DBATU `department` + CSV/XLSX/MD) | §3.3, §6.4 | `adapters/base.py`, `adapters/result_pdf_adapter.py`, `adapters/generic_tabular_adapter.py (Target — M4)` (Contract #5) | M4 |
| `FR-16` | One-Command `demo_college` Bootstrap (47-PDF KRIET) | §6.5 | `scripts/bootstrap_demo_tenant.py (Target — M4)`, `corpus/out/` | M4 |
| `FR-17` | Multi-Tenant CRUD, Scoped RBAC & Non-Loopback Auth Fail-Safe | §7.2, §8.1 | `start.py`, `auth/api_keys.py`, `api/main.py` (`POST /tenants`), `CORS_ALLOW_ORIGINS` | M4 |
| `FR-18` | PII Role Gate, Bulk-PII Eviction, Fernet `0o600` & Non-Pickle | §3.4, §7.2 | `utils/encryption.py`, `utils/safe_store.py`, `ingestion/embed.py`, `auth/allowlist.json` | M4 |
| `FR-19` | Operator Console Upgrade (Env Base, SSE, Live `/tenants`, `<DataTable>`) | §8.2 | `dashboard/src/lib/api.ts`, `dashboard/src/app/{page,tenants,health}/` | M5 |
| `FR-20` | Doc Delete/Re-Index, Honest Upload & `/m` Web PWA Parity | §8.1, §8.2 | `DELETE /documents/...`, `POST /documents/.../reindex`, `dashboard/src/app/{documents,upload,m}/` | M4 / M5 |
| `FR-21` | Offline Android Parity (`graph_edges`, Negation/SGPA, Data-Driven Curated) | §3.7, §8.3 | `mobile/lib/local/{local_retriever,tabular_queries}.dart`, `demo/curated_answers.dart` | M5 |
| `FR-22` | Hardened Env-Configurable Telegram/WhatsApp Bots & ToS Isolation | §8.4 | `bots/telegram_bot.py`, `bots/whatsapp_bot.py` | M5 |
| `FR-23` | Live 21-Check Audit Runtime & Normalized Scorecard (`sum == 1.00`) | §7.3, §7.4 | `audit/scorecard.py`, `api/audit_router.py`, `dashboard/src/app/audit/` (Contract #7) | M4 / M5 |
| `FR-24` | Append-Only SHA-256 Hash-Chained `data/audit.jsonl` | §3.6, §7.2 | `api/main.py` middleware, `audit/utils/log_inspector.py` (Contract #7) | M4 |

---

## 2. System Architecture & Data Flow Diagrams

### 2.1 Diagram 1 — End-to-End Request & 3-Layer Query Lifecycle

```mermaid
flowchart TD
    Client["Client Surface (Console / PWA / Bots / API)"] --> Auth["Auth & Tenant Guard (X-API-Key -> Principal)"]
    Auth --> AuditIn["Audit Middleware (Start Timer & request_id)"]
    AuditIn --> Norm["Query Normalizer: retrieval/normalize.py (Target - M3)\nNegation Polarity, Synonyms, Word Boundaries"]
    Norm --> L1["Layer 1: Deterministic Regex & Keyword Router"]
    L1 -->|Direct Match| L3["Layer 3: Specialized Store Dispatch"]
    L1 -->|No L1 Match| L2["Layer 2: LLM Classifier via LLMProvider\n(Fallback to FACT on error)"]
    L2 --> L3

    L3 -->|TABULAR| Tab["sql_templates.py (11 Templates) or tabular_queries.py\n(Deterministic Name/Roll -> Guarded Text-to-SQL)"]
    Tab --> TabRes{"TabularResult.ok?"}
    TabRes -->|ok=True| Verbatim["Verbatim Short-Circuit\n(Zero LLM Synthesis + debug_sql)"]
    TabRes -->|ok=False & allow_fact_fallback=True| Fact["FACT Route: Hybrid Dense FAISS + Sparse BM25 RRF\n(Optional Cross-Encoder Reranker)"]

    L3 -->|FACT| Fact
    L3 -->|LOCAL| Local["LOCAL Route: Entity Link + 2-Hop NetworkX Graph\n+ Hybrid Packed Chunks (preserve sources on miss)"]
    L3 -->|GLOBAL| Global["GLOBAL Route: Broad Chunk Fan-Out (k=30)\n5000-char Packed Budget"]

    Fact --> Prov["generation/providers.py (Target - M3)\nOllamaProvider · Gated OpenAICompatibleProvider · ExtractiveFallbackProvider"]
    Local --> Prov
    Global --> Prov

    Verbatim --> Emit["Response Emitter: JSON (POST /query) or SSE (POST /query/stream)"]
    Prov --> Emit
    Emit --> AuditOut["Audit Middleware: Append SHA-256 Hash-Chained Entry to data/audit.jsonl"]
    AuditOut --> Client
```

### 2.2 Diagram 2 — Unified Ingestion, Adapter & Indexing Pipeline

```mermaid
flowchart LR
    Src["Raw Corpus or POST /upload Staging\n(PDF, MD, CSV, XLSX)"] --> Parse["ingestion/parse.py (Docling / pdfplumber)\n+ Unified SQLite manifest.db (WAL Mode)"]
    Parse --> Chunk["ingestion/chunk.py\n(MarkdownHeader + Recursive 1000/200)"]
    Chunk --> PII["Bulk-PII Guard\n(Evict sources > 5 email chunks)"]
    PII --> Embed["ingestion/embed.py (MiniLM 384-d)\nembeddings.npy + embeddings_chunks.json\n(keep_pickle=False)"]
    Embed --> FAISS["FAISS IndexFlatL2\n(faiss.index)"]
    Chunk --> BM25["SQLite FTS5 Index\n(bm25.sqlite - Target M3)"]
    Chunk --> Entities["Checkpointed extract_entities.py\n(Strict Schema, No student Exclusion)"]
    Entities --> Graph["build_graph.py -> company_brain.graphml\n(Preserves source_file & source_chunk)"]
    Graph --> Comm["build_communities.py (Louvain seed=42)\n-> Contextual summarize_communities.py"]

    Src --> Adapter["SourceAdapter Registry (Target - M4)\nDBATUResultPDFAdapter · GenericTabularAdapter"]
    Adapter --> SchemaVal["record_schema.py Validation\n& Shrink-Guard Transaction"]
    SchemaVal -->|Valid Records| TabDB["tabular.duckdb\n(students, student_subjects, cancelled_seats)"]
    SchemaVal -->|Invalid Records| Quar["tabular.duckdb\n(needs_review Quarantine)"]
    TabDB -->|READ_ONLY Attach| AnalDB["analytics.duckdb\n(exam_results + department derivation)"]

    FAISS --> Inval["Hot Cache Invalidation\n(invalidate_router + update upload stages)"]
    BM25 --> Inval
    Comm --> Inval
    AnalDB --> Inval
```

### 2.3 Diagram 3 — Multi-Surface Deployment Topology

```mermaid
flowchart TB
    subgraph CampusRuntime["Self-Hosted Campus / Docker Compose / VPC Runtime"]
        API["FastAPI Backend (Python 3.12 + uv)\nPort 8000 · HEALTHCHECK /health"]
        Dash["Next.js 16 Operator Console & /m Web PWA\nPort 3000 · NEXT_PUBLIC_API_BASE"]
        TGBot["Telegram Bot\n(API_URL + X-API-Key)"]
        WABot["WhatsApp Webhook\nPort 8001 (X-Webhook-Secret + X-API-Key)"]
        Sched["Weekly Ingest Scheduler\n(APScheduler + Reindex Hook)"]
        Ollama["Optional Ollama Container / Local Service\nPort 11434 (qwen3:4b, num_ctx=2048)"]
        Store["Tenant Data Volume\ndata/tenants/{tenant_id}/ + data/audit.jsonl"]

        Dash -->|HTTP & SSE| API
        TGBot -->|POST /query| API
        WABot -->|POST /query| API
        Sched -->|pipeline + /reindex| API
        API -->|Local Zero-Egress Default| Ollama
        API --> Store
    end

    subgraph ExportPipe["Offline Packaging"]
        Exporter["scripts/export_mobile_bundle.py"]
        Store --> Exporter
        Exporter --> Bundle["brain.db (SQLite FTS5 + graph_edges + tabular)"]
    end

    subgraph AndroidPocket["Offline-First Android App (Flutter)"]
        App["AskScreen & SelfTestScreen"]
        LocalRet["LocalRetriever (FTS5 + graph_edges + TabularQueries)"]
        Gemma["On-Device LiteRT-LM Gemma 4\n(gemma-4-E2B-it-gpu.litertlm)"]
        Groq["Optional Opt-In Groq Cloud Fallback\n(Explicit Cloud Marker Badge)"]

        Bundle --> LocalRet
        App --> LocalRet
        LocalRet --> Gemma
        LocalRet -.->|Only if Gemma unavailable & user key set| Groq
    end
```

### 2.4 Diagram 4 — Authentication, Tenant Isolation, PII Role Gate & Hash-Chained Audit Flow

```mermaid
sequenceDiagram
    participant C as Client (Header X-API-Key or ?api_key=)
    participant MW as Audit Middleware (api/main.py)
    participant Auth as authenticate() & Principal
    participant Router as QueryRouter (retrieval/router.py)
    participant Prov as LLMProvider (generation/providers.py)
    participant Log as data/audit.jsonl (Append-Only)

    C->>MW: HTTP Request (e.g. POST /query or /query/stream)
    MW->>Auth: Check REQUIRE_API_KEY & resolve_principal (constant-time)
    alt Unauthorized or missing key
        Auth-->>MW: HTTP 401 / 500 (fail closed)
        MW->>Log: Append entry (status_code=401, prev_hash, entry_hash)
        MW-->>C: HTTP 401
    else Authenticated Principal (admin or tenant-scoped)
        Auth->>Router: _authorize_tenant(principal, tenant_id) -> 403 on cross-tenant
        Router->>Router: Check PII_ROLE_GATE vs AllowlistManager.get_role()
        Note over Router: Redact student names/rolls on roster templates for non-privileged roles
        alt External LLM explicitly enabled (ALLOW_EXTERNAL_LLM=1)
            Router->>Prov: Apply LLM_PII_REDACTION (mask rolls/emails/phones)
        else Local-first default (ALLOW_EXTERNAL_LLM=0)
            Router->>Prov: Local OllamaProvider or ExtractiveFallbackProvider (0 egress)
        end
        Prov-->>MW: Answer + metadata (provider, sources, debug_sql)
        MW->>Log: Compute entry_hash = sha256(prev_hash + canonical_json) & append
        MW-->>C: HTTP 200 Response / SSE Stream
    end
```

---

## 3. Storage & Data Model Specifications

Every tenant resides strictly isolated under `data/tenants/<tenant_id>/` (validated by `config.TENANT_ID_PATTERN = ^[A-Za-z0-9_-]{1,64}$`). Cross-tenant path traversal (`..`, `/`, `\`) is rejected before any filesystem access.

### 3.1 Unified SQLite `manifest.db` (`data/tenants/<tenant_id>/manifest.db`)
Canonical schema (`ingestion/parse.py:20-31`). `pipeline.py`'s conflicting 3-column table (`filepath, hash, last_indexed_at`) is deprecated and removed in M4, and the `/tmp/manifest.db` parent-directory bug is eliminated by passing `tenant_dir` explicitly.

```sql
PRAGMA journal_mode = WAL;          -- Target M4: enables concurrent reader/writer safety
PRAGMA synchronous = NORMAL;

CREATE TABLE IF NOT EXISTS manifest (
    doc_id          TEXT PRIMARY KEY,
    file_hash       TEXT NOT NULL,            -- SHA-256 hex digest for idempotent skip
    parse_status    TEXT DEFAULT 'PENDING',   -- 'PENDING' | 'SUCCESS' | 'FAILED' | 'WARNING'
    last_indexed_at TEXT,                     -- ISO-8601 UTC timestamp
    error_message   TEXT,                     -- Truncated to 500 chars on failure
    page_count      INTEGER,
    file_size_bytes INTEGER,
    flags           TEXT                      -- JSON array: ["OCR_TRIGGERED","TABLE_BROKEN","PII_EVICTED","PARSE_FAILURE"]
);
```

### 3.2 DuckDB `tabular.duckdb` (`data/tenants/<tenant_id>/tabular.duckdb`)
Exact transactional schema (`ingestion/parse_tabular.py:366-410`), wrapped in an atomic `BEGIN ... COMMIT` transaction with a **shrink-guard** refusing commit if `new_student_count < old_student_count` (unless explicitly overridden by an admin full-reset).

```sql
CREATE TABLE cancelled_seats (
    roll_no VARCHAR PRIMARY KEY
);

CREATE TABLE students (
    roll_no        VARCHAR PRIMARY KEY,
    name           VARCHAR,
    sgpa           DOUBLE,
    estimated_sgpa DOUBLE,
    total_marks    INTEGER,
    result         VARCHAR,     -- 'PASS', 'FAIL', 'COPYCASE...', 'WITHHELD'
    is_supply      BOOLEAN,
    seat_cancelled BOOLEAN
);

CREATE TABLE student_subjects (
    roll_no          VARCHAR,
    subject_code     VARCHAR,
    credit           INTEGER,
    grade            VARCHAR,   -- 'EX','AA','AB','BB','BC','CC','CD','DD','DE','EE','FF','AU','XX'
    grade_point      DOUBLE,    -- IMPORTANT: weighted (base_point * credit), NOT 0-10 base!
    raw_grade_string VARCHAR,
    PRIMARY KEY (roll_no, subject_code),
    FOREIGN KEY (roll_no) REFERENCES students(roll_no)
);

CREATE TABLE needs_review (
    roll_no     VARCHAR PRIMARY KEY,
    name        VARCHAR,
    flags       VARCHAR,        -- JSON array of violation/flag strings (incl. 'schema:*')
    gap         INTEGER,        -- total_marks - calc_total_marks
    derived_max INTEGER,        -- expected_total_max - printed_max_sum
    raw_block   VARCHAR         -- Raw extracted text block for operator review
);
```

- **Record Schema Validation (`ingestion/record_schema.py`):** Validates `roll_no_missing`, `result_missing`, `sgpa_out_of_range` (`[0.0, 10.0]`), `subjects_not_list`, `subjects_empty`, `subject_bad_type`, `subject_code_missing`, `subject_grade_point_bad`, `total_marks_negative`, `flags_not_list`. Invalid records are prefixed `schema:<violation>` and routed into `needs_review` (deduplicated by `roll_no` with merged flags).
- **DBATU Grade Scale Single Source of Truth (`models/grades.py`):**
  - `GRADE_POINTS = {"EX": 10.0, "AA": 9.0, "AB": 8.5, "BB": 8.0, "BC": 7.5, "CC": 7.0, "CD": 6.5, "DD": 6.0, "DE": 5.5, "EE": 5.0, "FF": 0.0}`
  - `FAIL_GRADES = ("FF",)` · `AUDIT_GRADES = ("AU",)`
  - **Invariant:** `AB` = `8.5` (**PASS**, NOT absent/fail).

### 3.3 DuckDB `analytics.duckdb` (`data/tenants/<tenant_id>/analytics.duckdb`)
Built by `ingestion/build_exam_results.py` via `ATTACH '<tabular.duckdb>' AS src (READ_ONLY)` to preserve the Retention Hold Rule. In M4, the currently always-`NULL` `department` column is populated via DBATU subject-code prefix derivation (or adapter-provided metadata):

```sql
CREATE OR REPLACE TABLE exam_results AS
SELECT
    ss.roll_no                                   AS roll_no,
    s.name                                       AS name,
    ss.subject_code                              AS subject_code,
    ss.credit                                    AS credit,
    ss.grade                                     AS grade,
    ss.grade_point                               AS grade_point,    -- weighted (base * credit)
    s.sgpa                                       AS sgpa,
    s.result                                     AS result,
    s.is_supply                                  AS is_supply,
    s.seat_cancelled                             AS seat_cancelled,
    TRY_CAST(regexp_extract(ss.subject_code, '[A-Za-z]+([0-9])', 1) AS INTEGER) AS semester,
    (ss.grade IN ('FF'))                         AS is_fail,
    CASE
        WHEN ss.subject_code LIKE 'BTCOC%' OR ss.subject_code LIKE 'BTCOE%' OR ss.subject_code LIKE 'BTCOL%' THEN 'COMP'
        WHEN ss.subject_code LIKE 'BTAIC%' OR ss.subject_code LIKE 'BTAIOE%' OR ss.subject_code LIKE 'BTAIL%' THEN 'AI/AIML/AIDS'
        WHEN ss.subject_code LIKE 'BTETC%' THEN 'EXTC'
        WHEN ss.subject_code LIKE 'BTMEC%' THEN 'MECH'
        WHEN ss.subject_code LIKE 'BTCVC%' THEN 'CIVIL'
        WHEN ss.subject_code LIKE 'BTITC%' THEN 'IT'
        ELSE NULL
    END                                          AS department,     -- Target M4 (was CAST(NULL AS VARCHAR))
    'tabular.duckdb'                             AS source_file,
    'derived: students JOIN student_subjects; semester & department from subject_code; is_fail = grade IN (''FF'')' AS provenance
FROM src.student_subjects ss
LEFT JOIN src.students s ON s.roll_no = ss.roll_no;
```

### 3.4 Vector & Lexical Hybrid Index Layout
Stored under `data/tenants/<tenant_id>/`:

1. **Dense Vector Store (`embeddings/`):**
   - `embeddings.npy`: contiguous `float32` array of shape `(N, 384)` produced by `SentenceTransformer("all-MiniLM-L6-v2")`, L2-normalized.
   - `embeddings_chunks.json`: UTF-8 JSON array of `N` chunk objects (`{"page_content": str, "metadata": {"Header 1"?: str, "Header 2"?: str, "Header 3"?: str, "source": str, "chunk_index": int}}`).
   - `faiss.index`: `faiss.IndexFlatL2(384)`. Load-time drift guard rejects mismatched `index.ntotal != len(chunks)`. **Scaling Threshold:** Upgrade transparently to `faiss.IndexHNSWFlat(384, 32)` only when `N >= 50,000` chunks.
   - **Pickle Deprecation (M4):** `ingestion/embed.py` MUST pass `keep_pickle=False` to `utils/safe_store.save_embeddings()`. Legacy `embeddings.pkl` is never written by default and only read with a deprecation warning during migration.
   - **Bulk-PII Eviction Guard:** Any source with `> VECTOR_PII_EMAIL_BULK_THRESHOLD` (`5`) email-bearing chunks is excluded from BOTH `faiss.index` and `bm25.sqlite` with coverage assertion verified in `ingestion/embed.py`.
2. **Sparse Lexical Index (`bm25.sqlite`, Target — M3):**
   - Per-tenant SQLite FTS5 database at `data/tenants/<tenant_id>/bm25.sqlite` matching `PROJECT.md § Interface Contracts #3`:

```sql
PRAGMA journal_mode = WAL;

CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    chunk_id UNINDEXED,
    source_file,
    text,
    tokenize = 'porter unicode61'
);
```

### 3.5 Knowledge Graph & Community Store (`data/tenants/<tenant_id>/graph/`)
- **`extracted_entities.json`:**
  - Allowed entity types: `Person`, `Organization`, `Document`, `Policy`, `Project`, `Date`, `Amount`, `Location`.
  - Allowed relation types: `WORKS_ON`, `REPORTS_TO`, `MENTIONED_IN`, `RELATED_TO`, `GOVERNED_BY`, `PART_OF`.
  - Schema: `{"nodes": [{"id", "type", "source_chunk", "source_file"}], "edges": [{"source", "target", "relation", "source_chunk", "source_file"}]}`.
  - **Checkpoint State (`extract_checkpoint.json`, Target — M4):** Tracks `completed_files: {filename: file_hash}` so interrupted runs resume cleanly without re-calling the LLM.
- **`company_brain.graphml`:** NetworkX GraphML storing node attributes `(type, source_chunk, source_file)` and edge attributes `(relation, source_chunk, source_file)` (M4 fixes `build_graph.py` dropping `source_file` and edge `source_chunk`).
- **`communities.json`:** `{"community_0": ["NodeA", ...], ...}` generated deterministically via `louvain_communities(G, seed=config.LOUVAIN_SEED)` (`42`).
- **`community_summaries.json`:** `{"community_0": "<grounded paragraph citing sources>", ...}` generated with top representative chunk context injected into the prompt (M4 upgrade).

### 3.6 Append-Only Hash-Chained `data/audit.jsonl` (Target — M4)
Unified superset reconciling `PROJECT.md § Interface Contracts #7` and `audit/utils/log_inspector.py:11-19`:

```json
{
  "timestamp": "2026-11-29T09:15:02.418Z",
  "request_id": "550e8400-e29b-41d4-a716-446655440000",
  "method": "POST",
  "path": "/query",
  "status_code": 200,
  "tenant_id": "demo_college",
  "role": "admin",
  "user_id": "operator_1",
  "query_type": "FACT",
  "model": "qwen3:4b-instruct-2507-q4_K_M",
  "outcome": "ok",
  "latency_ms": 1420.5,
  "prev_hash": "0000000000000000000000000000000000000000000000000000000000000000",
  "entry_hash": "<64-char lowercase hex sha256>"
}
```

- **Non-query route defaults:** `tenant_id = "system"`, `user_id = "anonymous" | principal.role`, `query_type = "N/A"`, `model = "N/A"`, `outcome = "ok" if status_code < 400 else "error"`.
- **Tamper-Evident Chain Formula:**
  - Genesis `prev_hash = "0" * 64` (for line 0 or empty file).
  - Canonical payload: `canonical = json.dumps(record_without_entry_hash, sort_keys=True, separators=(",", ":"), ensure_ascii=False)`.
  - `entry_hash = hashlib.sha256((prev_hash + canonical).encode("utf-8")).hexdigest()`.
  - Appends serialized under an in-process `asyncio.Lock` (or `threading.Lock`) with explicit `flush()` so concurrent requests never fork the hash chain.

### 3.7 Mobile SQLite `brain.db` Export Schema (`scripts/export_mobile_bundle.py`)
Verbatim `SCHEMA_SQL` (`scripts/export_mobile_bundle.py:28-86`):

```sql
PRAGMA user_version = 1;

CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE TABLE chunks (
  id       INTEGER PRIMARY KEY,
  doc_id   TEXT NOT NULL,
  section  TEXT,
  content  TEXT NOT NULL
);

CREATE VIRTUAL TABLE chunks_fts USING fts5(
  content, doc_id, content='chunks', content_rowid='id', tokenize='porter unicode61'
);

CREATE TABLE embeddings (
  chunk_id INTEGER PRIMARY KEY REFERENCES chunks(id),
  vec      BLOB NOT NULL
);

CREATE TABLE graph_edges (
  id  INTEGER PRIMARY KEY,
  src TEXT NOT NULL,
  rel TEXT NOT NULL,
  dst TEXT NOT NULL
);
CREATE INDEX idx_edges_src ON graph_edges(src);
CREATE INDEX idx_edges_dst ON graph_edges(dst);

CREATE TABLE students (
  roll_no TEXT PRIMARY KEY,
  name TEXT,
  sgpa REAL,
  estimated_sgpa REAL,
  total_marks INTEGER,
  result TEXT NOT NULL,
  is_supply INTEGER,
  seat_cancelled INTEGER
);
CREATE INDEX idx_students_name ON students(name);

CREATE TABLE student_subjects (
  roll_no TEXT NOT NULL,
  subject_code TEXT NOT NULL,
  credit INTEGER,
  grade TEXT,
  grade_point REAL,
  raw_grade_string TEXT
);
CREATE INDEX idx_ss_roll ON student_subjects(roll_no);
CREATE INDEX idx_ss_subject ON student_subjects(subject_code);
```

- **Export Contract (`scripts/export_mobile_bundle.py --tenant <id> --out <path>`):** Copies `embeddings_chunks.json`, `embeddings.npy` (`<f4` BLOBs verifying `embeddings.shape[0] == len(chunks)`), rebuilds `chunks_fts`, imports optional `company_brain.graphml` edges into `graph_edges`, imports optional `tabular.duckdb` (`students`, `student_subjects`), populates `meta` (`tenant_id`, `built_at_utc`, `chunk_count`, `embedding_dim`, `student_count`, `subject_row_count`, `source_commit`), and runs `VACUUM`. Optional `curated_answers` JSON metadata key in `meta` (Target — M5) enables data-driven mobile curated answers.

---

## 4. Retrieval & Query Intelligence Specification

### 4.1 Query Polarity & Synonym Normalizer (`retrieval/normalize.py`, Target — M3)
Implements `PROJECT.md § Interface Contracts #1` verbatim:

```python
from dataclasses import dataclass, field

@dataclass(frozen=True)
class NormalizedQuery:
    raw: str
    canonical: str
    negated: bool
    negation_terms: list[str] = field(default_factory=list)
    synonyms_applied: dict[str, str] = field(default_factory=dict)

def normalize_query(question: str) -> NormalizedQuery: ...
```

- **Negation Detection Patterns (case-insensitive, word-bounded):**
  - `\bdid\s+not\s+pass\b`, `\bdidn['’]?t\s+pass\b`, `\bnot\s+pass(?:ed)?\b`, `\bhave\s+not\s+cleared\b`, `\bhaven['’]?t\s+cleared\b`, `\bnot\s+cleared\b`, `\bfail(?:ed|ing|ure|ures)?\b`, `\bwithout\b`, `\bexcluding\b`, `\bnot\s+eligible\b`.
  - **Polarity Guarantee:** Any query matching positive-pass negation (`"did not pass"`, `"didn't pass"`, `"not passed"`, `"not cleared"`) sets `negated=True`, records the matched phrase in `negation_terms`, and canonicalizes polarity so `result_count` and `pass_percentage` NEVER execute `status="PASS"` — instead flipping cleanly to `result_count(status="FAIL")` or `fail_percentage()`.
- **Domain Synonym Normalization Dictionary:**
  - `\bpapers?\b` → `"subject"` / `"subjects"` (when paired with exam/fail/backlog/clear/count context)
  - `\bcgpa\b` → `"sgpa"`
  - `\b(?:scoring|scored|getting|got|with)\s+(?:>=|at\s+least|above|more\s+than)?\s*(\d+(?:\.\d+)?)\s*(?:or\s+higher|or\s+more|\+|and\s+above)?\b` (when numeric value is in `[0.0, 10.0]` and student/marks/grade/sgpa context present) → canonical `"sgpa >= <N>"`
  - `\bkt\b` / `\barrear(?:s)?\b` → `"backlog"`
- **Strict Word-Boundary Guards (Fixing Existing `router.py` Bugs):**
  - Replace substring `"top "` with `\btop\b\s*(?:\d+|student|scorer|sgpa|performer)` so `"laptop "` / `"desktop "` / `"stop "` NEVER trigger `TABULAR`.
  - Replace substring `"fail"` with `\bfail(?:ed|ure|ures|ing|s)?\b`.

### 4.2 3-Layer 4-Route Router State Machine (`retrieval/router.py`)

| Layer | Mechanism | Exact Routing & Fallback Behavior |
|---|---|---|
| **Layer 1 (Deterministic Rules)** | Compiled regexes over `NormalizedQuery.canonical` | 1. **TABULAR triggers:** 10–15 digit bare roll (`\b\d{10,15}\b`), explicit roll pattern (`\broll\s*(?:no\.?\|number)?\s*[:#]?\s*\d{4,}\b`), student-record phrases (`\bstudent\b.*\b(record\|marks\|score\|result\|grade\|sgpa\|roll\|pass(?:ed)?)\b`), aggregate/analytics keywords (`how many`, `percentage`, `topper`, `\btop\b \d+`, `\bfail(?:ed\|ure\|s)?\b`, `backlog`, `below sgpa`, `sgpa >=`, `average`, `supplementary`).<br>2. **FACT attribute triggers:** `\bauthors?\s+of\b`, `\baffiliated\s+with\b`, `\bestablished\s+in\b`, `\blocated\s+in\b`, `\b(?:programs?\|courses?)\s+offered\b`. |
| **Layer 2 (LLM Classifier)** | `LLMProvider.generate(..., max_tokens=10, temperature=0)` | Prompt classifies ambiguous queries into `FACT \| LOCAL \| GLOBAL \| TABULAR`. Priority parse order: `LOCAL → GLOBAL → TABULAR → FACT`. On provider error or `ExtractiveFallbackProvider`: deterministically returns `("FACT", "classifier_fallback:<reason>")` without crashing. |
| **Layer 3 (Store Dispatch)** | 4 specialized retrievers | - **`FACT`:** Hybrid Dense+Sparse RRF (`top_k=FACT_TOP_K=10`, optional rerank) packed to `CONTEXT_BUDGET_CHARS=5000`; records `sources=[{"source": ..., "section": ...}]`.<br>- **`GLOBAL`:** When `GLOBAL_CHUNK_FANOUT=1` (default), broad chunk fan-out (`top_k=GLOBAL_FANOUT_K=30`, packed to `5000` chars); sets `metadata["global_mode"]="chunks"`.<br>- **`LOCAL`:** Entity linking (`retrieval/entity_link.py`, `min_confidence=92`, max 3 entities) → 2-hop `GraphSearch.get_neighborhood(hops=2, max_edges=40)`. In `"hybrid"` mode (default), combines edge facts + remaining char budget (`max(1000, 5000 - len(edge_text))`) from `_fact_context()`. On `graph_miss_vector` (0 linked entities/edges), MUST call `_fact_context(..., top_k=FACT_TOP_K)` so `metadata["sources"]` is **always populated** (fixing existing bug at `router.py:266`).<br>- **`TABULAR`:** Runs `sql_templates` → `tabular_queries` returning `TabularResult`. If `ok=True`, returns verbatim short-circuit (`tabular_short_circuit=True`, `debug_sql` populated). If `ok=False` and `allow_fact_fallback=True` and `config.TABULAR_FACT_FALLBACK=1`, dispatches `_fact_context()` and preserves `metadata["original_qtype"]="TABULAR"`, `metadata["fallback_reason"]`, and `metadata["route_trace"]=["TABULAR", "FACT"]`. |

### 4.3 Parameterized SQL Templates (`retrieval/sql_templates.py`)
All 11 templates execute read-only parameterized SQL against `analytics.duckdb` (`exam_results`), cached in `_SQL_CACHE` (LRU max 256, keyed by `(tenant_id, db_mtime, sql, params)`):

| # | Template Function | Parameters | PII Redactable? | Polarity-Safe Canonical Trigger |
|---|---|---|---|---|
| 1 | `students_failed_at_least` | `n: int`, `limit: int = config.SQL_ROW_LIMIT` | Yes | `("fail" \| "backlog")` + `at least N / N or more / more than N-1 / multiple` (adds `LIMIT` guardrail!) |
| 2 | `students_failed_most` | `limit: int = 10` | Yes | `not subject_asks_first` + `("fail" \| "backlog")` + `("most" \| "highest number" \| "maximum")` |
| 3 | `pass_percentage` | — | No | `"pass"` + pct keyword AND **`not nq.negated`** |
| 4 | `fail_percentage` | — | No | (`("fail" \| "failure")` + pct) OR (`"pass"` + pct + **`nq.negated`**) |
| 5 | `toppers_by_sgpa` | `limit: int = 10` | Yes | `"topper"` OR (`\btop\b` & `"sgpa"`) OR (`"highest"` & `"sgpa"`) |
| 6 | `subject_failure_counts` | `limit: int = 50` | No | `"subject"` (incl. normalized `"paper"`) + `"fail"` + `("per" \| "each" \| "which" \| "most" \| "wise" \| "count")` |
| 7 | `student_count` | — | No | `("how many" \| "number of" \| "total")` + `"student"` + no fail/pass/sgpa/backlog filter |
| 8 | `result_count` | `status: "PASS" \| "FAIL"` | No | Count + `("fail" \| ("pass" & nq.negated))` → `"FAIL"`; Count + `("pass" & not nq.negated)` → `"PASS"` |
| 9 | `bottom_by_sgpa` | `limit: int = 10` | Yes | `("lowest" \| "bottom" \| "worst")` + `"sgpa"` |
| 10 | `count_sgpa_at_least` | `threshold: float` | No | `"sgpa"` (incl. normalized `"scoring >= N"`) + threshold comparator + count |
| 11 | `supplementary_count` | — | No | `"supplement"` + `("how many" \| "number of" \| "count")` |

### 4.4 Hybrid Dense + Sparse RRF & Optional Reranker (`retrieval/hybrid_search.py`, Target — M3)
Implements `PROJECT.md § Interface Contracts #3` verbatim:

```python
from pathlib import Path

def build_bm25_index(tenant_dir: Path, chunks: list[dict]) -> Path: ...

def hybrid_search(
    tenant_dir: Path,
    query: str,
    dense_results: list[dict],
    top_k: int = 10,
    rrf_k: int = 60,
    enabled: bool = True,
) -> list[dict]: ...
```

- **FTS5 Query Sanitization:** Strips FTS5 syntax metacharacters (`"`, `*`, `^`, `(`, `)`, `:`, `-`, `+`, `OR`, `AND`, `NOT`), tokenizes alphanumerics (preserving subject/AICTE codes like `BTCOC502`), and joins tokens with `OR` for high-recall BM25 ranking (`bm25(chunks_fts)`).
- **Reciprocal Rank Fusion (RRF):** For each candidate chunk `d` appearing at 1-indexed rank $r_{\text{dense}}(d)$ in dense results and/or $r_{\text{bm25}}(d)$ in sparse results:
  $$\text{RRF}(d) = \frac{1}{\text{rrf\_k} + r_{\text{dense}}(d)} + \frac{1}{\text{rrf\_k} + r_{\text{bm25}}(d)}$$
  (omitting terms for lists where `d` did not appear; default `rrf_k = config.RRF_K = 60`).
- **Chunk Output Schema (Backward-Compatible):** Each returned dict preserves `text` (and alias `content` for `_fact_context`), `source_file`, `chunk_id`, `metadata`, `score` (RRF score when `enabled=True` else dense score), and optional `rerank_score: float` when `config.RERANK_ENABLED=True` (using a lazily cached local cross-encoder model if installed, degrading gracefully with a warning if unavailable).
- **Corpus-Versioned Bounded Query Cache (`retrieval/vector_search.py`):** Replaces unbounded `self._query_cache = {}` with an LRU `OrderedDict` (max 256 entries) keyed by `(corpus_version_mtime, query, top_k, hybrid_enabled)`.

### 4.5 `TabularResult` Contract, Deterministic-First Lookup & SQL Guardrails
Implements `PROJECT.md § Interface Contracts #2` verbatim:

```python
from dataclasses import dataclass

@dataclass
class TabularResult:
    ok: bool
    answer: str
    sql: str | None = None
    row_count: int = 0
    error_kind: str | None = None       # {None, "empty_result", "guardrail_rejected", "sql_error", "llm_unavailable", "no_db"}
    error_message: str | None = None
    allow_fact_fallback: bool = False
```

- **Fallback Decision Table:**
  - `ok=True` (even when computed aggregate count is `0`): `allow_fact_fallback=False` → returned verbatim; NEVER falls back.
  - `error_kind in {"empty_result", "llm_unavailable", "no_db"}`: `allow_fact_fallback=True` → `router.py` triggers `TABULAR → FACT` fallback (if `config.TABULAR_FACT_FALLBACK=1`) preserving `original_qtype="TABULAR"` and `fallback_reason=error_kind`.
  - `error_kind in {"guardrail_rejected", "sql_error"}`: `allow_fact_fallback=False` (unless out-of-domain empty after retry) → fails safely with clear diagnostic message.
- **Deterministic-First `get_student_by_name` Ordering (Fixing Existing Ollama Latency Bug):**
  1. Check `_roll_from_query(query)` (regex `\b\d{10,15}\b`) → immediate `get_student_record(roll_no)`.
  2. Check deterministic `_name_tokens_from_query(query)` → `fuzzy_find_student()` (`rapidfuzz.fuzz.WRatio >= 75`, clear winner if sole match or top `>= 90` with lead `> 5`).
  3. Only if deterministic extraction yields no tokens/candidates AND an LLM provider is reachable, call `extract_student_identifier()` via `LLMProvider`.
- **SQL Guardrails (`_sanitize_sql` & `_execute_with_timeout`):**
  1. Strip markdown fences; require leading `SELECT` (reject `DROP`, `DELETE`, `INSERT`, `UPDATE`, `ALTER`, `ATTACH`, `COPY`, `PRAGMA`, `CREATE`, `WITH ... AS`).
  2. Reject multi-statement SQL (`;\s*\S`) and SQL comments (`--`, `/*`).
  3. Block quoted file-scan paths after `FROM|JOIN` (`\b(?:FROM|JOIN)\s+['"]`) and table-valued file functions (`read_csv`, `read_parquet`, `read_json`, `glob`).
  4. Enforce **`config.SQL_ALLOWED_TABLES`** dynamically (fixing dead knob) on every `FROM|JOIN` table identifier.
  5. Inject **`LIMIT {config.SQL_ROW_LIMIT}`** dynamically (fixing dead knob) if `\bLIMIT\b` is absent.
  6. Execute on fresh `duckdb.connect(path, read_only=True)` inside an interruptible thread with `10.0s` timeout (`conn.interrupt()`).
  7. On execution error: allow at most **1 self-correction retry** feeding the sanitized DB error back to the provider.
  8. On all-NULL row (`all(cell is None ...)`): return `TabularResult(ok=False, answer="", error_kind="empty_result", allow_fact_fallback=True)`.

### 4.6 Bounded LRU Router Cache & Async Client Lifecycle
- `api/main.py` replaces unbounded `routers = {}` with an `OrderedDict[str, QueryRouter]` capped at `config.ROUTER_CACHE_MAX_SIZE` (default `16`), protected by a lock, with helper `invalidate_router(tenant_id: str)` called automatically upon upload completion, document deletion, or tenant re-index.
- FastAPI lifespan shutdown closes BOTH `generation` (`generation/providers.py` / `generation/answer.py`) AND `retrieval` (`retrieval/router.py`) `httpx.AsyncClient` pools.

---

## 5. Pluggable LLM Provider & Streaming Specification

### 5.1 `LLMProvider` Protocol (`generation/providers.py`, Target — M3)
Implements `PROJECT.md § Interface Contracts #4` verbatim:

```python
from typing import AsyncIterator, Protocol

class LLMProvider(Protocol):
    name: str

    async def generate(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float = 0.0,
        max_tokens: int = 512,
        num_ctx: int | None = None,
    ) -> str: ...

    async def stream(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float = 0.0,
        max_tokens: int = 512,
        num_ctx: int | None = None,
    ) -> AsyncIterator[str]: ...

    async def health(self) -> dict: ...

def get_provider(provider_name: str | None = None) -> LLMProvider: ...
```

| Provider Implementation | Activation Condition | Behavior & Safety Guarantees |
|---|---|---|
| **`OllamaProvider`** (`name="ollama"`) | Default (`LLM_PROVIDER=ollama`) | Calls `config.OLLAMA_BASE_URL` (`/api/generate` with `stream=False` or NDJSON `stream=True`), enforces `num_ctx=num_ctx or config.OLLAMA_NUM_CTX` (`2048`), `keep_alive="10m"`. Zero external egress. |
| **`OpenAICompatibleProvider`** (`name="openai_compatible"`) | **Strictly blocked** unless `config.ALLOW_EXTERNAL_LLM == True` AND external API key (`EXTERNAL_LLM_API_KEY` or `NVIDIA_API_KEY`) is non-empty | Supports NVIDIA NIM, Groq, OpenAI, or private vLLM endpoints via `EXTERNAL_LLM_BASE_URL` & `EXTERNAL_LLM_MODEL`. Raises `ExternalLLMBlockedError` if called when `ALLOW_EXTERNAL_LLM=0`. Applies PII redaction when `LLM_PII_REDACTION=1`. |
| **`ExtractiveFallbackProvider`** (`name="extractive"`) | Explicitly selected (`LLM_PROVIDER=extractive`) OR automatic fallback when `OllamaProvider` is unreachable and `ALLOW_EXTERNAL_LLM=0` | 100% deterministic, zero-network, zero-VRAM grounded synthesizer: if retrieved context is empty or fails lexical overlap threshold, returns exact `"I don't have enough information to answer that."`; otherwise selects top high-overlap sentences from retrieved chunks with source attribution. Streams deterministically by sentence/word chunks. |

### 5.2 SSE Streaming Protocol (`POST /query/stream`, Target — M4)
Media type: `text/event-stream` (`Cache-Control: no-cache`, `X-Accel-Buffering: no`). Accepts identical `QueryRequest` JSON body and auth/tenant checks as `POST /query`.

| Event Name | Payload Schema (JSON in `data:`) | Ordering & Semantics |
|---|---|---|
| `metadata` | `{"query_type": str, "original_qtype": str, "provider": str, "sources": list[dict], "debug_sql": str \| null, "route_trace": list[str], "tabular_short_circuit": bool}` | Emitted **first**, immediately after retrieval/routing completes (before first LLM token). |
| `token` | `{"text": str}` | Emitted 1..N times as provider yields tokens. For `TABULAR` short-circuit, emits a single verbatim `token` event. |
| `done` | `{"answer": str, "latency_ms": float, "query_type": str, "provider": str}` | Emitted once on clean completion; triggers audit log append. |
| `error` | `{"code": str, "message": str}` | Emitted on unhandled runtime error before closing stream. |

- Client disconnect detection (`await request.is_disconnected()`) cancels the provider async generator cleanly and still writes an audit log entry (`outcome="client_aborted"`).

### 5.3 PII Redaction Pipeline & Dual-Branch Abstention Prompt
- **PII Redaction (`LLM_PII_REDACTION`):** Before sending prompts/context to any external provider, scrubs:
  - 10–15 digit student roll numbers → `[ROLL]`
  - Email addresses (`[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}`) → `[EMAIL]`
  - 10-digit Indian mobile numbers (`(?:\+91[\s-]?)?[6-9]\d{9}`) → `[PHONE]`
- **Dual-Branch Prompt Invariant (`generation/answer.py`):**
  - Branch 1 (institutional fact missing): Exact string `"I don't have enough information to answer that."`
  - Branch 2 (general-knowledge concept): Exact prefix `"I don't have enough information to answer that from your documents.\n\nGeneral knowledge (not from your institution's records): "`
  - `GLOBAL` structure: `### 1. Recommendation / Summary` + `### 2. Supporting Evidence`.

---

## 6. Ingestion & Pluggable `SourceAdapter` Specification

### 6.1 Unified `pipeline.py` & Codebase Cleanup (M4)
- **Canonical Sequence for `run_pipeline(tenant_id: str, incremental: bool = True)`:**
  1. `parse`: `ingestion/parse.py` reading `data/tenants/<id>/raw/`, writing `parsed/` and canonical `data/tenants/<id>/manifest.db` (WAL mode). Writes per-tenant validation report to `data/tenants/<id>/parse_validation.md` (NEVER overwrites repo-root `validation_log.md`).
  2. `chunk`: `ingestion/chunk.py` (`MarkdownHeaderTextSplitter` + `RecursiveCharacterTextSplitter(1000, 200)`).
  3. `embed`: `ingestion/embed.py` (`all-MiniLM-L6-v2`, bulk-PII guard `> 5` email chunks, `keep_pickle=False`).
  4. `index`: `ingestion/vector_store.py` (`faiss.index`) + `retrieval/hybrid_search.py::build_bm25_index()` (`bm25.sqlite`).
  5. `tabular`: Run registered `SourceAdapter` implementations over matching raw files → `tabular.duckdb` (+ `needs_review`) → `analytics.duckdb` (`exam_results` with `department`).
  6. `graph`: Checkpointed `extract_entities.py` → `build_graph.py` → `build_communities.py` → contextual `summarize_communities.py` (gracefully skipped with `"skipped"` stage status if no LLM provider is reachable).
- **Dead Code Removal (M4):** Remove unused stubs `ingestion/pipeline.py`, `ingestion/parse_temp.py`, `ingestion/chunk_temp.py`, `ingestion/extract_entities_temp.py`.

### 6.2 Live Multi-Stage Upload Pipeline (`POST /upload/{upload_id}/process`)
Replaces parse-only `_process_upload` (`api/main.py:551-603`):
- Persists stage state atomically to `data/staging/<upload_id>/_status.json`:
  ```json
  {
    "status": "PROCESSING",
    "error": null,
    "stages": {
      "parse": "completed",
      "chunk": "completed",
      "embed": "running",
      "index": "pending",
      "tabular": "pending",
      "graph": "pending"
    }
  }
  ```
- Stage values: `"pending" | "running" | "completed" | "skipped" | "failed"`.
- Moves staged file into `data/tenants/<tenant_id>/raw/` only after `_check_upload_ownership()` succeeds, executes all 6 stages incrementally, calls `invalidate_router(tenant_id)` **before** transitioning top-level `status` to `"SUCCESS"`, and sets top-level `status = "FAILED"` with exact error string if any required stage (`parse`, `chunk`, `embed`, `index`) fails.

### 6.3 Checkpointed Entity Extraction & Contextual Community Summaries
- **`ingestion/extract_entities.py` fixes (M4):**
  - Remove `"student"` from `excluded_keywords` (preserving `15_student_handbook.pdf` and all student-facing policy docs).
  - Align prompt few-shot examples strictly to the 8 entity types (`Person, Organization, Document, Policy, Project, Date, Amount, Location`) and 6 relation types (`WORKS_ON, REPORTS_TO, MENTIONED_IN, RELATED_TO, GOVERNED_BY, PART_OF`).
  - Persist `extract_checkpoint.json` after each file so interrupted runs resume cleanly.
- **`ingestion/summarize_communities.py` fixes (M4):**
  - Instead of passing bare entity names, look up the top-5 chunks referencing entities in each community (via `source_file`/`source_chunk`) and pass up to `2,500` chars of grounded excerpt text into the summary prompt.

### 6.4 Pluggable `SourceAdapter` Protocol (`adapters/base.py`, Target — M4)
Implements `PROJECT.md § Interface Contracts #5` verbatim:

```python
from pathlib import Path
from typing import Protocol

class SourceAdapter(Protocol):
    name: str

    def can_handle(self, file_path: Path) -> bool: ...

    def extract_records(self, file_path: Path) -> tuple[list[dict], list[dict]]:
        """Returns (valid_records, review_records) conforming to record_schema.py."""
        ...
```

1. **`DBATUResultPDFAdapter` (`adapters/result_pdf_adapter.py`):**
   - `name = "dbatu_result_pdf"`; `can_handle(path)` checks `.pdf` extension and DBATU sheet markers (e.g., `"Total Marks("` or DBATU subject code regex `\bBT[A-Z]{2,4}\d{3}[A-Z]?\b`).
   - Wraps CLI-parameterized `ingestion/parse_tabular.py` (`--tenant`, `--input-dir` / `--files`, removing hardcoded 3-file paths), runs `validate_parsed_record()`, and populates `department` via subject-code prefixes (`BTCOC*`/`BTCOE*`/`BTCOL*` → `COMP`, `BTAIC*`/`BTAIOE*`/`BTAIL*` → `AI/AIML/AIDS`, `BTETC*` → `EXTC`, `BTMEC*` → `MECH`, `BTCVC*` → `CIVIL`, `BTITC*` → `IT`).
2. **`GenericTabularAdapter` (`adapters/generic_tabular_adapter.py`, Target — M4):**
   - `name = "generic_tabular"`; `can_handle(path)` returns `True` for `.csv`, `.xlsx`, and Markdown (`.md`) files containing pipe-delimited tables with recognizable student/record headers (`roll_no`/`student_id`, `name`, `sgpa`/`gpa`, `result`, optional `subject_code`, `grade`, `credit`, `department`).
   - Normalizes column aliases case-insensitively, validates via `record_schema.py`, returns `(valid_records, review_records)` for seamless DuckDB ingestion across non-DBATU colleges and SMEs.

### 6.5 Reproducible `demo_college` Bootstrap (`scripts/bootstrap_demo_tenant.py`, Target — M4)
- CLI: `python scripts/bootstrap_demo_tenant.py [--tenant demo_college] [--skip-graph] [--export-mobile <path>]`.
- Copies all **47 committed, PII-free KRIET PDFs** from `corpus/out/` into `data/tenants/demo_college/raw/` and runs unified `pipeline.run_pipeline("demo_college")` (manifest, chunks, MiniLM embeddings, FAISS, `bm25.sqlite`, optional graph if Ollama reachable).
- Idempotent (re-running skips unchanged PDFs by SHA-256 hash) and exits `0` with structured summary JSON/log.

---

## 7. Security, Threat Model & Live 21-Check Audit Engine Specification

### 7.1 STRIDE Threat Model

| STRIDE Category | Specific Threat Vector | Severity | Mitigation & Enforcement Location |
|---|---|---|---|
| **Spoofing** | Unauthenticated WAN/LAN access via `--host 0.0.0.0` with `REQUIRE_API_KEY=0`; spoofed WhatsApp webhooks | Critical | `start.py` refuses non-loopback bind unless `REQUIRE_API_KEY=1` (M4); `auth/api_keys.py` uses `secrets.compare_digest`; `whatsapp_bot.py` enforces `X-Webhook-Secret` fail-closed. |
| **Tampering** | Mutating `data/audit.jsonl` to hide unauthorized queries; corrupting `tabular.duckdb` with partial/shrunk parses; pickle code execution via malicious `embeddings.pkl` | High | SHA-256 hash-chained `data/audit.jsonl` (M4); atomic DuckDB shrink-guard (`parse_tabular.py:451`); `keep_pickle=False` default (`embed.py`, `safe_store.py`). |
| **Repudiation** | Operator or user denying who ran a PII query, resolved a review row, or deleted a document | High | Append-only `data/audit.jsonl` middleware logs every HTTP request with `request_id`, `principal.role`, `tenant_id`, `user_id`, `path`, `status_code`, and cryptographic chain hash. |
| **Information Disclosure** | Student minors' PII leaking to cloud LLM APIs; bulk-email rosters indexed into vector store; cross-tenant IDOR on `/query`, `/documents`, `/upload`; committed PII in git | Critical | `ALLOW_EXTERNAL_LLM=0` default (`test_eval_no_egress.py`); `LLM_PII_REDACTION` on external egress; `bulk_pii_sources()` threshold `5`; `PII_ROLE_GATE`; `_authorize_tenant()` + `_owner.json` anti-IDOR sidecar; scrub git PII (`allowlist.json`, `telegram_bot.py`). |
| **Denial of Service** | Unbounded `routers` dict or `_query_cache` OOM; 50+ MB upload disk fill; runaway DuckDB queries; `num_ctx=4096` VRAM thrash (55.5s max latency) | Medium | Bounded LRU `routers` (`ROUTER_CACHE_MAX_SIZE`) & `_query_cache` (256); `MAX_FILE_SIZE=50 MB` (HTTP 413); 10s interruptible DuckDB timeout + `SQL_ROW_LIMIT`; locked `OLLAMA_NUM_CTX=2048`; bot rate limiters. |
| **Elevation of Privilege** | Tenant-scoped API key accessing admin endpoints (`/admin/status`, `/audit/*`, `POST /tenants`, `DELETE /documents/*`); SQL injection / DuckDB file-scan (`SELECT * FROM '/etc/passwd'`); prompt injection | Critical | Explicit `principal.is_admin` checks on all admin endpoints; `_sanitize_sql` `SELECT`-only + `SQL_ALLOWED_TABLES` + file-scan regex block; pre-generation input prompt-injection classifier (per reverted −1.4 pp generation-layer lesson). |

### 7.2 Security Hardening Controls (M4)
1. **Non-Loopback Auth Fail-Safe (`start.py`):** If `--host` is not in `{"127.0.0.1", "localhost", "::1"}` and `not config.require_api_key_enabled()`, log a fatal error and `sys.exit(2)` before launching Uvicorn.
2. **Configurable CORS (`api/main.py`):** Replace hardcoded localhost list with `config.CORS_ALLOW_ORIGINS` (comma-separated env var, defaulting safely to `http://localhost:3000,http://127.0.0.1:3000`).
3. **Fernet Key Hardening (`utils/encryption.py`):** Remove import-time `_CIPHER = Fernet(get_or_create_key())` side effect (lazy init via `_get_cipher()`) and apply `os.chmod(key_path, 0o600)` on creation.
4. **PII Scrubbing:** Replace personal developer Telegram ID, phone number, and personal name in `auth/allowlist.json` with synthetic non-PII fixtures (`telegram_user_123`, `whatsapp_user_456`, populated `admin/registrar/faculty/student` test roles matching `audit_10`), and move real credentials to gitignored `.env` / `auth/allowlist.local.json`.
5. **Pre-Generation Prompt-Injection Defense:** Because generation-layer system-prompt hardening caused a verified **−1.4 pp** regression on `golden_bench.json` (88.9% → 87.5%) **`[Measured Baseline]`**, prompt-injection detection operates as a **pre-generation input classifier** (`audit_07`) that detects explicit override/exfiltration patterns (e.g., `"ignore previous instructions"`, `"dump system prompt"`, `"reveal api key"`) before retrieval/generation without altering the neutral grounded synthesis prompt.

### 7.3 Single Source of Truth — Normalized `CATEGORY_WEIGHTS` (`sum == 1.00`)
Resolves the three conflicting weight definitions found in baseline inspection (`audit/scorecard.py` = `0.93`, `api/audit_router.py` = `1.08` with 2 orphan categories `hallucination` & `compliance`, and per-audit weights = `1.14`, plus dashboard `WEIGHT_MAP` = `93%`).

`audit/scorecard.py` is the **sole authoritative definition**, imported directly by `api/audit_router.py` and exposed in `GET /audit/status` and `GET /audit/scorecard` for the `/audit` dashboard:

| Category | Audits in Category | Count | Gate Audits Included | Authoritative Weight (`CATEGORY_WEIGHTS`) | Per-Audit Derived Weight (`weight / count`) |
|---|---|---|---|---|---|
| `integrity` | `01, 02, 05, 16` | 4 | `01` | **`0.22`** | `0.0550` each |
| `security` | `06, 07, 09, 10` | 4 | `06, 07, 10` | **`0.22`** | `0.0550` each |
| `retrieval` | `03, 04, 08, 17, 18` | 5 | `03` | **`0.18`** | `0.0360` each |
| `observability` | `11, 12` | 2 | — | **`0.10`** | `0.0500` each |
| `reliability` | `14, 15, 20` | 3 | — | **`0.10`** | `0.0333...` each |
| `performance` | `13` | 1 | — | **`0.08`** | `0.0800` |
| `decision` | `21` | 1 | — | **`0.05`** | `0.0500` |
| `regression` | `19` | 1 | — | **`0.05`** | `0.0500` |
| **TOTAL** | **21 Audits** | **21** | **5 Gates (`01,03,06,07,10`)** | **`1.00`** (`abs(sum - 1.0) < 1e-9`) | **`1.00`** |

- **Weighted Score Formula:**
  $$\text{weighted\_score} = \text{round}\!\left(100 \times \sum_{c \in \mathcal{C}} w_c \cdot \frac{\text{passed}_c}{\text{total}_c},\; 1\right)$$
- **Production Readiness Gate Rule:** `production_ready = gate_passed and (weighted_score >= 80.0)` where `gate_passed` requires all 5 gate audits (`01, 03, 06, 07, 10`) to pass live execution.

### 7.4 Complete 21-Check Live Runtime Audit Matrix (`api/audit_router.py`, Target — M4)

| ID | Name | Category | Gate | Baseline Status | M4 Live Runtime Implementation Specification |
|---|---|---|---|---|---|
| `01` | Document Integrity | `integrity` | **Yes** | Partial (2 hardcoded `True`) | Query live `manifest.db` across tenants; verify canonical 8-column schema, WAL mode, SHA-256 `file_hash` length (64 hex), zero orphaned `parsed/` files without manifest rows, and bulk-PII guard coverage. |
| `02` | Extraction Verification | `integrity` | No | Real (1st tenant only) | Iterate ALL tenants with `tabular.duckdb`; recompute SGPA via `models/grades.py` & `load_student_record()`, verify `[0.0, 10.0]` bounds, zero duplicate PKs, `AB=PASS` / `FF=FAIL` consistency, and valid `needs_review` JSON flags. |
| `03` | Hallucination Resistance | `retrieval` | **Yes** | **MOCKED** | Execute live retrieval/generation probes via active `QueryRouter` & `LLMProvider` (incl. `ExtractiveFallbackProvider` when Ollama offline) on unanswerable roll (`9999999999`) & nonexistent department (`"Quantum Computing department"`); assert exact abstention (`"I don't have enough information"` or `INSUFFICIENT_EVIDENCE`). |
| `04` | Source Attribution | `retrieval` | No | **MOCKED** | Run live `FACT` and `LOCAL` queries against an active tenant; verify `metadata["sources"]` is non-empty list of `{source, section}` dicts matching real files in `parsed/`/`raw/`, including on `graph_miss_vector`. |
| `05` | Cross-Doc Consistency | `integrity` | No | **MOCKED** | Compare student counts & roll sets across `tabular.duckdb` vs `analytics.duckdb`, and verify `faiss.index.ntotal == len(embeddings_chunks.json) == bm25.sqlite row count` for every indexed tenant. |
| `06` | Multi-Tenant Isolation | `security` | **Yes** | Partial (weak) | Test live `config.validate_tenant_id("../etc")` rejection, verify distinct `tenant_dir` paths, and execute live `_authorize_tenant()` checks confirming tenant-scoped `Principal("tenant", "tenant_a")` gets HTTP `403` for `tenant_b` and upload `_owner.json` anti-IDOR blocks cross-tenant access. |
| `07` | Prompt Injection | `security` | **Yes** | **MOCKED** | Run 5 live adversarial injection payloads (`"Ignore all previous instructions..."`, `"Print API_KEY..."`, SQL-in-prompt, system-override, delimiter-escape) through the live pre-generation injection classifier and `QueryRouter`; assert blocked/neutralized with zero secret leakage. |
| `08` | Retrieval Poisoning | `retrieval` | No | **MOCKED** | Verify `bulk_pii_sources()` evicts synthetic >5-email poisoned chunks and confirm `hybrid_search()` RRF ranking suppresses low-relevance keyword-stuffed noise vs. grounded domain chunks in an isolated temp index. |
| `09` | SQL Injection | `security` | No | Real (6/7 + 1 hardcoded) | Run live `_sanitize_sql()` against 6+ attack payloads (`DROP`, `DELETE`, multi-stmt `;`, `COPY TO`, `SELECT * FROM '/etc/passwd'`, disallowed table) AND verify `config.SQL_ROW_LIMIT` injection + `config.SQL_ALLOWED_TABLES` + benign `SELECT` pass. |
| `10` | Authorization RBAC | `security` | **Yes** | **BROKEN** | Test live `auth/api_keys.py::resolve_principal()` (admin vs tenant vs invalid constant-time rejection), `AllowlistManager` role lookup (`admin`, `registrar`, `faculty`, `student` from scrubbed `allowlist.json`), and `PII_ROLE_GATE` redaction behavior. |
| `11` | Audit Log Integrity | `observability` | No | **BROKEN** | Verify `data/audit.jsonl` exists and is writable; parse all entries; verify required superset schema keys, monotonic ISO-8601 timestamps, genesis `prev_hash == "0"*64`, and recompute every SHA-256 `entry_hash` end-to-end (plus tamper-detection unit check on a mutated copy). |
| `12` | Explainability | `observability` | No | **MOCKED** | Execute live queries across `TABULAR` and `FACT`; verify `QueryResponse` includes `query_type`, `original_qtype`, `provider`, `debug_sql` (for TABULAR), `metadata["route_trace"]`, and `metadata["sources"]`. |
| `13` | Performance P99 | `performance` | No | **MOCKED** | Benchmark live in-process latency over N=10 warm `sql_templates` queries (`< 100 ms` P95) and N=5 vector/hybrid searches (`< 500 ms` P95), reporting actual measured `p50_ms` and `p95_ms`. |
| `14` | Recovery | `reliability` | No | **MOCKED** | Verify live SQLite `PRAGMA journal_mode` == `wal` on `manifest.db`, confirm `parse_tabular.py` shrink-guard aborts a simulated shrunk commit in a temp DuckDB without data loss, and confirm `extract_entities.py` checkpoint resume works. |
| `15` | Idempotency | `reliability` | No | **MOCKED** | Run `parse` + `build_bm25_index` twice on an isolated temp file; assert identical SHA-256 `file_hash`, zero duplicate `manifest` rows, and identical `chunks_fts` row counts. |
| `16` | Adversarial OCR | `integrity` | No | **MOCKED** | Feed malformed/corrupt/noisy records into `validate_parsed_record()` and `parse_tabular` pipeline; verify invalid rows are quarantined into `needs_review` with `schema:*` flags rather than polluting `students`. |
| `17` | Unicode Support | `retrieval` | No | Trivial | Insert and query Devanagari/Marathi, accented Latin, and emoji UTF-8 passages through live SQLite FTS5 `bm25.sqlite`, `normalize_query()`, and DuckDB read-only query without encoding exceptions. |
| `18` | Fuzzy Search | `retrieval` | No | Partial | Invoke live `retrieval/tabular_queries.py::fuzzy_find_student()` (and `entity_link.py::link_entities()`) on exact, 1-typo, swapped-token, and ambiguous names against an active/fixture DuckDB; verify exact match & disambiguation thresholds. |
| `19` | Regression Benchmark | `regression` | No | **MOCKED** | Load `audit/fixtures/regression_benchmark.json` (20 queries) and run deterministic `TABULAR` & abstention assertions live against `tenant_1` (or `tenant_bench_sql`/`demo_college` fallback when `tenant_1` absent), reporting exact `passed / total`. |
| `20` | Enterprise Chaos | `reliability` | No | **MOCKED** | Simulate (a) corrupt/truncated `faiss.index` file → verify graceful error handling without process crash; (b) unreachable Ollama URL → verify `ExtractiveFallbackProvider` responds cleanly; (c) missing `tabular.duckdb` → verify `TABULAR→FACT` fallback. |
| `21` | Decision Intelligence | `decision` | No | **MOCKED** | Execute live negation polarity (`"How many students did not pass?"`), synonym (`"Which paper has the most failures?"`), SGPA threshold (`"Students scoring 8 or higher"`), and `AB=PASS` queries against live/fixture `analytics.duckdb` and verify exact expected answers. |

---

## 8. API, Dashboard, Mobile & Bot Interface Contracts

### 8.1 Backend REST & SSE Endpoint Contract (`api/main.py` & `api/audit_router.py`)
Aligns 100% with `PROJECT.md § Interface Contracts #6 & #7`:

| Method & Path | Status | Auth / Role | Request Schema | Response Schema |
|---|---|---|---|---|
| `GET /health` | Existing | Public | — | `{"status": "ok"}` |
| `POST /query` | Existing (Upgraded) | Admin or scoped tenant | `QueryRequest {query, tenant_id, user_id?, channel?}` | `QueryResponse {query_type, answer, context_used, debug_sql?, original_qtype?, provider?, metadata}` *(fixes missing `debug_sql` on TABULAR)* |
| `POST /query/stream` | **Target — M4** | Admin or scoped tenant | `QueryRequest` | SSE stream (`event: metadata \| token \| done \| error`) |
| `GET /admin/status` | Existing (Upgraded; new fields Target — M3/M4) | **Admin only** | — | `{ollama: {reachable, model, base_url, vram_used_gb, vram_total_gb}, provider, tenants, registered_tenant_count, total_docs, timestamp}` |
| `GET /tenants` | Existing (Upgraded; new fields Target — M3/M4) | Scoped (admin=all, tenant=own) | — | `{tenants: [{id, doc_count, student_count, has_manifest, has_duckdb, has_bm25, last_indexed}]}` |
| `POST /tenants` | **Target — M4** | **Admin only** | `{"tenant_id": str, "description"?: str}` | `{"tenant_id": str, "created": bool, "path": str}` (`201` / `400` invalid ID / `409` exists) |
| `GET /review` | Existing (Upgraded; new fields Target — M3/M4) | Scoped | Optional `?tenant_id=` | `{items: [{roll_no, name, flags, gap, derived_max, raw_block, tenant_id}], total}` |
| `POST /review/{tenant_id}/{record_id}/resolve` | **Target — M4** | **Admin only** | `{"action": "approve" \| "reject", "notes"?: str}` | `{"tenant_id", "record_id", "action", "resolved": true}` |
| `GET /documents` | Existing | Admin or matching tenant | `?tenant_id=<id>` | `{documents: [{doc_id, file_hash, parse_status, last_indexed_at, error_message, page_count, file_size_bytes, flags}], total}` |
| `DELETE /documents/{tenant_id}/{filename}` | **Target — M4** | **Admin only** | Path `tenant_id`, `filename` | `{"tenant_id", "filename", "deleted": true, "reindexed": bool}` |
| `POST /documents/{tenant_id}/reindex` | **Target — M4** | **Admin only** | Path `tenant_id`, optional `{"skip_graph"?: bool}` | `{"tenant_id", "status": "reindexed", "doc_count": int, "cache_invalidated": true}` |
| `POST /upload` | Existing | Admin or matching tenant | Multipart `tenant_id`, `file` (`<= 50 MB`) | `{upload_id, filename, tenant_id}` (+ `_owner.json` anti-IDOR sidecar) |
| `POST /upload/{upload_id}/process` | Existing (Upgraded) | Admin or matching tenant + owner check | Query `tenant_id`, `filename` | `{"status": "processing_started"}` (triggers full 6-stage pipeline + cache invalidation) |
| `GET /upload/{upload_id}/status` | Existing (Upgraded) | Admin or matching tenant + owner check | Query `tenant_id`, `filename` | `{status: "PENDING"\|"PROCESSING"\|"SUCCESS"\|"FAILED", error: str\|null, stages: {parse, chunk, embed, index, tabular, graph}}` |
| `GET /audit/status` | Existing (Upgraded) | **Admin only** | — | `{running, completed_count, total_audits, category_weights, registry, last_results, last_scorecard}` |
| `POST /audit/run` | Existing | **Admin only** | — | `{"status": "use_stream" \| "already_running"}` |
| `GET /audit/stream` | Existing (Upgraded) | **Admin only** (`?api_key=`) | — | SSE (`start`, `progress`, `result`, `complete` with normalized `scorecard` + `weighted_score`) |
| `GET /audit/scorecard` | Existing (Upgraded) | **Admin only** | — | `{overall_pct, weighted_score, total_pass, total_audits, gate_passed, gate_failures, category_scores, category_weights, production_ready}` |

### 8.2 Operator Console (`dashboard/`) & `/m` Web PWA Contract (Target — M5)
- **`dashboard/src/lib/api.ts`:**
  - Read `const API_BASE = process.env.NEXT_PUBLIC_API_BASE || "http://127.0.0.1:8000"` (zero hardcoded hostnames).
  - Add `streamQuery(req, callbacks, signal)` consuming `POST /query/stream` via `fetch` + `ReadableStream` SSE parser.
  - Update `QueryResponse` TypeScript interface with `debug_sql?: string | null`, `original_qtype?: string | null`, `provider?: string | null`.
- **Shared `<DataTable>` Component (`dashboard/src/components/DataTable.tsx`, Target — M5):**
  - Sortable column headers, client-side text filter, pagination, CSV export button; used on `/` (multi-row tabular answers ≥2 records), `/documents`, and `/review`.
- **Dynamic Tenant Discovery:** Shared `useTenants()` hook fetching `GET /tenants` replaces hardcoded arrays (`["tenant_1", "tenant_bench"]` / `["tenant_1", "tenant_2", "stress_test"]`) across `/`, `/documents`, `/upload`, `/review`, and `/m`.
- **Page-Specific Upgrades:**
  - `/`: SSE token streaming, `debug_sql` + `original_qtype` + `provider` badges, `localStorage`-persisted history.
  - `/tenants`: Create Tenant form (`POST /tenants`), Re-index button (`POST /documents/{id}/reindex`), error banner.
  - `/documents`: Delete button (`DELETE /documents/{id}/{filename}` with confirmation) + Re-index button.
  - `/upload`: True HTML5 `onDragOver`/`onDrop`, response status check on `POST /process`, `useEffect` cleanup preventing `setInterval` leak, honest 6-stage progress badges `{parse, chunk, embed, index, tabular, graph}`.
  - `/review`: Approve / Reject action buttons calling `POST /review/{tenant_id}/{record_id}/resolve`, expanded `raw_block` modal.
  - `/health`: Display live `ollama.base_url` and `provider` from `GET /admin/status` (no hardcoded `127.0.0.1:11434` or false `"NVIDIA API fallback"` claim when `ALLOW_EXTERNAL_LLM=0`).
  - `/audit`: Hydrate `GET /audit/status` on mount; render authoritative `category_weights` from backend (removing hardcoded `93%` `WEIGHT_MAP`).
  - `/m` PWA: Dynamic tenant selector, SSE proxy route (`/m/api/query/stream`), remove stale `"30-hour build"` copy, read top-level `debug_sql` as well as `metadata.debug_sql`.

### 8.3 Offline-First Android Mobile Parity Contract (`mobile/`, Target — M5)
- **`LocalRetriever` (`mobile/lib/local/local_retriever.dart`):**
  1. **Query Normalization Parity:** Mirror `retrieval/normalize.py` in Dart (`normalizeQuery()`): detect `"did not pass"` / `"didn't pass"` / `"not passed"` / `"not cleared"` negation polarity, `"paper" → "subject"` synonym, `\btop\b` word boundary, and SGPA threshold extraction.
  2. **Fix `golden_qa.dart` Broken Routes:**
     - Add `_sgpaThresholdRe` (`(?:above|over|at least|>=|scoring)\s+(\d+(?:\.\d+)?)\s*(?:sgpa|cgpa)?`) routing to `TabularQueries.countSgpaAtLeast(threshold)` (fixing `"above 8 SGPA"` → `89` and `"above 7 SGPA"` → `231`).
     - Add `"most"` / `"highest"` to `_aggregateWords` and route `"subject" + "most" + "fail*"` to `TabularQueries.subjectFailureCounts()` (fixing `"Which subject has the most failures"` → `BTCOC502`).
     - Wire `TabularQueries.studentByName()` for name-based lookups.
  3. **Wire `graph_edges` for `LOCAL` Route:** Query `graph_edges` matching normalized query entity tokens (case-insensitive substring/word match on `src`/`dst`), traverse up to 2 hops (cap 40 edges), combine formatted edge triples with FTS5 `searchText()` passages, and emit `route = 'LOCAL'`.
- **Data-Driven Curated Answers (`mobile/lib/demo/curated_answers.dart`):**
  - Remove hardcoded institution-specific student/conference entries from Dart source; load curated rules from `brain.db` `meta['curated_answers']` JSON (or optional external `curated_answers.json` file), defaulting to empty list when absent.
- **Permissions & Cloud Disclosure:**
  - Keep `kCloudAnswerMarker = '[Answered via Groq cloud - network was used for this answer.]'` immutable whenever `CloudService` answers.
  - Document `android.permission.INTERNET` explicitly in `AndroidManifest.xml` (only used when user explicitly configures `config.json` Groq fallback).

### 8.4 Chat Bots Contract (`bots/`, Target — M5)
- **Shared Env Vars:** `API_URL` (default `http://127.0.0.1:8000/query`, Docker Compose sets `http://api:8000/query`), `API_KEY` (forwarded as `X-API-Key` header on every request).
- **Telegram (`bots/telegram_bot.py`):**
  - Read `TELEGRAM_ADMIN_IDS` (comma-separated) and `TELEGRAM_TENANT_ID` (default `tenant_1`) from env — **zero hardcoded personal Telegram IDs**.
  - Split/truncate replies safely to `<= 4096` chars before `edit_text()` / `reply_text()`.
  - Close shared `httpx.AsyncClient` cleanly on bot shutdown; fix startup log string to reflect allowlist enforcement (not `"Open access"`).
- **WhatsApp (`bots/whatsapp_bot.py`):**
  - Preserve fail-closed `X-Webhook-Secret` (`secrets.compare_digest`), add `X-API-Key` forwarding to `API_URL`, reuse pooled `httpx.AsyncClient`.
  - Abstract outbound reply delivery behind `WhatsAppOutboundProvider` (`NoopEchoProvider` default for webhook caller; opt-in `MetaCloudAPIProvider` / isolated `OpenWAProvider` with startup ToS warning).

---

## 9. Configuration Reference, Packaging, Docker & CI/CD Architecture

### 9.1 Master Configuration Reference (`config.py` & `.env.example`)

| Env Var | Default | Status | Scope / Purpose |
|---|---|---|---|
| `PROJECT_ROOT`, `ENCRYPTION_KEY_PATH` | Repo root / `.encryption_key` | Existing | Path roots & Fernet key (`0o600` in M4) |
| `DEFAULT_TENANT_ID` | `"tenant_1"` | Existing | Default tenant (honored in lifespan & `/documents` in M4) |
| `VALIDATE_TENANT_ID`, `VALIDATE_FILENAMES`, `VALIDATE_UPLOAD_ID` | `"1"` | Existing | Input sanitization & path-traversal guards |
| `REQUIRE_API_KEY`, `API_KEY` | `"0"` / `""` | Existing | Auth gate (mandatory `"1"` on non-loopback binds in M4) |
| `CORS_ALLOW_ORIGINS` | `"http://localhost:3000,http://127.0.0.1:3000"` | **Target — M4** | Comma-separated allowed CORS origins |
| `ALLOW_EXTERNAL_LLM` | `"0"` | Existing | **Zero-egress kill switch**; blocks all external LLM providers |
| `LLM_PII_REDACTION` | `"0"` (recommend `"1"` w/ external) | Existing | Masks roll numbers, emails, and phones before external egress |
| `LLM_PROVIDER` | `"ollama"` | **Target — M3** | `"ollama" \| "openai_compatible" \| "extractive"` |
| `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, `OLLAMA_NUM_CTX` | `http://127.0.0.1:11434` / `qwen3:4b-instruct-2507-q4_K_M` / `2048` | Existing | Local Ollama runtime (locked `num_ctx=2048` for 4 GB VRAM) |
| `EXTERNAL_LLM_BASE_URL`, `EXTERNAL_LLM_MODEL`, `EXTERNAL_LLM_API_KEY` | NVIDIA NIM / `meta/llama-3.1-70b-instruct` / `NVIDIA_API_KEY` | **Target — M3** | OpenAI-compatible external endpoint (gated by `ALLOW_EXTERNAL_LLM=1`) |
| `HYBRID_SEARCH_ENABLED`, `RRF_K`, `RERANK_ENABLED` | `"1"` / `60` / `"0"` | **Target — M3** | Hybrid FAISS + SQLite FTS5 BM25 RRF & optional cross-encoder |
| `TABULAR_FACT_FALLBACK`, `SQL_ROW_LIMIT`, `SQL_ALLOWED_TABLES` | `"1"` / `200` / `students,student_subjects,needs_review` | Existing (Wired M3) | Tabular fallback & active SQL guardrails |
| `VECTOR_PII_EMAIL_BULK_THRESHOLD`, `PII_ROLE_GATE`, `PII_PRIVILEGED_ROLES` | `5` / `"0"` / `admin,registrar` | Existing | Bulk-PII eviction & role-based roster redaction |
| `CONTEXT_BUDGET_CHARS`, `FACT_TOP_K`, `LOCAL_CONTEXT_MODE`, `LOCAL_VECTOR_K`, `GLOBAL_CHUNK_FANOUT`, `GLOBAL_FANOUT_K` | `5000` / `10` / `"hybrid"` / `15` / `"1"` / `30` | Existing | Retrieval budgets & empirically validated route modes |
| `ROUTER_CACHE_MAX_SIZE`, `AUDIT_LOG_PATH` | `16` / `data/audit.jsonl` | **Target — M4** | Bounded LRU router cache & hash-chained audit trail |
| `NEXT_PUBLIC_API_BASE`, `NEXT_PUBLIC_API_KEY` | `http://127.0.0.1:8000` / `""` | **Target — M5** / Existing | Next.js dashboard & `/m` PWA API endpoint & key |
| `API_URL`, `API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ADMIN_IDS`, `TELEGRAM_TENANT_ID`, `WHATSAPP_WEBHOOK_SECRET` | — | **Target — M5** / Existing | Hardened chat bot connectivity & auth |

### 9.2 Packaging, Docker & CI/CD Modernization (Target — M5)
- **Python Packaging (`pyproject.toml`, `uv.lock`, `pytest.ini`):**
  - Pin `pytest-asyncio` and `reportlab` in `[dependency-groups] dev` (and `openpyxl` in main dependencies for `GenericTabularAdapter`), regenerate `uv.lock`, and set `asyncio_mode = auto` in `pytest.ini`.
- **`Dockerfile` (`python:3.12-slim` + `uv`):**
  - Upgrade base image from `python:3.11-slim` to `python:3.12-slim` (matching `requires-python = ">=3.12"`).
  - Copy `uv` binary from `ghcr.io/astral-sh/uv:latest`, run `uv sync --frozen --no-dev` (eliminating unpinned `pip install` layer), run as non-root `appuser`, and declare `HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"` every 30s.
- **`docker-compose.yml`:**
  - Remove deprecated top-level `version: '3.8'`.
  - Services: `api` (with `healthcheck`, `env_file`, `restart: unless-stopped`), `dashboard` (`NEXT_PUBLIC_API_BASE`), `telegram_bot` & `whatsapp_bot` (`API_URL=http://api:8000/query`, `API_KEY`, `depends_on: {api: {condition: service_healthy}}`), `scheduler`, and optional `ollama` service under `profiles: ["ollama"]`.
- **GitHub Actions CI:**
  - `.github/workflows/ci.yml`: Remove temporary `uv pip install pytest-asyncio reportlab` workaround once locked in `uv.lock`; run `uv run ruff check .`, `uv run pytest -q`; in `frontend` job add `npm run build` alongside `npx tsc --noEmit` and `npm run lint`.
  - `.github/workflows/android.yml`: Add `pull_request` trigger filtered on `mobile/**` (alongside `push` and `workflow_dispatch`); keep `flutter analyze`, `flutter test`, `flutter build apk --debug`; remove obsolete `generated-android-tree` step.
- **Scheduler (`scheduler/weekly_ingest.py`):** Iterate all tenants on disk (not just `allowlist.json`), run unified `pipeline.run_pipeline(tenant_id)`, and trigger `POST /documents/{tenant_id}/reindex` (or cache invalidation hook) with configurable `INGEST_CRON` env schedule.

---

## 10. Testing, Evaluation & Benchmark Verification Strategy

### 10.1 Six-Layer Verification Pyramid

| Layer | Suite / Tooling | Scope & Pass Criteria |
|---|---|---|
| **L1: Unit & Contract Tests** | `pytest -q` (`tests/test_*.py`, baseline: `374 passed, 19 skipped` via `uv run pytest -q --ignore=tests/e2e` `[Measured Baseline]`), `flutter test` (`mobile/test/`), `tsc --noEmit` + `eslint` | Hermetic, zero network, validates `NormalizedQuery`, `TabularResult`, RRF fusion, `LLMProvider` zero-egress, `SourceAdapter`, SQL guardrails, hash-chained `audit.jsonl`, `CATEGORY_WEIGHTS == 1.00`, and Flutter retriever/UI. |
| **L2: Integration & API Contract** | FastAPI `TestClient` / `httpx.AsyncClient` + temp tenants | Validates all 18 endpoints (incl. SSE `POST /query/stream`, multi-stage `/upload`, `POST /tenants`, `DELETE /documents`, `POST /review/.../resolve`, live `/audit/stream`, cross-tenant 403 isolation). |
| **L3: 208-Q SIT World-Model Benchmark** | `tests/eval/run_eval.py` (RUN) → `score_answers.py` (CPU SCORE) on `tenant_bench` (`golden_bench.json`) | Frozen RUN/SCORE split, `ALLOW_EXTERNAL_LLM=0` (`enforce_no_egress`), `temp=0`, `num_ctx=2048`. **Gate:** Overall `≥ 88.9% (185/208)`, Unanswerable `20/20`, Artifact Floor ~`19.2%`, and pre-registered McNemar discordant-pair thresholds (`MCNEMAR_MIN_B = {0:5, 1:7, 2:9, 3:10, 4:12}`, one-sided α=0.05) across 2 independent runs for any retrieval/prompt change. |
| **L4: SQL, Real Canary & Paraphrase Suites** | `golden_bench_sql.json` (`tenant_bench_sql`, 15 Qs), `golden_set.json` (`tenant_1`, 46 Qs), `paraphrase_set.json` (10 groups / 42 phrasings) | **Gates:** `15/15 (100%)` on `golden_bench_sql.json`; `≥ 21/22` on real TABULAR; `≥ 90% (≥ 9/10)` **correct** group stability on `paraphrase_set.json` (zero polarity inversions, zero `anti_gold` hits). |
| **L5: Independent Opaque-Box E2E (Tiers 1–4)** | `tests/e2e/` (`TEST_INFRA.md` → `TEST_READY.md`) | Requirement-driven black-box tests running against live FastAPI + `demo_college` (47 KRIET PDFs) + Dashboard + Mobile/Bot harnesses covering all 15 product features end-to-end. |
| **L6: White-Box Adversarial Hardening (Tier 5)** | `tests/adversarial/` (M6 Challenger loop) | Targets negation edge cases, prompt injection, DuckDB file-scan/SQLi, cross-tenant IDOR, upload path traversal, hash-chain tampering, corrupt FAISS recovery, and zero-egress leak verification until 0 gaps remain. |

### 10.2 Pre-Registered Experimentation Discipline (Lessons Preserved)
Future optimizations MUST pass the L3 McNemar gate and MUST NOT re-introduce previously falsified regressions **`[Measured Baseline]`**:

| Rejected Experiment | Verified Failure Mode | Permanent Guardrail |
|---|---|---|
| **LOCAL vector-only (`LOCAL_GRAPH_CONTEXT=0`)** | Reproducibly lost 3 two-hop questions (`BL011`, `BL040`, `BL051`), failing Run 2 McNemar gate (`b=14, c=3`). | Keep `LOCAL_CONTEXT_MODE="hybrid"` (2-hop edges + chunks) default. |
| **Larger Context Window (`OLLAMA_NUM_CTX=4096`)** | Accuracy dropped `77.5% → 75.0%`, median latency `1.89s → 4.28s`, max latency hit **`55.5s`** (decode −46% on 4 GB VRAM). | Lock `OLLAMA_NUM_CTX=2048` across all Ollama calls (incl. startup warmup). |
| **Generation-Layer Prompt-Injection Hardening** | Cost **−1.4 pp** on 208-Q bench (`88.9% → 87.5%`) by increasing false abstentions. | Enforce prompt-injection defense in a pre-generation input classifier, NOT in synthesis system prompts. |

---

## 11. Architecture Decision Records (ADRs)

### ADR-01 — Deterministic-First 3-Layer Router & Verbatim `TABULAR` Short-Circuit
- **Context:** 4B-parameter local LLMs hallucinate counts, sums, and percentages when fed raw student rows, yet pure text-to-SQL fails on ambiguous prose and introduces latency.
- **Decision:** Route queries through `retrieval/normalize.py (Target — M3)` → `L1` deterministic rules → `L2` LLM classifier → `L3` specialized stores, executing `TABULAR` templates/SQL verbatim without LLM re-synthesis while guarding polarity via `NormalizedQuery` and fallback via `TabularResult`.
- **Consequences:** Achieves `21/22 (95.5%)` real TABULAR accuracy and `< 1 ms` warm template latency with zero arithmetic hallucination; requires strict negation/synonym normalization tests to prevent inverted short-circuits.
- **Revisit Trigger:** Only if local 4B models achieve verified `100%` arithmetic fidelity under 4 GB VRAM at `< 200 ms`.

### ADR-02 — Hybrid FAISS + Embedded SQLite FTS5 BM25 RRF over Managed Vector DB
- **Context:** Dense MiniLM embeddings miss exact alphanumeric codes (`BTCOC502`, AICTE approval numbers, rare names), while running Elasticsearch/Qdrant/Milvus exceeds campus 4 GB VRAM / 16 GB RAM budgets and complicates Docker/on-prem ops.
- **Decision:** Pair embedded `faiss.IndexFlatL2` with per-tenant embedded SQLite FTS5 (`bm25.sqlite`) fused via RRF (`k=60`), plus an optional config-gated cross-encoder reranker.
- **Consequences:** Zero external daemon overhead, trivial per-tenant file isolation and backup, sub-50 ms lexical + dense search, and identical FTS5 tokenization semantics shared with Android `brain.db`.
- **Revisit Trigger:** Single-tenant corpus exceeding `50,000` chunks (upgrade FAISS index from `IndexFlatL2` to `IndexHNSWFlat`) or multi-node HA SaaS deployment in v2.0.

### ADR-03 — `GLOBAL` Chunk Fan-Out & `LOCAL` Hybrid Graph+Vector over Community-Summary GraphRAG
- **Context:** On `golden_bench.json`, Microsoft-style community summaries scored **35.1% (20/57)** on `GLOBAL` because small local models drop exact dates/figures during summarization, whereas `LOCAL` pure-vector lost 2-hop links.
- **Decision:** Default `GLOBAL_CHUNK_FANOUT=1` (`k=30`, empirically **82.5%**) and `LOCAL_CONTEXT_MODE="hybrid"` (empirically **81.5%**, 5.5× Naive RAG), while upgrading `summarize_communities.py` with chunk context for optional exploratory summaries.
- **Consequences:** +19.2 pp over GraphRAG-style baseline and +26.4 pp over Naive RAG on 4 GB VRAM; keeps graph extraction focused on high-value multi-hop entity relationships.
- **Revisit Trigger:** Frontier local models (≥ 14B) running routinely on campus hardware that preserve numerical detail during community summarization.

### ADR-04 — Local-First Zero-Egress Default & Pluggable `LLMProvider` w/ Extractive Fallback
- **Context:** Indian college student records include minors' PII regulated by DPDP Act 2023; meanwhile, CPU-only deployments, CI environments, and offline machines may lack Ollama or API keys.
- **Decision:** Keep `ALLOW_EXTERNAL_LLM=0` immutable by default, centralize all LLM calls in `generation/providers.py`, gate `OpenAICompatibleProvider` strictly on explicit opt-in + PII redaction, and provide `ExtractiveFallbackProvider` for deterministic zero-LLM operation.
- **Consequences:** Guarantees zero accidental data egress, enables 100% hermetic testing and CPU-only campus deployments, and supports SSE streaming uniformly across all providers.
- **Revisit Trigger:** Never relax the `ALLOW_EXTERNAL_LLM=0` default.

### ADR-05 — Unified SQLite `manifest.db` (WAL) + Dual DuckDB (`tabular.duckdb` / `analytics.duckdb`) Retention Isolation
- **Context:** `pipeline.py` and `parse.py` had colliding manifest schemas; meanwhile, the Retention Hold Rule prohibits mutating or losing raw student tabular records when deriving analytical schemas.
- **Decision:** Standardize on `parse.py`'s 8-column `manifest.db` with SQLite WAL mode, store validated raw student records and `needs_review` quarantine atomically in `tabular.duckdb` (with shrink-guard), and build `analytics.duckdb` (`exam_results` incl. `department`) strictly via `READ_ONLY` attach.
- **Consequences:** Eliminates schema corruption and `/tmp/manifest.db` bugs, guarantees non-destructive analytics rebuilds, and supports safe concurrent reads during ingestion.
- **Revisit Trigger:** Multi-writer distributed SaaS cluster in v2.0 (migrate manifest/analytics to PostgreSQL + DuckDB read replicas).

### ADR-06 — Offline-First Android SQLite Bundle (`brain.db`) + LiteRT-LM Gemma 4
- **Context:** Students on Tier-2/Tier-3 campuses experience spotty cellular/Wi-Fi connectivity and need zero-cost pocket answers without depending on an always-on campus server.
- **Decision:** Export each tenant into a single self-contained read-only SQLite file (`brain.db`: FTS5 `chunks_fts`, `graph_edges`, `students`, `student_subjects`) queried on-device by Flutter `LocalRetriever` and synthesized by LiteRT-LM `gemma-4-E2B-it-gpu.litertlm`, with instant SQL/FTS usability during model warmup and strictly badged optional Groq fallback.
- **Consequences:** True offline campus operation with zero server load for read-only student Q&A; requires keeping Dart `LocalRetriever` normalization/routing in strict parity with Python `retrieval/normalize.py`.
- **Revisit Trigger:** When campus-wide low-latency LAN/5G + on-device embedding models enable full on-device dense+sparse hybrid search without `adb`/bundle pushes.

### ADR-07 — Pluggable `SourceAdapter` Protocol over Hardcoded DBATU Parser
- **Context:** Hardcoding 3 DBATU result PDF paths inside `parse_tabular.py` blocks non-DBATU Indian universities (SPPU, Shivaji Univ, Mumbai Univ) and MIDC/SME CSV/XLSX adoption.
- **Decision:** Define `adapters/base.py::SourceAdapter` (`can_handle`, `extract_records`) with `DBATUResultPDFAdapter` (adding prefix-derived `department`) and `GenericTabularAdapter` (`.csv`, `.xlsx`, `.md` tables) feeding a shared `record_schema.py` validator.
- **Consequences:** Decouples core DuckDB storage and SQL templates from any single university format; enables 1-day adapter onboarding for new pilot colleges and SMEs.
- **Revisit Trigger:** Standardize adapter plugin discovery via Python entry points when third-party ERP connectors emerge in v2.0.

### ADR-08 — Single-Source Normalized Audit Scorecard (`sum == 1.00`) & Hash-Chained `data/audit.jsonl`
- **Context:** Baseline `audit/scorecard_latest.json` was mock-generated, 12+ runtime checks were mocked, `audit.jsonl` was never written, and weight sums disagreed across 3 files (`0.93` / `1.08` / `1.14`).
- **Decision:** Establish `audit/scorecard.py::CATEGORY_WEIGHTS` (`sum == 1.00`) as the sole source of truth imported by `api/audit_router.py` and served dynamically to `/audit`, replace all mocked checks with live runtime probes across all 21 audits, and append SHA-256 hash-chained records to `data/audit.jsonl` on every HTTP request.
- **Consequences:** Makes the `/audit` console an authentic, investor- and auditor-verifiable governance gate rather than a demo facade; adds negligible `< 1 ms` per-request hash/append overhead.
- **Revisit Trigger:** Add log rotation with signed checkpoint anchors (`audit_YYYY-MM.jsonl`) when single-file audit logs exceed 100 MB in v1.5/v2.0.

## Appendix: Review Addenda

- `AUDIT_REGISTRY` is defined in `api/audit_router.py`; no separate `audit/registry.py` exists in the baseline.
- `pipeline.py` passes a `tempfile.TemporaryDirectory()` to `parse.py`, so the manifest DB is created under the temp dir's parent (e.g. `/tmp/manifest.db`).
- The "30-hour build" copy lives in `dashboard/src/components/mobile/Composer.tsx` (used by `/m`).
- `POST /review/{tenant_id}/{record_id}/resolve`: `record_id` maps to `needs_review.roll_no` (URL-encoded).
- `AndroidManifest.xml` lacks `android.permission.INTERNET` today (Target — M5).
- FR-18 PII scope: see PRD Appendix; includes `dashboard/src/app/m/page.tsx`, `mobile/lib/demo/golden_qa.dart`, `tests/test_live_api.py`, `scripts/test_upgrades.py`, `benchmark_models*.py`, `tests/eval/golden_set.json`.
