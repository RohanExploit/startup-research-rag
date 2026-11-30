# Company Brain (`startup-research-rag`) — Product Requirements Document (PRD)

---

## 1. Document Metadata & Revision Control

| Field | Value |
|---|---|
| **Product Name** | Company Brain (`startup-research-rag`) |
| **Document Type** | Startup-Level Product Requirements Document (PRD) |
| **Version** | `1.0.0` |
| **Status** | Approved Launch Specification (Baseline-Verified) |
| **Owner** | Founder & Product Engineering Lead (`RohanExploit`) |
| **Target Audience** | Investors & Incubators, Pilot Institution Leadership (Principals/Registrars/IT Admins), Product & Engineering Team, Security & Governance Auditors |
| **Linked Documents** | Technical Requirements Document: [docs/TRD.md](TRD.md) · Project Plan & Interface Contracts: [PROJECT.md](../PROJECT.md) · System Overview: [docs/OVERVIEW.md](OVERVIEW.md) · Verified Metrics Ledger: [docs/PITCH_METRICS.md](PITCH_METRICS.md) · Security Baseline: [docs/PHASE_MINUS1_SECURITY.md](PHASE_MINUS1_SECURITY.md) |
| **Last Updated** | 2026-11-29 |

### Revision History

| Version | Date | Author | Summary of Changes |
|---|---|---|---|
| `0.1` | 2026-08-26 | Engineering Lead | Initial Phase 4 product design notes and Android thin-client spec. |
| `1.0.0` | 2026-11-29 | Product & Architecture Team (M2) | Full startup-grade PRD aligning all multi-surface capabilities (API, Operator Console, `/m` PWA, Offline Android, Bots), 24 testable FRs (`FR-01`..`FR-24`), verified baselines vs. launch SLAs, DPDP 2023 privacy governance, GTM tiers, and roadmap. |

### Epistemic & Scope Labeling Legend

To maintain strict investor and engineering honesty, every quantitative claim and planned artifact in this PRD carries an explicit tag:

- **`[Measured Baseline]`** — Directly observed from repository code inspection, frozen benchmark runs (`golden_bench.json`, `golden_set.json`, `paraphrase_set.json`), or runtime performance profiles.
- **`[Public Macro Figure]`** — Public third-party domain statistics (not proprietary measurements).
- **`[Target — v1.0 / v1.5 / v2.0]`** — Forward SLA, accuracy, or adoption commitment for the specified release milestone.
- **`[Proposed Target Packaging]`** — Proposed commercial packaging and pricing model to be validated during initial institutional pilots.
- **`(Target — M3/M4/M5)`** — Module, endpoint, adapter, or configuration knob specified in `PROJECT.md` Milestones M3–M5 and [docs/TRD.md](TRD.md), not yet present in the pre-M3 repository baseline.

---

## 2. Executive Summary

### 2.1 Mission & Vision
**Company Brain** (*"Ask your institution's data anything. On a laptop. Offline."* / *"Your college's answers, in your pocket — running on your phone."*) turns an organization's fragmented PDFs, spreadsheets, academic result sheets, circulars, and policy handbooks into an accurate, cited, **private-by-default** Q&A system that runs locally on consumer hardware (a 4 GB VRAM laptop GPU or an offline Android smartphone) with **₹0 marginal per-query cost**.

### 2.2 Core Architectural Thesis
Institutional knowledge fails standard Naive RAG because institutional questions span **four incompatible data shapes**: exact relational calculations, direct handbook fact lookup, cross-document multi-hop reasoning, and corpus-wide synthesis. Company Brain solves this through a **3-layer deterministic-first query router** (`L1` regex/keyword rules → `L2` local LLM classifier → `L3` specialized store dispatch) over four purpose-built retrieval engines:

1. **`TABULAR`**: Parameterized SQL templates, intent handlers, and read-only guarded text-to-SQL over DuckDB — delivering exact computed numbers with zero LLM arithmetic hallucination.
2. **`FACT`**: Dense vector search (FAISS) upgraded in v1.0 with sparse lexical BM25/FTS5 Reciprocal Rank Fusion (`retrieval/hybrid_search.py (Target — M3)`) for precise policy, handbook, and subject-code lookup with source citations.
3. **`LOCAL`**: Hybrid 2-hop NetworkX knowledge-graph neighborhood edges combined with retrieved passage chunks (`LOCAL_CONTEXT_MODE=hybrid`) for cross-document multi-hop relational reasoning.
4. **`GLOBAL`**: Broad corpus-wide chunk fan-out (`GLOBAL_CHUNK_FANOUT=1`, `k=30`), empirically validated at **82.5%** forced-route accuracy vs. **35.1%** for community-summary GraphRAG **`[Measured Baseline]`**.

### 2.3 Honest Baseline vs. v1.0 Launch Thesis
Company Brain already has strong empirical proof on its core retrieval architecture running completely offline on a **4 GB VRAM NVIDIA RTX 2050 laptop** (`qwen3:4b-instruct-2507-q4_K_M`, `ALLOW_EXTERNAL_LLM=0`, zero cloud calls):

- **88.9% (185/208)** overall accuracy on the 208-question SIT World-Model benchmark vs. **62.5% (130/208)** Naive RAG (+26.4 pp) and **69.7% (145/208)** GraphRAG-style (+19.2 pp) **`[Measured Baseline]`**.
- **20/20 (100%)** unanswerable abstention (zero invented institutional answers) and **4.6×** above the **19.2%** rotated-scorer artifact floor **`[Measured Baseline]`**.
- **21/22 (95.5%)** real-corpus `TABULAR` accuracy on 369 DBATU students / 2,952 subject rows and **1.85 s** median query latency **`[Measured Baseline]`**.

Equally important, we state our current pre-launch baseline candidly:
- **Commercial Baseline:** **0 paying customers**, **0 signed design partners**, and **0 institutions currently running in production** **`[Measured Baseline]`**.
- **Critical Pre-Launch Engineering Gaps Resolved by v1.0 (Milestones M3–M5):**
  1. **Tabular Negation & Synonym Traps:** *"How many students did not pass?"* currently matches `"pass"` and returns the PASS count (`334`) verbatim; paraphrase stability sits at **60% (6/10 groups)** **`[Measured Baseline]`**.
  2. **Broken End-to-End Upload & Ingestion:** `pipeline.py` collides with `ingestion/parse.py`'s `manifest.db` schema; `/upload/{id}/process` only runs parsing (skipping chunking, embedding, indexing, and router cache invalidation) while the UI inaccurately displays *"Promoted to live database."*
  3. **Mocked Governance Scorecard:** `audit/scorecard_latest.json` was generated from `mock_results`, 12+ runtime checks in `api/audit_router.py` are mocked, no hash-chained `data/audit.jsonl` middleware exists, and three conflicting category weight tables sum to **0.93**, **1.08**, and **1.14** **`[Measured Baseline]`**.
  4. **Hardcoded DBATU Coupling & Exposure Defaults:** `parse_tabular.py` hardcodes DBATU paths and leaves `exam_results.department = NULL`; `start.py` does not refuse `--host 0.0.0.0` when `REQUIRE_API_KEY=0`; committed developer PII exists in `auth/allowlist.json` and `bots/telegram_bot.py`.
  5. **Multi-Surface Parity Gaps:** Dashboard hardcodes `API_BASE` and tenant lists with no SSE streaming; Android exports `graph_edges` without querying them and misses SGPA-threshold/negation parity; chat bots omit `X-API-Key`.

### 2.4 Strict Separation of the Three Institutional Worlds
Product, engineering, and evaluation teams MUST NEVER conflate the repository's three isolated institutional corpora:

| World / Corpus | Storage Location | Institution & Scope | Purpose & Visibility |
|---|---|---|---|
| **1. Real Dev/Pilot Corpus (`tenant_1`)** | Gitignored `data/tenants/tenant_1/` (0 files in git) | Real **DBATU, Lonere** Computer/AI semester result sheets (369 students, 2,952 subject rows) + **DACOE, Karad** docs & conference brochures (161 docs total; 745 vectors post-PII eviction; ~90% synthetic filler docs). | Authorized for local laptop processing only. Used for real-corpus regression canary (`golden_set.json`, 46 Q) & `paraphrase_set.json` (42 phrasings). **Never committed to git or exposed unauthenticated.** |
| **2. Public Synthetic Student Corpus (`corpus/out/`)** | Committed in git (`corpus/out/`, 47 PDFs, 207.6 KB) | Fictional **Konkan Ratna Institute of Engineering and Technology (KRIET)**, Ratnagiri (affiliated to real DBATU, Lonere). 100% PII-free (`+91 90000 xxxxx` synthetic phone block). | Public, reproducible one-command `demo_college` bootstrap (`scripts/bootstrap_demo_tenant.py (Target — M4)`) and PII-free mobile `brain.db` demos. |
| **3. Synthetic Eval Benchmark Worlds (`tests/eval/bench/`)** | `tenant_bench` & `tenant_bench_sql` | Fictional **Sahyadri Institute of Technology (SIT)**, Karad (affiliated to real Shivaji University, Kolhapur). `tenant_bench`: 30 Markdown docs / 208 Qs; `tenant_bench_sql`: 120 students / 840 rows / 15 SQL Qs. | Uncontaminated benchmark worlds for frozen RUN/SCORE architectural experiments and McNemar significance gates. |

---

## 3. Problem Statement & Market Opportunity

