"""Tier 3: Pairwise Cross-Feature Interaction Opaque-Box E2E Tests.

Verifies that independently specified features work together seamlessly across
public HTTP, SSE, CLI, MCP, and file-deliverable boundaries.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import pytest

from tests.e2e.conftest import (
    AGY_FAST_DIR,
    DEFAULT_TENANT,
    REPO_ROOT,
    VALID_ADMIN_KEY,
    VALID_TENANT_A_KEY,
    agy_fast_env,
    create_isolated_root,
    isolated_cli_env,
    project_python,
    upload_and_process_file,
    verify_audit_jsonl_chain,
)

pytestmark = pytest.mark.tier3


def test_upload_md_and_pdf_live_index_to_hybrid_query_with_citations(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Features #8 + #10: Live upload of MD + PDF builds FAISS+BM25 and returns cited hybrid facts."""
    root = create_isolated_root(tmp_path, name="t3_up_hyb", tenants=[DEFAULT_TENANT])
    rare = "COMBINATION_HYBRID_KEY_49102"
    md_path = synthetic_corpus_factory.write_policy_md(rare_token=rare)
    pdf_path = synthetic_corpus_factory.copy_corpus_pdf(index=6)
    srv = rag_server_factory(
        root=root,
        ollama_url=mock_ollama_server.base_url,
        env={"HYBRID_SEARCH_ENABLED": "1", "RRF_K": "60"},
    )

    res_md = upload_and_process_file(
        srv.client, DEFAULT_TENANT, md_path.name, md_path.read_bytes(), content_type="text/markdown"
    )
    assert str(res_md["status_response"].get("status", "")).upper() == "SUCCESS"

    res_pdf = upload_and_process_file(
        srv.client,
        DEFAULT_TENANT,
        pdf_path.name,
        pdf_path.read_bytes(),
        content_type="application/pdf",
        poll_timeout=120.0,
    )
    assert str(res_pdf["status_response"].get("status", "")).upper() == "SUCCESS"

    q_resp = srv.client.post_json(
        "/query",
        {"query": f"Find archive control identifier {rare}", "tenant_id": DEFAULT_TENANT},
    )
    assert q_resp.status == 200
    data = q_resp.json()
    assert rare in f"{data.get('answer', '')} {data.get('context_used', '')}"
    sources = data.get("metadata", {}).get("sources", [])
    assert isinstance(sources, list) and len(sources) >= 1