### 3.1 The Problem: Fragmented Institutional Memory & Cloud RAG Failure in Tier-2/Tier-3 India
Every college office in India already possesses the ground truth students, parents, and faculty need — scattered across university result gazette PDFs, Excel fee sheets, attendance defaulter notices, AICTE/university circulars, exam timetables, scholarship PDFs, and placement notices. Yet daily institutional Q&A breaks down across three channels:

1. **Students & Parents** rely on (a) **WhatsApp rumours** from seniors (frequently outdated or wrong about fee deadlines, attendance condonation, or supplementary rules), (b) **physical queues** outside the administrative office during narrow office hours, and (c) **blurry phone photos** of physical notice boards.
2. **Faculty, Registrars & Exam Cells** act as human lookup engines — manually scanning 100-page university result PDFs to count backlogs, identify subject failure bottlenecks, verify SGPA thresholds, or answer repetitive policy queries.
3. **Why Cloud RAG Fails This Market:**
   - **Privacy & Legal Risk (DPDP Act 2023):** Student academic records, roll numbers, marks, fee receipts, and parent details contain personal data and frequently **minors' PII**. Principals and IT admins cannot legally or ethically paste student result sheets into third-party US-hosted cloud LLM APIs.
   - **Prohibitive Per-Query Economics:** Cloud API token costs scale linearly with student queries (especially during exam-result and admission peaks), creating unpredictable monthly bills that Tier-2/Tier-3 colleges reject.
   - **Connectivity & Infrastructure Reality:** Campus Wi-Fi and rural/semi-urban student mobile data are intermittent; institutions need software that works on an existing campus PC/laptop and offline on students' Android phones.

### 3.2 Market Opportunity & Expansion Path
- **Primary Beachhead — Indian Higher Education:** **~43,000 colleges and ~4 crore (~40M) students `[Public Macro Figure]`**, with initial geographic focus on Tier-2/Tier-3 engineering, polytechnic, and degree colleges across Maharashtra (DBATU, Shivaji University, SPPU ecosystems) where result PDF formats and compliance workflows are well understood.
- **Secondary Expansion Verticals (v1.5–v2.0):**
  1. **MIDC & Industrial Clusters:** Manufacturing and industrial units managing vendor records, safety/compliance filings, quality SOPs, and purchase registers without dedicated IT teams.
  2. **Mid-Size Businesses (SMEs):** Organizations running operations across PDFs, Excel spreadsheets, and WhatsApp/Telegram that cannot afford or safely adopt global cloud knowledge platforms.
- **Phase 2 Commercial Direction (`v2.0 Enterprise` — Explicitly Out of Scope for v1.0):** Proactive operational and financial oversight (automated detection of unbilled work, overdue receivables, duplicate payments, and lapsing contracts).
- **Commercial Validation Plan:** Grounded in the 6-month ₹4,50,000 Business Development Fund plan (covering compute, 3 institutional pilots, DPIIT registration by Month 3, and business development), targeting **3 live college pilots** and **first paying customer + written case study by Month 6** **`[Target — v1.0 / Pilot]`**.

---

## 4. ICP, Target Personas, JTBD & End-to-End User Journeys

### 4.1 Ideal Customer Profile (ICP)
- **Beachhead ICP (v1.0):** Private/aided Tier-2 & Tier-3 engineering, polytechnic, or degree college in India (500–5,000 students; 30–250 faculty), with an existing exam cell/registrar office, an IT coordinator, at least one campus workstation/laptop (or low-cost RTX-class GPU desktop), and recurring student/parent administrative query volume.
- **Secondary ICP (v1.5–v2.0):** Multi-campus trusts, university-affiliated clusters, and 50–500 person MIDC manufacturing firms / Indian SMEs handling sensitive local PDFs and spreadsheets.

### 4.2 Persona Profiles & Jobs-to-be-Done (JTBD)

| Persona | Primary Surfaces | Core Jobs-to-be-Done (JTBD) | Primary Frustrations Today |
|---|---|---|---|
| **P1: Student & Parent** | Offline Android App, `/m` Mobile Web PWA, Telegram / WhatsApp Bots | *"When a fee deadline, exam schedule, scholarship notice, or semester result drops, I want an instant, verified answer on my phone — even offline — so I don't miss deadlines, queue at the office, or trust WhatsApp rumours."* | Contradictory senior rumours; office closed after 5 PM; scrolling 50-page PDFs on mobile; poor campus connectivity. |
| **P2: Faculty / Registrar / Exam Cell** | Desktop Operator Console (`/`, `/review`, `/documents`) | *"When preparing exam-cell reports, backlog lists, or academic council briefs, I want exact counts, rosters, and cited circulars in seconds — and a quick queue to fix malformed parsed rows — without manual spreadsheet formulas or LLM math errors."* | Manual Excel tallying across DBATU PDFs; fear of silent counting mistakes (e.g., treating `AB` as fail instead of `8.5 PASS`); unverified OCR rows. |
| **P3: Institution IT Admin** | Self-Hosted Docker / Laptop Runtime, `/upload`, `/documents`, `/tenants`, `/health` | *"When new circulars, timetables, or non-DBATU CSV/XLSX registers arrive, I want to upload and index them with one click while guaranteeing student PII never leaves our campus network under DPDP Act 2023."* | Broken upload pipelines; hardcoded university parsers; accidental open network exposure; cloud LLM compliance rejections from management. |
| **P4: Platform Operator / Founder** | `/audit`, `/tenants`, CLI (`bootstrap_demo_tenant.py`, `export_mobile_bundle.py`), Eval Suite | *"When onboarding a new pilot college or shipping a release, I want live proof that all 5 security/integrity gates pass, every API call is hash-chained, benchmark accuracy didn't regress, and a clean mobile `brain.db` bundle exports reproducibly."* | Mocked audit scorecards; conflicting weight math; manual multi-step onboarding; zero out-of-the-box demo corpus on fresh clone. |

### 4.3 Concrete End-to-End User Journeys

#### Journey 1 — Student / Parent (Offline Android App & `/m` Web PWA)
- **Happy Path (Policy & Multi-Hop Lookup):** A KRIET Computer Engineering student opens the offline Android app on a bus with zero cellular signal (`StatusBar`: `OFFLINE · MODEL READY`). They ask: *"What is the attendance condonation procedure and who is the HOD of Computer Engineering?"*
  1. `LocalRetriever` executes hybrid FTS5 + `graph_edges` 2-hop lookup (`LOCAL` route), distinguishing **Dr. Manasi Kadam** (HOD COMP) from distractor **Dr. Prashant Kadam** (HOD EXTC).
  2. On-device Gemma 4 streams a grounded answer with exact policy thresholds (65%–75% condonable defaulter tier, <65% debarred) and displays source chips (`26_attendance_condonation.pdf`, `svc_19_spoc_directory.pdf`).
- **Happy Path (Own Result Lookup):** On `/m` PWA connected to campus Wi-Fi, the student enters their 14-digit roll number. The backend routes via `L1` deterministic regex (`TABULAR`), queries DuckDB verbatim, renders a color-coded `StudentCard` (`AB` = green PASS at 8.5, `FF` = red FAIL, `AU` = amber AUDIT), and shows the exact `debug_sql` in the Evidence drawer.
- **Failure / Abstention Path:** The student asks *"What was KRIET's NIRF ranking in 2026?"* (absent from corpus). The system abstains cleanly: *"I don't have enough information to answer that."* If they ask a general concept (*"What is Dijkstra's algorithm?"*), the system replies with the explicitly prefixed dual-branch notice: *"I don't have enough information to answer that from your documents. General knowledge (not from your institution's records): ..."*

#### Journey 2 — Faculty / Registrar / Exam Cell (Desktop Operator Console)
- **Happy Path (Negation-Safe Analytics & Quarantine Resolution):** Before an academic council meeting, the Exam Cell Officer opens `/` and asks: *"How many students did not pass?"* followed by *"Which paper has the most failures?"* and *"List students scoring 8 or higher SGPA."*
  1. `retrieval/normalize.py (Target — M3)` detects negation (`"did not pass"` → `negated=True`, flips polarity to `FAIL`), normalizes `"paper" → "subject"`, and normalizes `"scoring 8 or higher"` → SGPA threshold `≥ 8.0`.
  2. All three queries execute exact parameterized SQL templates against `analytics.duckdb` (`< 25 ms` cold / `< 1 ms` warm) and render multi-row results in a shared sortable `<DataTable>` with expandable `debug_sql`.
  3. The officer visits `/review`, inspects a quarantined `needs_review` student record (with `flags`, `gap`, and `raw_block`), and clicks **Approve** (promoting it via `POST /review/{tenant_id}/{record_id}/resolve (Target — M4)`) or **Reject** (archiving it with audit logging).
- **Failure / Guardrail Path:** A faculty member (non-privileged role when `PII_ROLE_GATE=1`) requests *"List students who failed at least 2 subjects."* The router applies PII role redaction, returning aggregate counts without exposing student names or roll numbers. If they ask an out-of-domain tabular-worded question (*"How many fee installments are allowed for hostel?"*), `TabularResult(ok=False, allow_fact_fallback=True)` cleanly falls back `TABULAR → FACT` while preserving `original_qtype="TABULAR"` and `fallback_reason`.

#### Journey 3 — Institution IT Admin (Self-Hosted Deployment & Live Document Upload)
- **Happy Path (Onboarding & Live Upload):** The IT Admin launches the stack via `docker-compose up` with `REQUIRE_API_KEY=1`, `ALLOW_EXTERNAL_LLM=0`, and `LLM_PII_REDACTION=1`. They create a new tenant via `/tenants` (`POST /tenants`), upload a CSV fee schedule (`GenericTabularAdapter (Target — M4)`) and a new exam circular PDF via drag-and-drop on `/upload`.
  1. `/upload/{id}/status` streams honest per-stage progress across `{parse, chunk, embed, index, tabular, graph}`.
  2. Once all stages finish, the backend invalidates the cached router for that tenant. Within 2 seconds, queries on `/` immediately cite the newly uploaded circular without restarting the server.
- **Failure / Security Path:** If the IT Admin accidentally runs `python start.py --host 0.0.0.0` while `REQUIRE_API_KEY=0`, the server refuses to start with a clear fail-safe security error. If an uploaded CSV contains >5 chunks of bulk student email PII, `bulk_pii_sources()` automatically excludes it from vector indexing and records the eviction in the manifest flags.

#### Journey 4 — Platform Operator / Founder (Governance, Audit & Mobile Export)
- **Happy Path (Release Gate & Pilot Packaging):** Before handing a pilot build to a college, the Operator runs `python scripts/bootstrap_demo_tenant.py` to build `demo_college` from the 47 committed KRIET PDFs, opens `/audit` to stream all 21 live runtime audit checks, confirms all 5 deployment-blocking gates (`01, 03, 06, 07, 10`) pass and `weighted_score >= 80%` (using normalized `CATEGORY_WEIGHTS` summing to `1.00`), verifies `data/audit.jsonl` hash-chain integrity, and exports a clean `brain.db` via `scripts/export_mobile_bundle.py --tenant demo_college`.
- **Failure / Gate-Block Path:** If Gate `10` (Authorization RBAC) or Gate `06` (Multi-Tenant Isolation) fails during live execution, `/audit` flags `production_ready: false` with the exact failing sub-checks, blocking deployment.

---

## 5. Product Principles & Non-Negotiables

1. **Zero Confidently-Wrong Answers (Abstention > Hallucination):**
   - An honest *"I don't have enough information to answer that."* is strictly superior to a fluent hallucination.
   - Institutional facts and general knowledge MUST NEVER be blended silently; general-knowledge fallbacks MUST carry the explicit disclaimer prefix.
   - Verbatim `TABULAR` short-circuits MUST NEVER invert user polarity (e.g., returning PASS counts for *"did not pass"*), and MUST NEVER treat DBATU grade `AB` (8.5 PASS) as a failure.
2. **Local-First Privacy & DPDP Act 2023 Compliance:**
   - `ALLOW_EXTERNAL_LLM=0` MUST be the immutable default; zero document text or query payload may leave the machine unless an administrator explicitly opts in.
   - Minors' and students' PII is protected via four defense-in-depth layers: (a) local zero-egress execution, (b) bulk-PII vector eviction (`VECTOR_PII_EMAIL_BULK_THRESHOLD=5`), (c) configurable `PII_ROLE_GATE` and `LLM_PII_REDACTION`, and (d) the **Retention Hold Rule** (no derived student data is silently deleted without explicit authorization).
   - Non-loopback binds (`--host 0.0.0.0`) MUST fail closed unless `REQUIRE_API_KEY=1`. Zero personal PII (phone numbers, Telegram IDs, real student names) may ever be committed to git.
3. **Multi-Surface Parity:**
   - Whether a user asks via Desktop Console, `/m` PWA, Offline Android App, Telegram, or WhatsApp, identical questions MUST share consistent negation/synonym normalization, route semantics (`FACT`/`LOCAL`/`GLOBAL`/`TABULAR`), abstention phrasing, and source citations.
4. **Honest Operational Telemetry:**
   - Every UI progress state, health check, audit scorecard, and fallback notice MUST reflect real runtime state.
   - No fake *"Promoted to live database"* copy before indexing completes; no mocked audit scorecards; no hidden cloud API calls (mobile Groq fallback MUST ALWAYS display `[Answered via Groq cloud - network was used for this answer.]`).

---

## 6. Detailed Functional Requirements (`FR-01` – `FR-24`)

### Group A — Multi-Route Query, Citations & Hybrid Retrieval

#### `FR-01` — 4-Route Query Classification & Provenance Preservation
- **Priority:** `P0` | **Milestone:** `M3` | **Personas:** All (`P1`–`P4`)
- **Requirement:** The query engine MUST classify every question into one of four routes (`FACT`, `LOCAL`, `GLOBAL`, `TABULAR`) via the 3-layer router (`L1` deterministic rules → `L2` LLM classifier → `L3` dispatch) and return complete provenance metadata (`sources`, `original_qtype`, `route_trace`, `debug_sql`, `provider`, `tabular_short_circuit`), including when `LOCAL` degrades to `graph_miss_vector` or `TABULAR` falls back to `FACT`.
- **Acceptance Criteria:**
  - **Given** a tenant with indexed documents and graph data, **When** a `LOCAL` query has zero entity matches (`graph_miss_vector`), **Then** `metadata["sources"]` MUST contain the non-empty list of retrieved `{source, section}` dicts from the vector fallback (never an empty list).
  - **Given** a `TABULAR` query routed to `POST /query`, **When** a SQL template or dynamic SQL executes, **Then** `QueryResponse.debug_sql` (top-level) AND `metadata["debug_sql"]` MUST both contain the exact executed SQL string, and `metadata["tabular_short_circuit"]` MUST be `true`.
  - **Given** a `TABULAR` query that falls back to `FACT`, **When** `POST /query` responds, **Then** `query_type` MUST equal `"FACT"`, `original_qtype` MUST equal `"TABULAR"`, and `metadata["route_trace"]` MUST record `["TABULAR", "FACT"]`.

#### `FR-02` — Dual-Branch Institutional Abstention
- **Priority:** `P0` | **Milestone:** `M3` | **Personas:** `P1`, `P2`
- **Requirement:** Unanswerable institutional queries MUST return the exact abstention phrase (`"I don't have enough information to answer that."`), while general-knowledge conceptual questions absent from the corpus MUST carry the explicit non-institutional disclaimer prefix.
- **Acceptance Criteria:**
  - **Given** an indexed corpus lacking any mention of a college's NIRF ranking or a nonexistent roll number `9999999999`, **When** queried via `POST /query` or Android offline retriever, **Then** the response MUST abstain without fabricating figures or names (100% abstention on the 20 unanswerable SIT benchmark questions).
  - **Given** a general conceptual question (e.g., *"What is normalization in databases?"*) absent from institutional docs, **When** answered by an LLM provider, **Then** the answer MUST start with *"I don't have enough information to answer that from your documents."* before any general-knowledge explanation.

#### `FR-03` — Hybrid Dense + Sparse BM25/FTS5 Retrieval (RRF) & Optional Reranker
- **Priority:** `P0` | **Milestone:** `M3` | **Personas:** `P1`, `P2`, `P3`
- **Requirement:** Combine dense FAISS search (`all-MiniLM-L6-v2`) with per-tenant SQLite FTS5 BM25 lexical search (`bm25.sqlite`) via Reciprocal Rank Fusion (`RRF_K=60`, toggleable via `HYBRID_SEARCH_ENABLED`), plus an optional config-gated cross-encoder reranker (`RERANK_ENABLED`).
- **Acceptance Criteria:**
  - **Given** a tenant indexed with both `faiss.index` and `bm25.sqlite` containing exact alphanumeric codes (e.g., `BTCOC502`, `F.No. Western/1-3927456108/2026/EOA`, `Kokanotsav`), **When** queried with `HYBRID_SEARCH_ENABLED=1`, **Then** chunks containing the exact lexical token MUST rank in the top-3 fused candidates even if dense cosine similarity alone ranks them lower.
  - **Given** `HYBRID_SEARCH_ENABLED=0`, **When** a query runs, **Then** the retriever MUST return pure FAISS dense results without error and preserve identical chunk dict keys (`text`/`content`, `source_file`, `chunk_id`, `score`).
  - **Given** `RERANK_ENABLED=1` with a configured cross-encoder, **When** candidates are fused, **Then** returned chunk dicts MUST include a numeric `rerank_score` and be ordered descending by `rerank_score`.

#### `FR-04` — Corpus-Versioned Query Cache & Bounded Router Lifecycle
- **Priority:** `P1` | **Milestone:** `M3` / `M4` | **Personas:** `P3`, `P4`
- **Requirement:** Bound per-tenant query caches and the API `routers` cache (`ROUTER_CACHE_MAX_SIZE`) with LRU eviction and corpus-version invalidation; cleanly close all async HTTP clients on application shutdown.
- **Acceptance Criteria:**
  - **Given** `ROUTER_CACHE_MAX_SIZE=4` and 6 distinct tenants queried sequentially, **When** the 5th and 6th tenants load, **Then** the least-recently-used router instances MUST be evicted so active cached routers never exceed `4`.
  - **Given** a tenant whose index files are updated on disk (mtime/corpus version changes), **When** an identical query is re-executed, **Then** the cache MUST miss and recompute from the fresh index.
  - **Given** FastAPI lifespan shutdown, **When** the server stops, **Then** both `generation` and `retrieval` `httpx.AsyncClient` instances MUST be cleanly closed with zero unclosed-client resource warnings.

---

### Group B — Negation/Synonym-Safe Tabular Analytics & Quarantine Review