def test_csv_upload_generic_adapter_to_negated_tabular_query_with_debug_sql(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Features #6 + #7 + #11: Uploaded CSV -> GenericTabularAdapter -> negated query + debug_sql."""
    root = create_isolated_root(tmp_path, name="t3_csv_neg", tenants=[DEFAULT_TENANT])
    csv_path = synthetic_corpus_factory.write_exam_csv()
    srv = rag_server_factory(root=root, ollama_url=mock_ollama_server.base_url)

    res = upload_and_process_file(
        srv.client, DEFAULT_TENANT, csv_path.name, csv_path.read_bytes(), content_type="text/csv"
    )
    assert str(res["status_response"].get("status", "")).upper() == "SUCCESS"

    q_resp = srv.client.post_json(
        "/query",
        {"query": "How many students did not pass the examination?", "tenant_id": DEFAULT_TENANT},
    )
    assert q_resp.status == 200
    data = q_resp.json()
    assert data["query_type"] == "TABULAR"
    assert re.search(r"\b1\b", str(data.get("answer", ""))) and not re.search(
        r"\b4\b", str(data.get("answer", ""))
    )
    assert data.get("debug_sql") and "SELECT" in str(data["debug_sql"]).upper()


def test_markdown_table_upload_to_structured_query_and_documents_list(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Features #10 + #11: Markdown table upload registers in /documents and answers table lookup."""
    root = create_isolated_root(tmp_path, name="t3_md_tbl", tenants=[DEFAULT_TENANT])
    md_tbl = synthetic_corpus_factory.write_fee_markdown_table()
    srv = rag_server_factory(root=root, ollama_url=mock_ollama_server.base_url)

    res = upload_and_process_file(
        srv.client, DEFAULT_TENANT, md_tbl.name, md_tbl.read_bytes(), content_type="text/markdown"
    )
    assert str(res["status_response"].get("status", "")).upper() == "SUCCESS"

    docs = srv.client.get("/documents", query={"tenant_id": DEFAULT_TENANT}).json().get("documents", [])
    assert any(md_tbl.name in str(d.get("doc_id", "")) for d in docs)

    q_resp = srv.client.post_json(
        "/query",
        {"query": "What is the MECH annual tuition fee INR?", "tenant_id": DEFAULT_TENANT},
    )
    assert q_resp.status == 200
    assert "80000" in f"{q_resp.json().get('answer', '')} {q_resp.json().get('context_used', '')}"


def test_tenant_create_scoped_key_query_audit_jsonl_and_scorecard(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #12: Create tenant -> scoped query -> verify audit.jsonl chain -> live scorecard."""
    keys = [
        {"key": VALID_ADMIN_KEY, "role": "admin", "tenant_id": None},
        {"key": VALID_TENANT_A_KEY, "role": "tenant", "tenant_id": "campus_west"},
    ]
    root = create_isolated_root(tmp_path, name="t3_sec_chain", api_keys=keys)
    srv = rag_server_factory(
        root=root,
        ollama_url=mock_ollama_server.base_url,
        env={"REQUIRE_API_KEY": "1"},
    )
    admin_hdr = {"X-API-Key": VALID_ADMIN_KEY}
    tenant_hdr = {"X-API-Key": VALID_TENANT_A_KEY}

    create = srv.client.post_json(
        "/tenants",
        {"tenant_id": "campus_west", "description": "West Campus"},
        headers=admin_hdr,
    )
    assert create.status in (200, 201), f"POST /tenants failed: {create.status} {create.text}"

    policy = synthetic_corpus_factory.write_policy_md(rare_token="WEST_CAMPUS_7710")
    res = upload_and_process_file(
        srv.client, "campus_west", policy.name, policy.read_bytes(), headers=tenant_hdr
    )
    assert str(res["status_response"].get("status", "")).upper() == "SUCCESS"

    q_resp = srv.client.post_json(
        "/query",
        {"query": "What is the attendance rule?", "tenant_id": "campus_west"},
        headers=tenant_hdr,
    )
    assert q_resp.status == 200
    assert "75" in f"{q_resp.json().get('answer', '')} {q_resp.json().get('context_used', '')}"

    entries = verify_audit_jsonl_chain(root / "data" / "audit.jsonl")
    assert any(e["path"] == "/query" and e["tenant_id"] == "campus_west" for e in entries)

    status, _, _ = srv.client.stream_sse("GET", "/audit/stream", headers=admin_hdr, timeout=90.0)
    assert status == 200
    sc = srv.client.get("/audit/scorecard", headers=admin_hdr).json()
    assert sc.get("total_audits") == 21


def test_offline_extractive_fallback_with_sse_query_stream(
    tmp_path: Path,
    rag_server_factory,
    closed_local_port: int,
    synthetic_corpus_factory,
) -> None:
    """Feature #9: Offline ExtractiveFallbackProvider streams tokens cleanly over /query/stream."""
    root = create_isolated_root(tmp_path, name="t3_off_sse", tenants=[DEFAULT_TENANT])
    policy = synthetic_corpus_factory.write_policy_md()
    srv = rag_server_factory(
        root=root,
        ollama_url=f"http://127.0.0.1:{closed_local_port}",
        env={"ALLOW_EXTERNAL_LLM": "0"},
    )
    res = upload_and_process_file(srv.client, DEFAULT_TENANT, policy.name, policy.read_bytes())
    assert str(res["status_response"].get("status", "")).upper() == "SUCCESS"

    status, headers, events = srv.client.stream_sse(
        "POST",
        "/query/stream",
        payload={"query": "When is the merit scholarship deadline?", "tenant_id": DEFAULT_TENANT},
    )
    assert status == 200
    assert "text/event-stream" in headers.get("content-type", "")
    names = [e["event"] for e in events]
    assert "metadata" in names and "token" in names and "done" in names
    body_text = " ".join(e["data"] for e in events)
    assert "November 15" in body_text


def test_document_delete_and_reindex_invalidates_query_cache(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Features #8 + #10 + #12: Deleting a doc & reindexing removes its facts from subsequent queries."""
    root = create_isolated_root(tmp_path, name="t3_del_reidx", tenants=[DEFAULT_TENANT])
    keep_doc = synthetic_corpus_factory.write_policy_md(filename="keep_policy.md")
    temp_doc = tmp_path / "temp_notice.md"
    temp_doc.write_text(
        "# Temporary Bus Notice\n"
        "The shuttle bus departure code is EPHEMERAL_BUS_CODE_9191.\n",
        encoding="utf-8",
    )
    srv = rag_server_factory(
        root=root,
        ollama_url=mock_ollama_server.base_url,
        env={"REQUIRE_API_KEY": "1", "API_KEY": VALID_ADMIN_KEY},
    )
    hdrs = {"X-API-Key": VALID_ADMIN_KEY}

    assert (
        str(
            upload_and_process_file(
                srv.client, DEFAULT_TENANT, keep_doc.name, keep_doc.read_bytes(), headers=hdrs
            )["status_response"].get("status", "")
        ).upper()
        == "SUCCESS"
    )
    assert (
        str(
            upload_and_process_file(
                srv.client, DEFAULT_TENANT, temp_doc.name, temp_doc.read_bytes(), headers=hdrs
            )["status_response"].get("status", "")
        ).upper()
        == "SUCCESS"
    )

    q_before = srv.client.post_json(
        "/query",
        {"query": "What is the shuttle bus departure code?", "tenant_id": DEFAULT_TENANT},
        headers=hdrs,
    )
    assert q_before.status == 200
    assert "EPHEMERAL_BUS_CODE_9191" in (
        f"{q_before.json().get('answer', '')} {q_before.json().get('context_used', '')}"
    )

    del_resp = srv.client.delete(f"/documents/{DEFAULT_TENANT}/{temp_doc.name}", headers=hdrs)
    assert del_resp.status in (200, 204)

    reidx_resp = srv.client.post_json(
        f"/documents/{DEFAULT_TENANT}/reindex", {}, headers=hdrs, timeout=120.0
    )
    assert reidx_resp.status in (200, 202)

    q_after = srv.client.post_json(
        "/query",
        {"query": "What is the shuttle bus departure code?", "tenant_id": DEFAULT_TENANT},
        headers=hdrs,
    )
    assert q_after.status == 200
    assert "EPHEMERAL_BUS_CODE_9191" not in (
        f"{q_after.json().get('answer', '')} {q_after.json().get('context_used', '')}"
    ), "Deleted document fact still leaked from stale index/cache after delete+reindex!"


def test_tabular_miss_falls_back_to_fact_preserving_original_qtype_and_sources(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Features #7 + #8: Tabular miss falls back to hybrid FACT preserving original_qtype & sources."""
    root = create_isolated_root(tmp_path, name="t3_tab_fb", tenants=[DEFAULT_TENANT])
    policy = synthetic_corpus_factory.write_policy_md(
        extra_body="Total average library reading room seats count is 240 chairs."
    )
    srv = rag_server_factory(
        root=root,
        ollama_url=mock_ollama_server.base_url,
        env={"TABULAR_FACT_FALLBACK": "1", "HYBRID_SEARCH_ENABLED": "1"},
    )
    res = upload_and_process_file(srv.client, DEFAULT_TENANT, policy.name, policy.read_bytes())
    assert str(res["status_response"].get("status", "")).upper() == "SUCCESS"

    q_resp = srv.client.post_json(
        "/query",
        {
            "query": "How many total average library reading room seats are available?",
            "tenant_id": DEFAULT_TENANT,
        },
    )
    assert q_resp.status == 200
    data = q_resp.json()
    assert data["query_type"] == "FACT"
    assert "240" in f"{data.get('answer', '')} {data.get('context_used', '')}"
    assert isinstance(data.get("metadata", {}).get("sources"), list)
    assert len(data["metadata"]["sources"]) >= 1


def test_agy_fast_cli_search_over_startup_prd_and_trd(tmp_path: Path) -> None:
    """Features #1 + #4 + #5: agy-fast --cli search indexes/queries docs/PRD.md and docs/TRD.md."""
    server_js = AGY_FAST_DIR / "dist" / "mcp-server.mjs"
    prd = REPO_ROOT / "docs" / "PRD.md"
    trd = REPO_ROOT / "docs" / "TRD.md"
    assert server_js.is_file(), f"Missing agy-fast MCP server: {server_js}"
    assert prd.is_file() and trd.is_file(), "docs/PRD.md and docs/TRD.md must exist"

    proc = subprocess.run(
        [
            "node",
            str(server_js),
            "--cli",
            "search",
            "--cwd",
            str(REPO_ROOT / "docs"),
            "--text",
            "DPDP",
        ],
        capture_output=True,
        text=True,
        env=agy_fast_env(tmp_path),
        timeout=20,
    )
    assert proc.returncode == 0, f"agy-fast --cli search failed: {proc.stderr}"
    assert "PRD.md" in proc.stdout or "TRD.md" in proc.stdout, (
        f"Expected PRD.md/TRD.md match for DPDP via agy-fast --cli search:\n{proc.stdout}"
    )


def test_cli_pipeline_ingestion_immediately_queryable_by_http_api(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Features #8 + #10: Artifacts built by CLI pipeline.py are queried cleanly by FastAPI."""
    root = create_isolated_root(tmp_path, name="t3_cli_api", tenants=["cli_bridge"])
    rare = "CLI_TO_API_ZERO_DRIFT_5521"
    synthetic_corpus_factory.write_policy_md(
        rare_token=rare,
        dest_dir=root / "data" / "tenants" / "cli_bridge" / "raw",
    )

    proc = subprocess.run(
        [project_python(), str(REPO_ROOT / "pipeline.py"), "--tenant", "cli_bridge"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        env=isolated_cli_env(root, ollama_url=mock_ollama_server.base_url),
        timeout=180,
    )
    assert proc.returncode == 0, f"CLI pipeline.py failed: {proc.stdout}\n{proc.stderr}"

    srv = rag_server_factory(root=root, ollama_url=mock_ollama_server.base_url)
    q_resp = srv.client.post_json(
        "/query",
        {"query": f"Retrieve policy with archive token {rare}", "tenant_id": "cli_bridge"},
    )
    assert q_resp.status == 200
    assert rare in f"{q_resp.json().get('answer', '')} {q_resp.json().get('context_used', '')}"


def test_tabular_seed_plus_build_exam_results_plus_live_audit_run(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Features #11 + #12: build_exam_results.py analytics.duckdb integrates with live /audit/stream."""
    root = create_isolated_root(tmp_path, name="t3_exam_aud", tenants=["t_aud"])
    synthetic_corpus_factory.seed_tabular_duckdb(root / "data" / "tenants" / "t_aud")

    build_proc = subprocess.run(
        [project_python(), str(REPO_ROOT / "ingestion" / "build_exam_results.py"), "t_aud"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        env=isolated_cli_env(root),
        timeout=30,
    )
    assert build_proc.returncode == 0, f"build_exam_results.py failed: {build_proc.stderr}"

    srv = rag_server_factory(
        root=root,
        ollama_url=mock_ollama_server.base_url,
        env={"REQUIRE_API_KEY": "1", "API_KEY": VALID_ADMIN_KEY},
    )
    hdrs = {"X-API-Key": VALID_ADMIN_KEY}
    status, _, events = srv.client.stream_sse("GET", "/audit/stream", headers=hdrs, timeout=90.0)
    assert status == 200
    results = [
        ev["json"]
        for ev in events
        if isinstance(ev["json"], dict) and ev["json"].get("type") == "result"
    ]
    assert len(results) == 21


def test_malformed_csv_upload_to_review_queue_and_admin_resolve(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Features #10 + #11 + #12: Malformed CSV -> needs_review -> GET /review -> resolve."""
    root = create_isolated_root(tmp_path, name="t3_rev_flow", tenants=[DEFAULT_TENANT])
    bad_csv = synthetic_corpus_factory.write_malformed_csv()
    srv = rag_server_factory(
        root=root,
        ollama_url=mock_ollama_server.base_url,
        env={"REQUIRE_API_KEY": "1", "API_KEY": VALID_ADMIN_KEY},
    )
    hdrs = {"X-API-Key": VALID_ADMIN_KEY}

    res = upload_and_process_file(
        srv.client,
        DEFAULT_TENANT,
        bad_csv.name,
        bad_csv.read_bytes(),
        content_type="text/csv",
        headers=hdrs,
    )
    assert str(res["status_response"].get("status", "")).upper() == "SUCCESS"

    rev_before = srv.client.get("/review", headers=hdrs).json()
    items = rev_before.get("items", [])
    assert len(items) >= 1, f"Expected quarantined rows from malformed CSV: {rev_before}"

    rec_id = items[0].get("id", 1)
    resolve = srv.client.post_json(
        f"/review/{DEFAULT_TENANT}/{rec_id}/resolve",
        {"action": "reject", "note": "Invalid SGPA out of bounds"},
        headers=hdrs,
    )
    assert resolve.status == 200, f"Review resolve failed: {resolve.status} {resolve.text}"


def test_cors_preflight_combined_with_x_api_key_authenticated_query(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #12: Configured CORS origin passes preflight and completes X-API-Key query."""
    origin = "https://brain.college-portal.example"
    root = create_isolated_root(tmp_path, name="t3_cors_auth", tenants=[DEFAULT_TENANT])
    policy = synthetic_corpus_factory.write_policy_md()
    srv = rag_server_factory(
        root=root,
        ollama_url=mock_ollama_server.base_url,
        env={
            "REQUIRE_API_KEY": "1",
            "API_KEY": VALID_ADMIN_KEY,
            "CORS_ORIGINS": origin,
            "ALLOWED_ORIGINS": origin,
        },
    )
    hdrs = {"X-API-Key": VALID_ADMIN_KEY, "Origin": origin}
    res = upload_and_process_file(
        srv.client, DEFAULT_TENANT, policy.name, policy.read_bytes(), headers=hdrs
    )
    assert str(res["status_response"].get("status", "")).upper() == "SUCCESS"

    pre = srv.client.options(
        "/query",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type, X-API-Key",
        },
    )
    assert pre.status in (200, 204)
    assert pre.headers.get("access-control-allow-origin") == origin

    q_resp = srv.client.post_json(
        "/query",
        {"query": "What is the attendance percentage?", "tenant_id": DEFAULT_TENANT},
        headers=hdrs,
    )
    assert q_resp.status == 200
    assert q_resp.headers.get("access-control-allow-origin") == origin


def test_zero_egress_plus_llm_pii_redaction_inspected_at_mock_ollama(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
) -> None:
    """Features #9 + #12: LLM_PII_REDACTION=1 masks roll-number digits in outbound Ollama prompts."""
    root = create_isolated_root(tmp_path, name="t3_pii_red", tenants=[DEFAULT_TENANT])
    doc = tmp_path / "roll_notice.md"
    raw_roll = "9990000012345"
    doc.write_text(
        f"# Hostel Allotment\nStudent roll number {raw_roll} is assigned to Block B room 204.\n",
        encoding="utf-8",
    )
    srv = rag_server_factory(
        root=root,
        ollama_url=mock_ollama_server.base_url,
        env={"ALLOW_EXTERNAL_LLM": "0", "LLM_PII_REDACTION": "1"},
    )
    res = upload_and_process_file(srv.client, DEFAULT_TENANT, doc.name, doc.read_bytes())
    assert str(res["status_response"].get("status", "")).upper() == "SUCCESS"

    mock_ollama_server.clear_requests()
    q_resp = srv.client.post_json(
        "/query",
        {"query": f"Which hostel room is assigned to roll number {raw_roll}?", "tenant_id": DEFAULT_TENANT},
    )
    assert q_resp.status == 200
    gen_calls = [
        r for r in mock_ollama_server.received_requests
        if r["path"].startswith(("/api/generate", "/api/chat"))
    ]
    assert gen_calls, "Expected outbound prompt to local mock Ollama"
    serialized = json.dumps(gen_calls)
    assert raw_roll not in serialized, (
        f"LLM_PII_REDACTION=1 failed: raw roll number {raw_roll} leaked into LLM prompt!"
    )


def test_gdrive_backup_dry_run_aligned_with_prd_trd_and_readme(fake_gdrive_guard) -> None:
    """Features #2 + #4 + #5 + #15: Backup dry-run + PRD/TRD + README release alignment."""
    script = REPO_ROOT / "scripts" / "sync_gdrive_backup.py"
    prd = REPO_ROOT / "docs" / "PRD.md"
    trd = REPO_ROOT / "docs" / "TRD.md"
    readme = REPO_ROOT / "README.md"

    assert script.is_file() and prd.is_file() and trd.is_file() and readme.is_file()
    readme_text = readme.read_text(encoding="utf-8")
    assert "docs/PRD.md" in readme_text and "docs/TRD.md" in readme_text

    fake_bin, call_log = fake_gdrive_guard(mode="stub_readonly")
    env = os.environ.copy()
    env["PATH"] = f"{fake_bin}:{env.get('PATH', '')}"
    proc = subprocess.run(
        [project_python(), str(script), "--dry-run"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    assert proc.returncode == 0, f"sync_gdrive_backup.py --dry-run failed: {proc.stderr}"
    if call_log.is_file():
        assert "mutate" not in call_log.read_text(encoding="utf-8").split()


def test_dashboard_api_endpoints_match_live_fastapi_server_routes(
    rag_server_factory,
    mock_ollama_server,
) -> None:
    """Features #12 + #13: Live FastAPI server serves every API route wired in dashboard/src/lib/api.ts."""
    api_ts = (REPO_ROOT / "dashboard" / "src" / "lib" / "api.ts").read_text(encoding="utf-8")
    assert "/query/stream" in api_ts and "NEXT_PUBLIC_API_BASE" in api_ts

    srv = rag_server_factory(
        ollama_url=mock_ollama_server.base_url,
        env={"REQUIRE_API_KEY": "1", "API_KEY": VALID_ADMIN_KEY},
    )
    hdrs = {"X-API-Key": VALID_ADMIN_KEY}
    assert srv.client.get("/health").status == 200
    assert srv.client.get("/tenants", headers=hdrs).status == 200
    assert srv.client.get("/documents", query={"tenant_id": DEFAULT_TENANT}, headers=hdrs).status == 200
    assert srv.client.get("/review", headers=hdrs).status == 200
    assert srv.client.get("/audit/status", headers=hdrs).status == 200
    assert srv.client.get("/admin/status", headers=hdrs).status == 200


def test_bot_x_api_key_contract_enforced_by_live_fastapi_auth_gate(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Features #12 + #14: Bot X-API-Key header contract works end-to-end against locked API."""
    for bot_file in ("telegram_bot.py", "whatsapp_bot.py"):
        src = (REPO_ROOT / "bots" / bot_file).read_text(encoding="utf-8")
        assert "x-api-key" in src.lower(), f"bots/{bot_file} missing X-API-Key header forwarding"

    root = create_isolated_root(tmp_path, name="t3_bot_api", tenants=[DEFAULT_TENANT])
    policy = synthetic_corpus_factory.write_policy_md()
    srv = rag_server_factory(
        root=root,
        ollama_url=mock_ollama_server.base_url,
        env={"REQUIRE_API_KEY": "1", "API_KEY": VALID_ADMIN_KEY},
    )
    hdrs = {"X-API-Key": VALID_ADMIN_KEY}
    res = upload_and_process_file(
        srv.client, DEFAULT_TENANT, policy.name, policy.read_bytes(), headers=hdrs
    )
    assert str(res["status_response"].get("status", "")).upper() == "SUCCESS"

    # Simulate bot call without key -> rejected 401; with X-API-Key -> succeeds 200
    unauth = srv.client.post_json(
        "/query",
        {"query": "What is tuition?", "tenant_id": DEFAULT_TENANT, "channel": "telegram"},
    )
    assert unauth.status == 401

    authed = srv.client.post_json(
        "/query",
        {"query": "What is tuition?", "tenant_id": DEFAULT_TENANT, "channel": "telegram"},
        headers=hdrs,
    )
    assert authed.status == 200
    assert "84,500" in f"{authed.json().get('answer', '')} {authed.json().get('context_used', '')}"