#### `FR-05` — Query Polarity, Synonym & Word-Boundary Normalization
- **Priority:** `P0` | **Milestone:** `M3` | **Personas:** `P1`, `P2`
- **Requirement:** Introduce `retrieval/normalize.py (Target — M3)` producing `NormalizedQuery` before `L1` routing and SQL template matching to handle negation polarity, domain synonyms, and strict word boundaries.
- **Acceptance Criteria:**
  - **Given** `"How many students did not pass?"`, `"How many students didn't pass?"`, `"How many students have not cleared?"`, or `"What percentage of students did not pass?"`, **When** normalized and executed against `analytics.duckdb`, **Then** `NormalizedQuery.negated` MUST be `True` and the engine MUST return the `FAIL` count/percentage (e.g., `35` / `9.5%` on `tenant_1`; `28` / `23.3%` on `tenant_bench_sql`), NEVER the `PASS` count.
  - **Given** `"Which paper has the most failures?"` or `"Students scoring 8 or higher"`, **When** normalized, **Then** `"paper"` MUST map to `"subject"` (`subject_failure_counts`) and `"scoring 8 or higher"` MUST route to `count_sgpa_at_least(8.0)`.
  - **Given** `"What is the laptop policy?"` or `"desktop lab hours"`, **When** classified by `L1` router, **Then** substring `"top "` MUST NOT trigger `TABULAR` routing (strict `\btop\b` word boundary); both queries MUST route to `FACT`.

#### `FR-06` — Structured `TabularResult` & Reliable `TABULAR→FACT` Fallback
- **Priority:** `P0` | **Milestone:** `M3` | **Personas:** `P1`, `P2`
- **Requirement:** Replace truthy error strings in `retrieval/tabular_queries.py` with structured `TabularResult` (`ok`, `answer`, `sql`, `row_count`, `error_kind`, `error_message`, `allow_fact_fallback`) so `router.py` distinguishes honest zero counts from errors/misses and reliably executes `TABULAR→FACT` fallback.
- **Acceptance Criteria:**
  - **Given** a tabular-worded policy question not present in `students`/`student_subjects` (e.g., *"How many hostel seats are reserved for first-year students?"*) with `TABULAR_FACT_FALLBACK=1`, **When** tabular execution returns `TabularResult(ok=False, error_kind="empty_result"|"llm_unavailable"|"no_db", allow_fact_fallback=True)`, **Then** `router.py` MUST invoke `_fact_context()` and return the grounded handbook answer with `original_qtype="TABULAR"`.
  - **Given** a valid aggregate query whose true database count is `0` (e.g., *"How many students scored 10.0 SGPA?"*), **When** executed, **Then** `TabularResult(ok=True, row_count=1, answer="0 students ...")` MUST NOT fall back to `FACT` and MUST return `0` verbatim.

#### `FR-07` — Deterministic-First Student Lookup & Disambiguation
- **Priority:** `P0` | **Milestone:** `M3` | **Personas:** `P1`, `P2`
- **Requirement:** `get_student_by_name` MUST check deterministic roll-number regex and name-token extraction BEFORE invoking any LLM identifier extractor, and return clickable disambiguation options when multiple fuzzy matches exist without a clear winner.
- **Acceptance Criteria:**
  - **Given** Ollama is offline (`ALLOW_EXTERNAL_LLM=0`) and a user queries `"Result for roll 23067571242024"` or `"Marks of Aarav Sharma"`, **When** `get_student_by_name` runs, **Then** it MUST resolve deterministically from DuckDB in `< 50 ms` without making any LLM HTTP call.
  - **Given** a surname matching ≥2 students without a clear rapidfuzz lead (`<= 5` points), **When** queried, **Then** the response MUST return structured disambiguation candidates (roll no + name) rather than guessing one student.

#### `FR-08` — Guarded Text-to-SQL & DBATU Grade Scale Integrity
- **Priority:** `P0` | **Milestone:** `M3` | **Personas:** `P2`, `P3`
- **Requirement:** Dynamic text-to-SQL MUST enforce `config.SQL_ALLOWED_TABLES` and `config.SQL_ROW_LIMIT` (fixing dead config knobs), read-only `SELECT`-only AST/regex checks, DuckDB file-scan blocking, 10s interruptible timeout, 1 execution-error self-correction retry, all-NULL abstention, and canonical DBATU grading (`AB = 8.5 PASS`, `FF = FAIL`, `AU = AUDIT`).
- **Acceptance Criteria:**
  - **Given** `config.SQL_ROW_LIMIT=50` and `config.SQL_ALLOWED_TABLES={"students", "student_subjects", "needs_review"}`, **When** `_sanitize_sql` validates an unbounded `SELECT * FROM students`, **Then** it MUST append `LIMIT 50` (not hardcoded `200`) and allow `needs_review` only when present in `config.SQL_ALLOWED_TABLES`.
  - **Given** any mutation/exfiltration SQL (`DROP TABLE`, `COPY ... TO`, `SELECT * FROM '/etc/passwd'`, multi-statement `; SELECT`), **When** passed to `_sanitize_sql`, **Then** it MUST be rejected (`error_kind="guardrail_rejected"`) before reaching DuckDB.
  - **Given** a student with grade `AB` and zero `FF` grades, **When** computing failures or SGPA, **Then** `AB` MUST be treated as `8.5` grade points (`is_fail=False`, `PASS`).

#### `FR-09` — Quarantine Review Queue Resolution
- **Priority:** `P1` | **Milestone:** `M4` / `M5` | **Personas:** `P2`, `P3`
- **Requirement:** Operators MUST be able to inspect quarantined `needs_review` records and resolve them via `POST /review/{tenant_id}/{record_id}/resolve (Target — M4)` (action: `approve` or `reject`, optional correction notes), updating DuckDB atomically and recording an audit trail entry.
- **Acceptance Criteria:**
  - **Given** a quarantined record in `needs_review` for `tenant_1` and an authenticated `admin` principal, **When** `POST /review/tenant_1/{roll_no}/resolve` is called with `{"action": "approve"|"reject", "notes": "..."}`, **Then** the record MUST be atomically removed/marked resolved in `needs_review` (and promoted to `students` on valid approval), returning HTTP `200`, and subsequent `GET /review` MUST no longer show it as pending.
  - **Given** a non-admin tenant key calling `POST /review/{other_tenant}/{id}/resolve`, **When** submitted, **Then** the API MUST reject with HTTP `403`.

---

### Group C — Pluggable LLM Providers & Real-Time Streaming

#### `FR-10` — Pluggable `LLMProvider` with Zero-Egress Gate & Extractive Fallback
- **Priority:** `P0` | **Milestone:** `M3` | **Personas:** `P3`, `P4`
- **Requirement:** Abstract all LLM inference behind `generation/providers.py (Target — M3)` implementing `LLMProvider` (`OllamaProvider`, `OpenAICompatibleProvider` for NVIDIA NIM/Groq/OpenAI strictly gated by `ALLOW_EXTERNAL_LLM=1` + API key, and `ExtractiveFallbackProvider` for deterministic zero-LLM/offline operation).
- **Acceptance Criteria:**
  - **Given** `ALLOW_EXTERNAL_LLM=0` (default) even if `NVIDIA_API_KEY` or `OPENAI_API_KEY` is set, **When** `OpenAICompatibleProvider` is requested or Ollama is unreachable, **Then** zero outbound network requests to external LLM hosts MAY occur; the system MUST fall back to `ExtractiveFallbackProvider` (returning grounded extractive excerpts with citations, or exact institutional abstention when context is empty/irrelevant).
  - **Given** `ALLOW_EXTERNAL_LLM=1`, `LLM_PII_REDACTION=1`, and a valid external key, **When** `OpenAICompatibleProvider.generate()` runs, **Then** roll numbers (10–15 digits), email addresses, and phone numbers MUST be masked before external transmission, and `QueryResponse.provider` MUST report the active provider name.

#### `FR-11` — Async SSE Token Streaming (`POST /query/stream`)
- **Priority:** `P0` | **Milestone:** `M3` / `M4` | **Personas:** `P1`, `P2`
- **Requirement:** Provide `POST /query/stream (Target — M4)` emitting Server-Sent Events (`event: metadata`, `event: token`, `event: done`, `event: error`) for low perceived latency on Desktop Console and `/m` PWA, while supporting immediate client cancellation (`AbortController`).
- **Acceptance Criteria:**
  - **Given** an authenticated `POST /query/stream` request, **When** retrieval completes, **Then** the server MUST immediately emit `event: metadata` (containing `query_type`, `original_qtype`, `sources`, `debug_sql`, `provider`), followed by incremental `event: token` chunks, and terminate with `event: done` (containing full answer & latency_ms).
  - **Given** a `TABULAR` verbatim short-circuit query sent to `POST /query/stream`, **When** SQL completes, **Then** the server MUST emit `metadata`, a single verbatim `token` event, and `done` without invoking the LLM.
  - **Given** the client aborts the HTTP connection mid-stream, **When** disconnected, **Then** the backend MUST halt generation cleanly without leaking tasks or crashing.

---

### Group D — Live Document Upload, Unified Ingestion & Pluggable Adapters

#### `FR-12` — Unified `manifest.db` & End-to-End Incremental Pipeline
- **Priority:** `P0` | **Milestone:** `M4` | **Personas:** `P3`, `P4`
- **Requirement:** Unify `pipeline.py` and `ingestion/parse.py` onto the canonical 8-column `manifest.db` schema (with SQLite WAL mode), fix the `/tmp/manifest.db` temp-directory bug, remove dead stubs (`ingestion/pipeline.py`, `*_temp.py`), stop overwriting repo-root `validation_log.md`, and run all stages end-to-end (parse → chunk → embed → FAISS + BM25 → tabular → graph/communities).
- **Acceptance Criteria:**
  - **Given** a fresh tenant directory with PDFs and Markdown files, **When** `pipeline.run_pipeline(tenant_id)` runs twice consecutively, **Then** run 1 MUST create canonical `data/tenants/<tenant_id>/manifest.db` (zero files created in `/tmp/manifest.db` or repo-root `validation_log.md`), populate FAISS + `bm25.sqlite` + graph + tabular stores, and run 2 MUST skip unchanged files idempotently by SHA-256 `file_hash`.

#### `FR-13` — Honest Multi-Stage Upload Indexing & Hot Cache Invalidation
- **Priority:** `P0` | **Milestone:** `M4` / `M5` | **Personas:** `P3`
- **Requirement:** Wire `POST /upload/{upload_id}/process` to execute the full ingestion pipeline for the uploaded file, expose accurate per-stage progress in `GET /upload/{upload_id}/status` (`stages: {parse, chunk, embed, index, tabular, graph}`), and atomically invalidate `routers[tenant_id]` before marking status `SUCCESS`.
- **Acceptance Criteria:**
  - **Given** a newly uploaded PDF containing a unique synthetic policy fact (e.g., `"Library late fee is Rs. 17 per day"`), **When** `POST /upload/{id}/process` completes with `status == "SUCCESS"`, **Then** every applicable stage in `stages` MUST report `"completed"` (or `"skipped"` if non-tabular), AND an immediate `POST /query` MUST retrieve the new fact with citation without restarting the API server.
  - **Given** a stage fails mid-processing (e.g., corrupt PDF), **When** `GET /upload/{id}/status` is polled, **Then** the failing stage MUST report `"failed"` with an actionable `error` string, and the UI MUST NEVER display `"Promoted to live database"`.

#### `FR-14` — Checkpointed Entity Graph & Contextual Community Summaries
- **Priority:** `P1` | **Milestone:** `M4` | **Personas:** `P2`, `P4`
- **Requirement:** Fix `ingestion/extract_entities.py` to stop excluding `"student"` filenames (which would drop `15_student_handbook.pdf`), align few-shot examples strictly to allowed entity/relation types, add per-file checkpoint/resume, preserve `source_file`/`source_chunk` attributes in `company_brain.graphml`, and enrich `summarize_communities.py` with top representative chunks.
- **Acceptance Criteria:**
  - **Given** a corpus containing `15_student_handbook.pdf`, **When** `process_extractions` runs, **Then** `15_student_handbook.pdf` MUST be processed (not skipped), all emitted node/edge types MUST belong to the allowed schema set, and interrupting/re-running MUST resume from already-checkpointed files without re-calling the LLM.

#### `FR-15` — Pluggable `SourceAdapter` Protocol (DBATU PDF + Generic CSV/XLSX/MD)
- **Priority:** `P0` | **Milestone:** `M4` | **Personas:** `P3`, `P4`
- **Requirement:** Implement `adapters/base.py (Target — M4)` defining `SourceAdapter` (`name`, `can_handle(Path)`, `extract_records(Path) -> tuple[list[dict], list[dict]]`) with two built-in adapters: (1) `DBATUResultPDFAdapter` (CLI-parameterized `parse_tabular.py` + populating `exam_results.department` from subject-code prefixes `BTCOC* → COMP`, `BTAIC* → AI/AIML/AIDS`), and (2) `GenericTabularAdapter` supporting `.csv`, `.xlsx`, and Markdown tables for non-DBATU institutions and SMEs.
- **Acceptance Criteria:**
  - **Given** a valid DBATU result PDF, **When** processed via `DBATUResultPDFAdapter` and `build_exam_results.py`, **Then** `exam_results.department` MUST be populated for mapped prefixes (`BTCOC*`, `BTAIC*`) rather than `NULL`.
  - **Given** a non-DBATU college CSV, XLSX, or Markdown student/fee table with standard columns (`roll_no`, `name`, `sgpa`, `result`, etc.), **When** ingested via `GenericTabularAdapter`, **Then** valid rows MUST populate `tabular.duckdb` + `analytics.duckdb` and schema-invalid rows MUST quarantine cleanly into `needs_review`.

#### `FR-16` — One-Command `demo_college` Bootstrap from Committed 47-PDF KRIET Corpus
- **Priority:** `P0` | **Milestone:** `M4` | **Personas:** `P3`, `P4`
- **Requirement:** Provide `scripts/bootstrap_demo_tenant.py (Target — M4)` so any developer, investor, or pilot evaluator cloning the repository can build a fully queryable, PII-free `demo_college` tenant from the 47 committed KRIET PDFs in `corpus/out/` with a single command.
- **Acceptance Criteria:**
  - **Given** a fresh repository checkout with an empty `data/` directory, **When** `python scripts/bootstrap_demo_tenant.py` executes, **Then** it MUST ingest all 47 PDFs from `corpus/out/` into `data/tenants/demo_college/` (manifest, chunks, embeddings, FAISS, `bm25.sqlite`), print summary counts, and allow immediate `POST /query` answers about KRIET fees, timetables, scholarships, and SPOCs with zero manual setup.

---

### Group E — Multi-Tenant Isolation, Security & DPDP Privacy

#### `FR-17` — Multi-Tenant CRUD, Scoped API Keys, RBAC & Non-Loopback Auth Fail-Safe
- **Priority:** `P0` | **Milestone:** `M4` | **Personas:** `P3`, `P4`
- **Requirement:** Enforce strict tenant isolation across all endpoints (`Principal`), add `POST /tenants (Target — M4)` for admin tenant provisioning, make CORS env-configurable (`CORS_ALLOW_ORIGINS`), and enforce a startup fail-safe in `start.py` refusing non-loopback binds (`--host 0.0.0.0`, etc.) unless `REQUIRE_API_KEY=1`.
- **Acceptance Criteria:**
  - **Given** `REQUIRE_API_KEY=0`, **When** an operator executes `python start.py --host 0.0.0.0`, **Then** the process MUST exit non-zero with an explicit security error before binding the socket.
  - **Given** `REQUIRE_API_KEY=1` and a tenant-scoped API key for `tenant_a`, **When** calling `POST /query`, `GET /documents`, `POST /upload`, or `GET /review` for `tenant_b`, **Then** the API MUST reject with HTTP `403`.
  - **Given** an `admin` API key, **When** `POST /tenants` is called with `{"tenant_id": "pilot_college_1"}`, **Then** the tenant directory layout and canonical `manifest.db` MUST be created safely (rejecting path-traversal IDs like `../etc` with HTTP `400`).

#### `FR-18` — PII Role Gate, Bulk-PII Vector Eviction, Fernet Encryption & Safe Non-Pickle Storage
- **Priority:** `P0` | **Milestone:** `M4` | **Personas:** `P2`, `P3`, `P4`
- **Requirement:** Default `ingestion/embed.py` to `keep_pickle=False` (eliminating unsafe `embeddings.pkl` generation), enforce `0o600` permissions and lazy initialization on `.encryption_key`, scrub committed personal PII from `auth/allowlist.json` and `bots/telegram_bot.py`, and retain bulk-PII vector eviction (`VECTOR_PII_EMAIL_BULK_THRESHOLD=5`) and configurable `PII_ROLE_GATE`.
- **Acceptance Criteria:**
  - **Given** a fresh embedding run via `ingestion/embed.py`, **When** completed, **Then** `embeddings.npy` and `embeddings_chunks.json` MUST exist and `embeddings.pkl` MUST NOT be written by default.
  - **Given** `PII_ROLE_GATE=1` and a user with role `faculty` or `student`, **When** querying a student roster template (`students_failed_at_least`, `toppers_by_sgpa`, `bottom_by_sgpa`, `students_failed_most`), **Then** individual student names and roll numbers MUST be redacted while preserving aggregate statistics.
  - **Given** repository tracked files (`git ls-files`), **When** scanned for developer phone numbers, personal Telegram IDs, or real student names, **Then** zero personal PII instances MUST appear.

---

### Group F — Operator Console & `/m` Web PWA

#### `FR-19` — Env-Configurable Operator Console, SSE Streaming UI, Live `/tenants` & Shared `<DataTable>`
- **Priority:** `P1` | **Milestone:** `M5` | **Personas:** `P2`, `P3`, `P4`
- **Requirement:** Upgrade `dashboard/` to read `NEXT_PUBLIC_API_BASE` (removing hardcoded `127.0.0.1:8000` and Ollama URLs), consume `POST /query/stream` with live token rendering and `debug_sql`/`original_qtype`/`provider` visibility, populate all tenant dropdowns dynamically from `GET /tenants` (plus Create Tenant UI on `/tenants`), and render multi-row tabular/document/review outputs in a shared sortable, filterable `<DataTable>` component.
- **Acceptance Criteria:**
  - **Given** `NEXT_PUBLIC_API_BASE=http://api.campus.local:8000`, **When** the dashboard builds (`npm run build`) and runs, **Then** all API/SSE calls MUST target `http://api.campus.local:8000` with zero hardcoded `127.0.0.1:8000` fetches.
  - **Given** a newly created tenant `demo_college` via `/tenants`, **When** navigating to `/`, `/documents`, `/upload`, or `/m`, **Then** `demo_college` MUST appear automatically in every tenant selector without code edits.
  - **Given** a query returning ≥2 structured records, **When** rendered on `/`, **Then** it MUST display in the shared sortable `<DataTable>` component alongside an expandable Evidence/`debug_sql` panel.

#### `FR-20` — Document Lifecycle Management & `/m` Mobile Web PWA Parity
- **Priority:** `P1` | **Milestone:** `M5` | **Personas:** `P1`, `P3`
- **Requirement:** Add admin document delete (`DELETE /documents/{tenant_id}/{filename}`) and tenant re-index (`POST /documents/{tenant_id}/reindex`) actions on `/documents`, true HTML5 drag-and-drop with unmount-safe polling and honest 6-stage progress on `/upload`, and upgrade `/m` Mobile Web PWA with dynamic tenant list, SSE streaming proxy, and removal of stale hackathon copy.
- **Acceptance Criteria:**
  - **Given** an admin clicks **Delete** on a document in `/documents` (confirming deletion), **When** `DELETE /documents/{tenant_id}/{filename}` succeeds, **Then** the file and manifest entry MUST be removed, indexes rebuilt/invalidated, and the table refreshed immediately.
  - **Given** a user drags and drops a PDF onto `/upload`, **When** processing runs and the user navigates away mid-poll, **Then** the polling timer MUST be cleaned up on unmount (zero background interval leaks) and stage badges MUST mirror `GET /upload/{id}/status.stages`.

---

### Group G — Offline-First Android App & Hardened Chat Bots

#### `FR-21` — Offline Android Retrieval Parity, Data-Driven Curated Answers & Honest Cloud Fallback
- **Priority:** `P1` | **Milestone:** `M5` | **Personas:** `P1`, `P4`
- **Requirement:** Upgrade `mobile/` (`LocalRetriever` and `TabularQueries`) to query `graph_edges` for `LOCAL` 2-hop hybrid retrieval, fix SGPA-threshold (`above N SGPA`) and `"most failures"` routing defects in `golden_qa.dart`, achieve negation/synonym/word-boundary parity with `retrieval/normalize.py`, externalize hardcoded `curated_answers.dart` entries into data-driven JSON/`brain.db` config, and preserve explicit cloud-usage disclosure when Groq fallback triggers.
- **Acceptance Criteria:**
  - **Given** an offline `brain.db` containing `graph_edges`, `chunks_fts`, `students`, and `student_subjects`, **When** all 13 cases in `SelfTestScreen` (`golden_qa.dart`) execute offline, **Then** 13/13 MUST pass (including `"above 8 SGPA"`, `"above 7 SGPA"`, and `"Which subject has the most failures"`), and `"How many students did not pass?"` MUST return the FAIL count verbatim.
  - **Given** a multi-hop relational query matching nodes in `graph_edges`, **When** `LocalRetriever.retrieve()` runs, **Then** it MUST return `route == "LOCAL"` combining 2-hop graph edge facts with FTS5 passages.
  - **Given** on-device Gemma 4 is unavailable and Groq fallback answers a query, **When** displayed in `AskScreen`, **Then** the response MUST visibly include `[Answered via Groq cloud - network was used for this answer.]`.

#### `FR-22` — Hardened Env-Configurable Chat Bots & WhatsApp ToS Isolation
- **Priority:** `P1` | **Milestone:** `M5` | **Personas:** `P1`, `P3`
- **Requirement:** Parameterize `bots/telegram_bot.py` and `bots/whatsapp_bot.py` via environment variables (`API_URL`, `API_KEY`, `TELEGRAM_ADMIN_IDS`, `TELEGRAM_TENANT_ID`), forward `X-API-Key` on all backend requests, enforce Telegram's 4096-character message guard, scrub all hardcoded personal IDs/PII, and isolate WhatsApp outbound delivery behind a pluggable provider interface with explicit Open-WA ToS risk disclosure.
- **Acceptance Criteria:**
  - **Given** `REQUIRE_API_KEY=1` and `API_URL=http://api:8000/query`, **When** Telegram or WhatsApp bot forwards an allowlisted user's query, **Then** it MUST include `X-API-Key` and succeed with HTTP `200` (not `401`).
  - **Given** a backend answer exceeding 4,096 characters on Telegram, **When** replying, **Then** the bot MUST split or safely truncate within Telegram's 4,096-char limit without throwing a Telegram API `BadRequest` error.

---

### Group H — Governance, Live 21-Check Audit Engine & Hash-Chained Audit Log

#### `FR-23` — Live 21-Check Audit Runtime & Single-Source Normalized Scorecard (`sum == 1.00`)
- **Priority:** `P0` | **Milestone:** `M4` / `M5` | **Personas:** `P3`, `P4`
- **Requirement:** Replace all mocked checks in `api/audit_router.py` with genuine runtime probes across all 21 audits (`audit_01`..`audit_21`), consolidate `CATEGORY_WEIGHTS` into a single source of truth in `audit/scorecard.py` summing to **exactly `1.00`** across the 8 active categories (eliminating the `0.93`/`1.08`/`1.14` conflicts and orphan categories), expose `weighted_score` and `category_weights` via `/audit/status` and `/audit/scorecard`, and hydrate `/audit` UI dynamically on mount.
- **Acceptance Criteria:**
  - **Given** `audit/scorecard.py::CATEGORY_WEIGHTS` and `api/audit_router.py`, **When** summed, **Then** `abs(sum(CATEGORY_WEIGHTS.values()) - 1.0) < 1e-9`, zero orphan categories exist, and `weighted_score` is returned alongside `overall_pct` and `gate_passed`.
  - **Given** any of the 5 blocking gate audits (`01`, `03`, `06`, `07`, `10`) fails against live subsystems, **When** `GET /audit/stream` completes, **Then** `gate_passed` MUST be `false` and `production_ready` MUST be `false`.
  - **Given** the `/audit` dashboard loads after a prior run, **When** the page mounts, **Then** it MUST fetch `GET /audit/status` and render the latest persisted run results and authoritative backend weights rather than blank state or hardcoded `93%` UI constants.

#### `FR-24` — Append-Only SHA-256 Hash-Chained `data/audit.jsonl` Request Audit Trail
- **Priority:** `P0` | **Milestone:** `M4` | **Personas:** `P3`, `P4`
- **Requirement:** Add FastAPI middleware writing an append-only, tamper-evident, SHA-256 hash-chained JSONL entry to `data/audit.jsonl` on every HTTP request (`timestamp, request_id, method, path, status_code, tenant_id, role, user_id, query_type, model, outcome, latency_ms, prev_hash, entry_hash`) with genesis `prev_hash = "0" * 64`.
- **Acceptance Criteria:**
  - **Given** 5 consecutive API requests (including `POST /query`, `GET /documents`, and a `401` unauthorized call), **When** `audit_11` verifies `data/audit.jsonl`, **Then** every line MUST parse as valid JSON, line `i`'s `prev_hash` MUST equal line `i-1`'s `entry_hash` (genesis `"0"*64` for line 0), and modifying any single character in an earlier line MUST cause hash-chain verification to fail immediately.

---

## 7. Non-Functional Requirements & SLAs

### 7.1 Latency & Performance SLAs

| Metric / Route | `[Measured Baseline]` | `[Target — v1.0 Launch]` | `[Target — v1.5 / v2.0]` | Measurement Conditions |
|---|---|---|---|---|
| **`TABULAR` Template Query (Warm / Cold)** | `~0.15 ms` warm / `~20 ms` cold (SQL only) | **P50 ≤ 25 ms, P95 ≤ 100 ms** | **P50 ≤ 15 ms, P95 ≤ 60 ms** | `analytics.duckdb`, LLM-free verbatim short-circuit |
| **`TABULAR` Dynamic Text-to-SQL** | `~1,071 ms` mean | **P50 ≤ 1.5 s, P95 ≤ 4.0 s** | **P50 ≤ 1.0 s, P95 ≤ 2.5 s** | Warm Ollama `qwen3:4b`, max 1 retry, 10s hard timeout |
| **`FACT` Query (Buffered E2E)** | `~1.85 s` bench median (all routes) | **P50 ≤ 2.0 s, P95 ≤ 5.0 s** | **P50 ≤ 1.5 s, P95 ≤ 3.5 s** | RTX 2050 4 GB VRAM, `num_ctx=2048`, Hybrid RRF |
| **`LOCAL` Hybrid Graph+Vector Query** | Included in `1.85 s` median (`16.1 s` max) | **P50 ≤ 2.5 s, P95 ≤ 6.5 s** | **P50 ≤ 2.0 s, P95 ≤ 4.5 s** | 2-hop NetworkX + packed 5k-char context |
| **`GLOBAL` Chunk Fan-Out Query** | Included in `1.85 s` median (`16.1 s` max) | **P50 ≤ 3.0 s, P95 ≤ 8.0 s** | **P50 ≤ 2.2 s, P95 ≤ 5.5 s** | `GLOBAL_FANOUT_K=30`, 5k-char budget |
| **SSE Time-To-First-Token (`POST /query/stream`)** | Not yet implemented | **P50 ≤ 0.6 s, P95 ≤ 1.5 s** | **P50 ≤ 0.4 s, P95 ≤ 1.0 s** | Warm Ollama; `TABULAR` TTFT ≤ 50 ms |
| **SentenceTransformer Model Load** | `6,484 ms` cold → `0.001 ms` cached | **≤ 7 s startup; < 1 ms cached** | **≤ 5 s startup; < 1 ms cached** | Process-wide `_MODEL_CACHE` + `_ENCODE_LOCK` |
| **Full-Stack Cold Start (RTX 2050)** | `~90 s` (`15–60 s` idle VRAM reload) | **≤ 60 s cold; warm keep-alive 10m** | **≤ 30 s cold (pre-baked Docker)** | Consumer laptop, 4 GB VRAM, 16 GB RAM |

### 7.2 Accuracy, Abstention & Robustness SLAs

| Metric | `[Measured Baseline]` | `[Target — v1.0 Launch]` | `[Target — v1.5 / v2.0]` |
|---|---|---|---|
| **208-Q SIT Benchmark Overall Accuracy** | **88.9% (185/208)** (`FACT` 95/97, `GLOBAL` 46/57, `LOCAL` 44/54) | **≥ 89.0%** (zero regression; target ≥ 91% via Hybrid RRF) | **≥ 93.0%** |
| **Unanswerable Institutional Abstention** | **100% (20/20)** | **100% (20/20)** (0 confidently-wrong answers) | **100%** (incl. real external-college held-out set) |
| **Wrong-and-Confident Rate on Negation Traps** | Fails (`"did not pass"` returns PASS count) | **0% (0/N)** across all polarity/negation test cases | **0%** |
| **Real Corpus (`tenant_1`) TABULAR Accuracy** | **95.5% (21/22)** | **≥ 95.5% (21/22)**; **100% (15/15)** on `golden_bench_sql.json` | **≥ 98%** across DBATU + Generic adapters |
| **Paraphrase Stability (`paraphrase_set.json`)** | **60% (6/10 groups)** | **≥ 90% (≥ 9/10 groups)** with all groups **correctly** answered (not uniformly wrong) | **≥ 95%** on expanded ≥ 25-group suite |
| **Cross-Document Arithmetic (24 Bonus Qs)** | **58.3% (14/24)** | **≥ 58.3%** (no regression) | **≥ 75%** (calculator/tool-assisted synthesis) |
| **Mobile Offline Self-Test (`golden_qa.dart`)** | 10/13 passing (3 broken SGPA/most-fail routes) | **100% (13/13)** + negation & `LOCAL` graph test cases | **100%** on KRIET 47-PDF + custom campus packs |

### 7.3 Security, Privacy, Portability & Reliability Requirements
- **Zero-Egress Default & DPDP Act 2023:** `ALLOW_EXTERNAL_LLM=0` enforced at code and test level (`test_eval_no_egress.py`); optional external providers MUST enforce `LLM_PII_REDACTION` scrubbing; bulk-email sources (`>5` chunks) automatically evicted from dense/sparse vector indexes; 10-year retention/anonymization policy alignment supported via Retention Hold rules.
- **Cryptography & Audit Integrity:** At-rest file encryption via Fernet (`utils/encryption.py`) with `0o600` key file permissions and lazy key loading; `keep_pickle=False` eliminating arbitrary code execution via pickle deserialization; tamper-evident SHA-256 hash-chained `data/audit.jsonl`; constant-time `secrets.compare_digest` key comparison.
- **Resource Envelope & Offline Degradation:**
  - **Campus Workstation / Laptop:** Must run full stack within **4 GB VRAM** + **16 GB RAM** (`OLLAMA_NUM_CTX=2048`).
  - **CPU-Only / Zero-LLM Server:** Must degrade gracefully to `ExtractiveFallbackProvider` (returning cited extractive passages and verbatim DuckDB `TABULAR` answers) with zero crashes.
  - **Offline Android Phone:** `brain.db` bundle ≤ 50 MB for typical college corpus (KRIET 47 PDFs < 5 MB), Gemma 4 model `gemma-4-E2B-it-gpu.litertlm` (~1.9 GB) loaded in-place without duplicating storage; instant SQL/FTS5 readiness while Gemma warms in background; graceful fallback to retrieval-only or explicitly badged Groq cloud if GPU/OpenCL is unavailable.
- **Reliability & Atomic Recovery:** SQLite WAL mode on `manifest.db`; atomic DuckDB transactions with shrink-guard (`new_student_count >= old_student_count`); checkpointed entity extraction; container `HEALTHCHECK` against `GET /health` with `restart: unless-stopped`.

---

## 8. Go-To-Market, Deployment Tiers & Commercial Model

### 8.1 Three Deployment Tiers

| Dimension | Tier 1: Self-Hosted On-Prem Campus | Tier 2: Managed Private VPC | Tier 3: Offline Campus Edge & Pocket Android |
|---|---|---|---|
| **Target Customer** | Tier-2/Tier-3 colleges & MIDC factories with strict campus-only data mandate | Multi-campus trusts, larger colleges & SMEs wanting zero-ops management | Low-connectivity rural campuses, student pocket companion, field/demo deployment |
| **Runtime Footprint** | Existing campus PC/laptop (4 GB+ VRAM GPU or CPU extractive) via `docker-compose.yml` | Dedicated single-tenant India-region cloud VPC (per-tenant isolated volumes) | Android smartphone (`brain.db` SQLite + LiteRT-LM Gemma 4) synced via campus LAN/ADB/APK update |
| **Data Egress Policy** | **Zero egress (`ALLOW_EXTERNAL_LLM=0`)**; 100% air-gap capable | Private VPC boundary; opt-in `ALLOW_EXTERNAL_LLM=1` + mandatory `LLM_PII_REDACTION=1` | **100% offline default**; optional explicitly-badged Groq fallback only if user configures key |
| **Surfaces Included** | FastAPI + Operator Console + `/m` LAN PWA + Telegram/WhatsApp bots | All web surfaces + managed bot webhooks + automated backups | Standalone Android APK + `brain.db` bundle exported from Tier 1 or Tier 2 |

### 8.2 Commercial & Pricing Model `[Proposed Target Packaging]`
Grounded in the Company Brain Concept Note (§3.3) and 6-month Business Development Fund pilot plan, commercial monetization uses three predictable levers rather than volatile per-query token billing:

1. **Monthly Recurring Platform Subscription (`[Proposed Target Packaging]`):**
   - **Campus Starter (On-Prem, up to 1,500 students / 500 docs):** ₹12,000 – ₹18,000 / month (₹0 marginal per-query cost).
   - **Campus Standard (On-Prem or Offline Android Bundle, up to 5,000 students / 2,500 docs + Bots):** ₹25,000 – ₹40,000 / month.
   - **Managed Private VPC / SME Cluster (Multi-tenant / Custom Adapters / SLA):** ₹50,000 – ₹90,000 / month.
2. **One-Time Setup & Onboarding Fee (`[Proposed Target Packaging]`):** ₹25,000 – ₹75,000 covering initial corpus ingestion, university/ERP `SourceAdapter` calibration, DPDP role-gate setup, and staff training.
3. **Expansion Revenue Add-Ons (`[Proposed Target Packaging]`):** Additional campuses/tenants, custom ERP/exam-portal adapters, multilingual Marathi/Hindi OCR packs, and (in v2.0) proactive financial/operational oversight modules.

### 8.3 Pilot-to-Paid GTM Motion (Months 1–6) `[Target — v1.0 / Pilot]`
- **Months 1–2:** Finalize v1.0 launch hardening (M3–M6), demo publicly with 47-PDF KRIET `demo_college` + offline Android APK, recruit **3 pilot colleges** (leveraging E-Cell IIT Bombay & Maharashtra engineering college network).
- **Months 3–4:** Deploy on-prem pilots; log **≥ 100 real non-team institutional queries** (with 30% sealed held-out evaluation set) measuring wrong-and-confident count as headline clinical metric; file **DPIIT startup recognition**.
- **Months 5–6:** Convert at least **1 pilot to a paying annual/monthly contract** + publish **1 signed institutional case study** quantifying admin-queue hours saved and zero-hallucination rate.

---

## 9. Success Metrics & North-Star KPIs

### North-Star Metric
> **Verified Institutional Answers Delivered per Week with Zero Confidently-Wrong Hallucinations**

This metric prevents optimizing for vanity query volume at the expense of institutional trust: any query answered confidently with fabricated numbers or inverted polarity disqualifies trust with college registrars and principals.

### Balanced KPI Scorecard

| Category | KPI | `[Measured Baseline]` | `[Target — v1.0 Launch]` | `[Target — v1.5 Scale]` | `[Target — v2.0 Enterprise]` |
|---|---|---|---|---|---|
| **Quality** | 208-Q SIT Bench Overall Accuracy | `88.9% (185/208)` | `≥ 89.0%` (aim `≥ 91%`) | `≥ 93.0%` | `≥ 95.0%` |
| **Quality** | Unanswerable Abstention Rate | `100% (20/20)` | `100% (20/20)` | `100%` | `100%` |
| **Quality** | Paraphrase Stability (`paraphrase_set.json`, correct) | `60% (6/10)` (noisy) | `≥ 90% (≥ 9/10)` | `≥ 95%` (≥ 25 groups) | `≥ 97%` |
| **Quality** | Wrong-and-Confident Count (Real Pilot Queries) | Not yet measured (0 pilots) | `0` on internal E2E & adversarial suite | `≤ 1%` (aim `0`) on 100 real pilot Qs | `< 0.5%` continuously audited |
| **Governance** | Live 21-Check Audit Gates (`01,03,06,07,10`) | Mocked (`10` broken; weights `0.93`/`1.08`) | `5/5` Gates PASS live; `weighted_score ≥ 85%`; `sum == 1.00` | `21/21` PASS in CI & nightly | Continuous SOC2/DPDP compliance pack |
| **Performance** | Median Query Latency (4 GB VRAM RTX 2050) | `1.85 s` buffered | `≤ 2.0 s` buffered / `≤ 0.6 s` SSE TTFT | `≤ 1.5 s` / `≤ 0.4 s` TTFT | `≤ 1.0 s` / `≤ 0.3 s` TTFT |
| **Engineering** | Automated Test Coverage (Unit + E2E + Adversarial) | `374` passed, `19` skipped (`uv run pytest -q --ignore=tests/e2e`) | 100% Unit + E2E Tiers 1–4 + Tier 5 Adversarial PASS | + Multi-run CI confidence intervals + Android device telemetry | Automated canary gates on every PR |
| **Adoption & Commercial** | Live Pilot Colleges / Paying Customers | `0` pilots / `0` paying | `demo_college` reproducible in 1 cmd; pilot-ready package | `3` live pilots; `≥ 1` paying customer + case study (Month 6) | `15+` paying colleges + `5+` MIDC/SME accounts |

---

## 10. Phased Roadmap (`v1.0 Launch` → `v1.5 Scale` → `v2.0 Enterprise`)

| Release | Target Scope & Deliverables | Dependency / Exit Criteria |
|---|---|---|
| **`v1.0 Launch` (Milestones M3–M6 — Current Execution Track)** | **M3 (Core RAG):** `retrieval/normalize.py` (negation/synonyms/word boundaries), structured `TabularResult` & working `TABULAR→FACT` fallback, deterministic-first student lookup, Hybrid Dense+Sparse BM25/FTS5 RRF + optional reranker, `generation/providers.py` (`Ollama`, gated `OpenAICompatible`, `ExtractiveFallback`) + SSE streaming.<br>**M4 (Ingestion, Adapters, Security & Audit):** Unified `manifest.db` + live 6-stage `/upload/{id}/process` + hot cache invalidation, checkpointed entity extraction & contextual community summaries, `SourceAdapter` (`DBATUResultPDFAdapter` w/ `department` + `GenericTabularAdapter` CSV/XLSX/MD), `scripts/bootstrap_demo_tenant.py` (47-PDF KRIET), non-loopback auth fail-safe, `keep_pickle=False`, PII scrubbing, hash-chained `data/audit.jsonl`, live 21-check audit runtime + normalized `CATEGORY_WEIGHTS == 1.00`.<br>**M5 (Surfaces & Ops):** Env-configurable Next.js dashboard with SSE UI, live `/tenants` CRUD, shared `<DataTable>`, doc delete/reindex, `/review` resolve; Android `graph_edges` `LOCAL` + SGPA/negation parity + data-driven curated answers; env-hardened bots; Python 3.12 + `uv` Dockerfile/Compose/CI.<br>**M6 (Verification):** 100% pass on Opaque-Box E2E Tiers 1–4 + Tier 5 White-Box Adversarial loop + Drive sync. | Zero gate failures on live 21-check audit; 100% E2E Tiers 1–4 + Tier 5 pass; `paraphrase_set` ≥ 90%; 208-Q SIT bench ≥ 89%; reproducible `demo_college` bootstrap. |
| **`v1.5 Scale` (Months 2–6 — Pilot & Product-Market Fit)** | 3 live college pilots (Maharashtra beachhead); real-world 100-query external evaluation (30% sealed held-out set); pre-generation prompt-injection classifier (restoring security without the reverted −1.4 pp generation-layer accuracy cost); scanned PDF & Marathi/Hindi OCR + offline voice support; tool-assisted cross-document arithmetic (`14/24 → ≥ 18/24`); Android release keystore signing, automated Play/MDM distribution & on-device telemetry (tok/s, RAM, battery/100 Qs); additional Indian university result adapters (SPPU, Shivaji Univ, Mumbai Univ); open-source/commercial license selection. | 3 active college pilots; ≥ 1 paying customer; ≤ 1% wrong-and-confident rate on real pilot queries; DPIIT filing complete. |
| **`v2.0 Enterprise` (Months 7–18 — Multi-Vertical Expansion)** | MIDC industrial cluster & SME vertical packs (ERP/Tally/invoice CSV/XLSX adapters); **Phase 2 Proactive Operational & Financial Oversight** (flagging unbilled work, overdue receivables, duplicate payments, lapsing contracts); official Meta WhatsApp Business Cloud API integration (replacing unofficial Open-WA); Managed Private VPC multi-tenant control plane with SSO/SAML & automated DPDP data-subject export/deletion workflows; directed knowledge graph (`nx.DiGraph`) with temporal validity tracking. | 15+ paying institutions + 5+ MIDC/SME customers; audited DPDP & enterprise SLA readiness. |

---

## 11. Risk Register

| ID | Risk Description | Category | Likelihood | Impact | Owner | Concrete Mitigation |
|---|---|---|---|---|---|---|
| **R-01** | **Silent Polarity / Tabular Hallucination** (e.g., negated query hitting positive SQL template and bypassing LLM abstention) | Product / Trust | High (pre-M3) → Low (post-M3) | Critical | Retrieval Lead | Ship `retrieval/normalize.py` (`FR-05`) with explicit negation flipping + `TabularResult` (`FR-06`) + mandatory paraphrase & adversarial negation tests in CI and E2E. |
| **R-02** | **DPDP Act 2023 Minors' PII Exposure** (accidental external cloud egress, unauthenticated LAN/WAN exposure, or committed PII in git) | Legal / Security | Medium | Critical | Security / IT | Keep `ALLOW_EXTERNAL_LLM=0` default (`test_eval_no_egress.py`), fail-safe non-loopback refusal in `start.py` (`FR-17`), bulk-PII vector eviction, `PII_ROLE_GATE`, `LLM_PII_REDACTION`, scrub git PII (`FR-18`), enforce Retention Hold Rule. |
| **R-03** | **WhatsApp Open-WA Account Ban / ToS Violation** (unofficial browser-automation WhatsApp bridges risk phone-number bans) | Platform / Legal | High | High | Bots / GTM | Isolate WhatsApp outbound delivery behind a provider abstraction (`FR-22`); require explicit written customer acknowledgement for unofficial bridges during pilots; default pilots to `/m` PWA, Android App, and official Telegram Bot API; migrate to official Meta WhatsApp Cloud API in v2.0. |
| **R-04** | **Scanned PDF & Marathi/Hindi Multilingual OCR Degradation** (real college notices are often stamped camera photos or Devanagari circulars) | Technical | High | High | Ingestion Lead | Flag `OCR_TRIGGERED` & `TABLE_BROKEN` honestly in `manifest.db` (`GET /documents`); quarantine malformed tabular rows into `needs_review` (`FR-09`); build dedicated OCR/multilingual benchmark in v1.5 before promising Devanagari support. |
| **R-05** | **4 GB VRAM Cold-Start & Context Contention** (consumer laptops suffer 15–60s idle reload and −46% decode collapse if `num_ctx=4096`) | Performance | Medium | Medium | Infra / Runtime | Lock `OLLAMA_NUM_CTX=2048` globally (`config.py`), keep `keep_alive="10m"` + startup warmup, stream tokens via SSE (`FR-11`) to slash perceived latency, and provide zero-VRAM `ExtractiveFallbackProvider` (`FR-10`). |
| **R-06** | **Commercial Adoption Risk (0 Paying Customers Today)** (long Indian college procurement cycles, budget skepticism, admin inertia) | Business / GTM | High | High | Founder | Eliminate deployment friction via 1-command `demo_college` (`FR-16`) + offline Android pocket demo; offer low-risk 60-day on-prem pilot funded by ₹4.5L BDF plan; price as flat monthly subscription (₹0 per-query fear). |
| **R-07** | **On-Device Android Gemma Init Failure / Low-End Handset OOM** (~1.9 GB model fails on 4 GB RAM budget phones or missing OpenCL drivers) | Mobile UX | Medium | Medium | Mobile Lead | Open `BrainDb` synchronously for instant SQL/FTS5 usability while warming Gemma asynchronously; declare OpenCL libs `required="false"`; degrade cleanly to retrieval-only or explicitly badged Groq fallback (`FR-21`). |
| **R-08** | **Prompt-Injection Defense Degrading Accuracy** (reverted generation-layer defense previously cost −1.4 pp on 208-Q bench) | Security / Quality | Medium | Medium | Security / Eval | Keep prompt-injection hardening out of the answer-synthesis system prompt; implement a dedicated pre-generation input classifier/detector gated by the 208-Q McNemar regression suite (`audit_07`). |
| **R-09** | **Overfitting to DBATU Engineering Result Sheets** (failing to generalize to Shivaji Univ, SPPU, or SME CSV/XLSX tables) | Product Strategy | Medium | High | Ingestion Lead | Ship `SourceAdapter` protocol + `GenericTabularAdapter` (CSV/XLSX/MD) in M4 (`FR-15`) and isolate DBATU logic cleanly inside `DBATUResultPDFAdapter`. |
| **R-10** | **Telemetry & Governance Drift** (scorecard weights diverging across backend/dashboard, mocked audit checks misleading operators) | Operational | High (pre-M4) → Low (post-M4) | High | Platform Lead | Enforce single source of truth `CATEGORY_WEIGHTS` (`sum == 1.00`) imported by API and served to UI, wire all 21 checks live (`FR-23`), and validate continuously in CI (`pytest` + E2E). |

## Appendix: Review Addenda

- **FR-18 PII scope:** beyond `auth/allowlist.json` and `bots/telegram_bot.py`, tracked files still containing developer IDs or real student names must be scrubbed or replaced with synthetic fixtures: `dashboard/src/app/m/page.tsx`, `mobile/lib/demo/golden_qa.dart`, `tests/test_live_api.py`, `scripts/test_upgrades.py`, `benchmark_models*.py`, `tests/eval/golden_set.json`, and `tests/test_*.py` fixtures.
- **Resolve identifier:** `{record_id}` in `POST /review/{tenant_id}/{record_id}/resolve` maps to `needs_review.roll_no` (URL-encoded string).
- **Android:** `android.permission.INTERNET` is absent from `AndroidManifest.xml` today (Target — M5).
- **Key rotation:** the exposed Anthropic key tracked in `docs/PHASE_MINUS1_SECURITY.md` requires manual rotation (risk R-02).
- **Test hygiene:** 18 `tests/test_*.py` files contain zero test functions; cleanup is an M5 task.
- **World 3 data:** `tests/eval/golden_bench*.json` live in `tests/eval/`; generators are in `tests/eval/bench/`.
