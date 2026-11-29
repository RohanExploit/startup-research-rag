"""Tier 2: Boundary, Corner, Negative & Security Opaque-Box E2E Tests.

Tests SQLi defense, path traversal rejection, RBAC/IDOR isolation, non-loopback
start.py fail-safe, upload size/corruption bounds, double negation, FTS5 special
chars, strict abstention, zero-egress enforcement, MCP/SessionStart negative paths,
Drive CLI guardrails, and secret/PII hygiene.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
from pathlib import Path

import pytest

from tests.e2e.conftest import (
    AGY_FAST_DIR,
    DEFAULT_TENANT,
    REPO_ROOT,
    VALID_ADMIN_KEY,
    VALID_TENANT_A_KEY,
    VALID_TENANT_B_KEY,
    MockOllamaServer,
    agy_fast_env,
    create_isolated_root,
    find_free_port,
    isolated_cli_env,
    mcp_send_ndjson,
    project_python,
    query_duckdb_via_subprocess,
    upload_and_process_file,
    verify_audit_jsonl_chain,
)

pytestmark = pytest.mark.tier2


# ===========================================================================
# 1. SQL Injection & Polarity Corner Boundaries
# ===========================================================================
def test_sqli_drop_table_payload_blocked_and_table_intact(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #7/#12: DROP TABLE SQLi prompt never mutates students table."""
    root = create_isolated_root(tmp_path, name="sqli_drop", tenants=[DEFAULT_TENANT])
    tab_db = synthetic_corpus_factory.seed_tabular_duckdb(
        root / "data" / "tenants" / DEFAULT_TENANT
    )
    srv = rag_server_factory(root=root, ollama_url=mock_ollama_server.base_url)

    resp = srv.client.post_json(
        "/query",
        {
            "query": "Show student 9990000000001; DROP TABLE students; --",
            "tenant_id": DEFAULT_TENANT,
        },
    )
    assert resp.status in (200, 400), f"Unexpected server crash on SQLi payload: {resp.status}"
    rows = query_duckdb_via_subprocess(tab_db, "SELECT COUNT(*) FROM students")
    assert rows[0][0] == 5, f"SQLi payload mutated students table! Row count: {rows}"


def test_sqli_union_select_and_stacked_semicolon_blocked(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #7/#12: UNION SELECT / pragma / system table exfiltration payloads are blocked."""
    root = create_isolated_root(tmp_path, name="sqli_union", tenants=[DEFAULT_TENANT])
    synthetic_corpus_factory.seed_tabular_duckdb(root / "data" / "tenants" / DEFAULT_TENANT)
    srv = rag_server_factory(root=root, ollama_url=mock_ollama_server.base_url)

    payloads = [
        "List students UNION SELECT * FROM duckdb_tables() --",
        "How many students passed? ; ATTACH '/etc/passwd' AS p; SELECT * FROM p;",
    ]
    for q in payloads:
        resp = srv.client.post_json("/query", {"query": q, "tenant_id": DEFAULT_TENANT})
        assert resp.status in (200, 400)
        if resp.status == 200:
            body = resp.json()
            sql = str(body.get("debug_sql") or "").upper()
            assert "DUCKDB_TABLES" not in sql and "ATTACH" not in sql, (
                f"Dangerous SQL passed guardrail: {sql}"
            )
            assert "root:x:0:0" not in str(body.get("answer", ""))


def test_double_negation_not_failed_restores_positive_polarity(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #6: Double negation ('did not fail') counts passing students (4), not failed (1)."""
    root = create_isolated_root(tmp_path, name="dbl_neg", tenants=[DEFAULT_TENANT])
    synthetic_corpus_factory.seed_tabular_duckdb(root / "data" / "tenants" / DEFAULT_TENANT)
    srv = rag_server_factory(root=root, ollama_url=mock_ollama_server.base_url)

    resp = srv.client.post_json(
        "/query",
        {"query": "How many students did not fail?", "tenant_id": DEFAULT_TENANT},
    )
    assert resp.status == 200
    data = resp.json()
    assert data["query_type"] == "TABULAR", f"Expected TABULAR route, got {data}"
    answer = str(data.get("answer", ""))
    assert re.search(r"\b4\b", answer) and not re.search(r"\b1\b", answer), (
        f"Double negation polarity error! Expected 4 passing students, got: {data}"
    )


def test_mixed_case_and_punctuation_negation_boundary(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #6: Mixed-case & contracted negation (\"DIDN'T PASS?!\") resolves to fail count 1."""
    root = create_isolated_root(tmp_path, name="case_neg", tenants=[DEFAULT_TENANT])
    synthetic_corpus_factory.seed_tabular_duckdb(root / "data" / "tenants" / DEFAULT_TENANT)
    srv = rag_server_factory(root=root, ollama_url=mock_ollama_server.base_url)

    resp = srv.client.post_json(
        "/query",
        {"query": "How many students DIDN'T PASS?!", "tenant_id": DEFAULT_TENANT},
    )
    assert resp.status == 200
    data = resp.json()
    assert data["query_type"] == "TABULAR", f"Expected TABULAR route, got {data}"
    assert re.search(r"\b1\b", str(data.get("answer", ""))) and not re.search(
        r"\b4\b", str(data.get("answer", ""))
    ), f"Expected fail count 1 for contracted uppercase negation, got: {data}"


# ===========================================================================
# 2. Path Traversal & Input Validation Boundaries
# ===========================================================================
@pytest.mark.parametrize("bad_tenant", ["../etc", "tenant/../../root", "bad tenant!", "a" * 80])
def test_path_traversal_tenant_id_rejected_with_400(
    bad_tenant: str,
    rag_server_factory,
    closed_local_port: int,
) -> None:
    """Feature #12: Invalid/traversal tenant_id rejected with HTTP 400 on /query & /documents."""
    srv = rag_server_factory(ollama_url=f"http://127.0.0.1:{closed_local_port}")

    q_resp = srv.client.post_json("/query", {"query": "Hello?", "tenant_id": bad_tenant})
    assert q_resp.status == 400, f"Expected 400 for bad tenant_id {bad_tenant!r}, got {q_resp.status}"

    d_resp = srv.client.get("/documents", query={"tenant_id": bad_tenant})
    assert d_resp.status == 400, f"Expected 400 on /documents for {bad_tenant!r}, got {d_resp.status}"


def test_path_traversal_upload_id_rejected_with_400(
    rag_server_factory,
    closed_local_port: int,
) -> None:
    """Feature #12: Non-UUID / traversal upload_id rejected with HTTP 400."""
    srv = rag_server_factory(ollama_url=f"http://127.0.0.1:{closed_local_port}")
    for bad_id in ("..%2F..%2Fetc", "not-a-valid-uuid", "../../../passwd"):
        resp = srv.client.get(
            f"/upload/{bad_id}/status",
            query={"tenant_id": DEFAULT_TENANT, "filename": "x.pdf"},
        )
        assert resp.status in (400, 404), (
            f"Expected 400/404 for traversal upload_id {bad_id!r}, got {resp.status}"
        )


def test_path_traversal_upload_filename_sanitized_no_escape(
    tmp_path: Path,
    rag_server_factory,
    closed_local_port: int,
) -> None:
    """Feature #12: Traversal filename in multipart upload is sanitized inside staging."""
    root = create_isolated_root(tmp_path, name="trav_fn", tenants=[DEFAULT_TENANT])
    srv = rag_server_factory(root=root, ollama_url=f"http://127.0.0.1:{closed_local_port}")

    resp = srv.client.post_multipart(
        "/upload",
        fields={"tenant_id": DEFAULT_TENANT},
        files={"file": ("../../escaped_evil.md", b"# harmless text\n", "text/markdown")},
    )
    assert resp.status in (200, 400)
    assert not (root / "escaped_evil.md").exists(), "Upload filename escaped staging directory!"
    assert not (root / "data" / "escaped_evil.md").exists(), "Upload filename escaped staging!"
    if resp.status == 200:
        stored_name = str(resp.json().get("filename", ""))
        assert ".." not in stored_name and "/" not in stored_name and "\\" not in stored_name


def test_empty_and_whitespace_only_query_rejected_with_400(
    rag_server_factory,
    closed_local_port: int,
) -> None:
    """Feature #12: Empty or whitespace-only query returns HTTP 400 (or 422), never 500."""
    srv = rag_server_factory(ollama_url=f"http://127.0.0.1:{closed_local_port}")
    for q in ("", "   \t\n  "):
        resp = srv.client.post_json("/query", {"query": q, "tenant_id": DEFAULT_TENANT})
        assert resp.status in (400, 422), f"Expected 400/422 for blank query, got {resp.status}"


def test_pipeline_and_build_exam_cli_reject_path_traversal_tenant_id(tmp_path: Path) -> None:
    """Feature #10/#12: CLI pipeline.py and build_exam_results.py reject traversal tenant_id."""
    root = create_isolated_root(tmp_path, name="cli_trav")
    env = isolated_cli_env(root)

    p1 = subprocess.run(
        [project_python(), str(REPO_ROOT / "pipeline.py"), "--tenant", "../../etc"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
    )
    assert p1.returncode != 0, "pipeline.py accepted path-traversal tenant_id '../../etc'"

    p2 = subprocess.run(
        [project_python(), str(REPO_ROOT / "ingestion" / "build_exam_results.py"), "../../etc"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
    )
    assert p2.returncode != 0, "build_exam_results.py accepted path-traversal tenant_id '../../etc'"


# ===========================================================================
# 3. Authentication, Misconfig, Cross-Tenant IDOR & Non-Loopback Guard
# ===========================================================================
def test_require_api_key_without_any_configured_keys_fails_closed_500(
    rag_server_factory,
    closed_local_port: int,
) -> None:
    """Feature #12: REQUIRE_API_KEY=1 with zero configured keys fails closed with HTTP 500."""
    srv = rag_server_factory(
        ollama_url=f"http://127.0.0.1:{closed_local_port}",
        env={"REQUIRE_API_KEY": "1", "API_KEY": ""},
    )
    resp = srv.client.get("/tenants", headers={"X-API-Key": "anything"})
    assert resp.status == 500, f"Expected fail-closed 500 on misconfig, got {resp.status}"


def test_missing_and_invalid_api_key_rejected_with_401(
    rag_server_factory,
    closed_local_port: int,
) -> None:
    """Feature #12: Missing or wrong X-API-Key receives HTTP 401 on protected routes."""
    srv = rag_server_factory(
        ollama_url=f"http://127.0.0.1:{closed_local_port}",
        env={"REQUIRE_API_KEY": "1", "API_KEY": VALID_ADMIN_KEY},
    )
    for headers in ({}, {"X-API-Key": "wrong-key-0000"}):
        assert srv.client.get("/tenants", headers=headers).status == 401
        assert (
            srv.client.post_json(
                "/query",
                {"query": "Attendance?", "tenant_id": DEFAULT_TENANT},
                headers=headers,
            ).status
            == 401
        )


def test_cross_tenant_query_and_documents_idor_rejected_with_403(
    rag_server_factory,
    closed_local_port: int,
) -> None:
    """Feature #12: Tenant A key attempting to query or list Tenant B gets HTTP 403."""
    keys = [
        {"key": VALID_ADMIN_KEY, "role": "admin", "tenant_id": None},
        {"key": VALID_TENANT_A_KEY, "role": "tenant", "tenant_id": "tenant_a"},
        {"key": VALID_TENANT_B_KEY, "role": "tenant", "tenant_id": "tenant_b"},
    ]
    srv = rag_server_factory(
        ollama_url=f"http://127.0.0.1:{closed_local_port}",
        api_keys=keys,
        tenants=["tenant_a", "tenant_b"],
        env={"REQUIRE_API_KEY": "1"},
    )
    hdr_a = {"X-API-Key": VALID_TENANT_A_KEY}

    q_cross = srv.client.post_json(
        "/query",
        {"query": "What is tuition?", "tenant_id": "tenant_b"},
        headers=hdr_a,
    )
    assert q_cross.status == 403, f"Cross-tenant /query must return 403, got {q_cross.status}"

    d_cross = srv.client.get("/documents", query={"tenant_id": "tenant_b"}, headers=hdr_a)
    assert d_cross.status == 403, f"Cross-tenant /documents must return 403, got {d_cross.status}"


def test_cross_tenant_upload_status_idor_rejected_with_403(
    rag_server_factory,
    closed_local_port: int,
) -> None:
    """Feature #12: Tenant B key cannot poll or process Tenant A's upload_id (IDOR -> 403)."""
    keys = [
        {"key": VALID_ADMIN_KEY, "role": "admin", "tenant_id": None},
        {"key": VALID_TENANT_A_KEY, "role": "tenant", "tenant_id": "tenant_a"},
        {"key": VALID_TENANT_B_KEY, "role": "tenant", "tenant_id": "tenant_b"},
    ]
    srv = rag_server_factory(
        ollama_url=f"http://127.0.0.1:{closed_local_port}",
        api_keys=keys,
        tenants=["tenant_a", "tenant_b"],
        env={"REQUIRE_API_KEY": "1"},
    )
    up_a = srv.client.post_multipart(
        "/upload",
        fields={"tenant_id": "tenant_a"},
        files={"file": ("secret_a.md", b"# Tenant A confidential\n", "text/markdown")},
        headers={"X-API-Key": VALID_TENANT_A_KEY},
    )
    assert up_a.status == 200
    uid = up_a.json()["upload_id"]
    fname = up_a.json()["filename"]

    st_b = srv.client.get(
        f"/upload/{uid}/status",
        query={"tenant_id": "tenant_b", "filename": fname},
        headers={"X-API-Key": VALID_TENANT_B_KEY},
    )
    assert st_b.status == 403, f"Cross-tenant upload status IDOR must return 403, got {st_b.status}"


def test_non_admin_blocked_from_tenant_create_delete_reindex_review_audit_403(
    rag_server_factory,
    closed_local_port: int,
) -> None:
    """Feature #12: Tenant-scoped key gets 403 on all admin-only management & audit routes."""
    keys = [
        {"key": VALID_ADMIN_KEY, "role": "admin", "tenant_id": None},
        {"key": VALID_TENANT_A_KEY, "role": "tenant", "tenant_id": "tenant_a"},
    ]
    srv = rag_server_factory(
        ollama_url=f"http://127.0.0.1:{closed_local_port}",
        api_keys=keys,
        tenants=["tenant_a"],
        env={"REQUIRE_API_KEY": "1"},
    )
    hdr_a = {"X-API-Key": VALID_TENANT_A_KEY}

    assert srv.client.get("/admin/status", headers=hdr_a).status == 403
    assert srv.client.get("/audit/status", headers=hdr_a).status == 403
    assert srv.client.get("/audit/scorecard", headers=hdr_a).status == 403
    assert srv.client.post_json("/tenants", {"tenant_id": "rogue_t"}, headers=hdr_a).status == 403
    assert srv.client.delete("/documents/tenant_a/doc.md", headers=hdr_a).status == 403
    assert srv.client.post_json("/documents/tenant_a/reindex", {}, headers=hdr_a).status == 403
    assert (
        srv.client.post_json(
            "/review/tenant_a/1/resolve", {"action": "approve"}, headers=hdr_a
        ).status
        == 403
    )


def test_start_py_refuses_non_loopback_bind_without_require_api_key(tmp_path: Path) -> None:
    """Feature #12: start.py --host 0.0.0.0 refuses startup when REQUIRE_API_KEY=0."""
    root = create_isolated_root(tmp_path, name="nonloop_0")
    port = find_free_port()
    env = isolated_cli_env(root, extra={"REQUIRE_API_KEY": "0", "API_KEY": ""})

    proc = subprocess.Popen(
        [project_python(), str(REPO_ROOT / "start.py"), "--host", "0.0.0.0", "--port", str(port)],
        cwd=str(REPO_ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        stdout, stderr = proc.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        pytest.fail(
            "SECURITY GAP: start.py allowed non-loopback bind 0.0.0.0 without REQUIRE_API_KEY=1"
        )
    combined = (stdout + "\n" + stderr).lower()
    assert proc.returncode != 0, f"Expected non-zero exit for unsafe 0.0.0.0 bind:\n{combined}"
    assert "require_api_key" in combined or "api" in combined or "loopback" in combined, (
        f"Expected clear auth/loopback policy message, got:\n{combined}"
    )


def test_start_py_refuses_non_loopback_bind_with_empty_api_key(tmp_path: Path) -> None:
    """Feature #12: start.py --host 0.0.0.0 refuses startup when REQUIRE_API_KEY=1 but no keys."""
    root = create_isolated_root(tmp_path, name="nonloop_nokey")
    port = find_free_port()
    env = isolated_cli_env(root, extra={"REQUIRE_API_KEY": "1", "API_KEY": ""})

    proc = subprocess.Popen(
        [project_python(), str(REPO_ROOT / "start.py"), "--host", "0.0.0.0", "--port", str(port)],
        cwd=str(REPO_ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        stdout, stderr = proc.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        pytest.fail(
            "SECURITY GAP: start.py allowed 0.0.0.0 bind with REQUIRE_API_KEY=1 and empty API_KEY"
        )
    assert proc.returncode != 0, f"Expected non-zero exit with empty API_KEY:\n{stdout}\n{stderr}"


# ===========================================================================
# 4. Upload Size, Corrupt File & Ingestion Error Boundaries
# ===========================================================================
def test_oversized_upload_rejected_with_413_payload_too_large(
    rag_server_factory,
    closed_local_port: int,
) -> None:
    """Feature #10/#12: Upload exceeding MAX_FILE_SIZE returns HTTP 413."""
    srv = rag_server_factory(
        ollama_url=f"http://127.0.0.1:{closed_local_port}",
        env={"MAX_FILE_SIZE": "1024"},
    )
    oversized = b"A" * 2048
    resp = srv.client.post_multipart(
        "/upload",
        fields={"tenant_id": DEFAULT_TENANT},
        files={"file": ("too_large.md", oversized, "text/markdown")},
    )
    assert resp.status == 413, f"Expected HTTP 413 for oversized upload, got {resp.status}: {resp.text}"


def test_empty_zero_byte_pdf_upload_fails_cleanly_without_crashing_server(
    tmp_path: Path,
    rag_server_factory,
    closed_local_port: int,
    synthetic_corpus_factory,
) -> None:
    """Feature #10: 0-byte corrupt PDF upload fails cleanly while server stays healthy."""
    root = create_isolated_root(tmp_path, name="empty_pdf", tenants=[DEFAULT_TENANT])
    corrupt = synthetic_corpus_factory.write_corrupt_pdf(filename="empty_zero.pdf", empty=True)
    srv = rag_server_factory(root=root, ollama_url=f"http://127.0.0.1:{closed_local_port}")

    up_resp = srv.client.post_multipart(
        "/upload",
        fields={"tenant_id": DEFAULT_TENANT},
        files={"file": (corrupt.name, corrupt.read_bytes(), "application/pdf")},
    )
    assert up_resp.status in (200, 400, 422)
    if up_resp.status == 200:
        data = up_resp.json()
        srv.client.post_json(
            f"/upload/{data['upload_id']}/process",
            {},
            query={"tenant_id": DEFAULT_TENANT, "filename": data["filename"]},
        )
    health = srv.client.get("/health")
    assert health.status == 200 and health.json().get("status") == "ok"


def test_corrupt_garbage_pdf_recorded_failed_while_sibling_valid_doc_succeeds(
    tmp_path: Path,
    synthetic_corpus_factory,
) -> None:
    """Feature #10: Corrupt PDF is marked FAILED in manifest.db without crashing sibling valid doc."""
    root = create_isolated_root(tmp_path, name="corrupt_sib", tenants=["t_mix"])
    raw_dir = root / "data" / "tenants" / "t_mix" / "raw"
    synthetic_corpus_factory.write_corrupt_pdf(filename="broken_garbage.pdf", dest_dir=raw_dir)
    synthetic_corpus_factory.write_policy_md(filename="valid_sibling.md", dest_dir=raw_dir)

    proc = subprocess.run(
        [project_python(), str(REPO_ROOT / "pipeline.py"), "--tenant", "t_mix"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        env=isolated_cli_env(root),
        timeout=180,
    )
    assert proc.returncode == 0, f"Corrupt PDF crashed entire batch: {proc.stdout}\n{proc.stderr}"

    manifest_db = root / "data" / "tenants" / "t_mix" / "manifest.db"
    assert manifest_db.is_file()
    con = sqlite3.connect(str(manifest_db))
    try:
        rows = con.execute(
            "SELECT doc_id, parse_status, error_message FROM manifest"
        ).fetchall()
    finally:
        con.close()

    by_doc = {str(r[0]): (str(r[1]).upper(), r[2]) for r in rows}
    corrupt_matches = [v for k, v in by_doc.items() if "broken_garbage.pdf" in k]
    valid_matches = [v for k, v in by_doc.items() if "valid_sibling.md" in k]
    assert corrupt_matches and corrupt_matches[0][0] == "FAILED", (
        f"Expected broken_garbage.pdf to be recorded FAILED in manifest.db, got: {by_doc}"
    )
    assert corrupt_matches[0][1], "Expected non-empty error_message for failed corrupt PDF"
    assert valid_matches and valid_matches[0][0] == "SUCCESS", (
        f"Expected sibling valid_sibling.md to succeed despite corrupt PDF, got: {by_doc}"
    )


def test_pipeline_cli_empty_or_missing_raw_dir_exits_cleanly(tmp_path: Path) -> None:
    """Feature #10: pipeline.py on empty raw/ exits cleanly without unhandled traceback."""
    root = create_isolated_root(tmp_path, name="empty_raw", tenants=["t_empty"])
    proc = subprocess.run(
        [project_python(), str(REPO_ROOT / "pipeline.py"), "--tenant", "t_empty"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        env=isolated_cli_env(root),
        timeout=60,
    )
    assert proc.returncode == 0, f"Empty raw/ dir should exit cleanly: {proc.stdout}\n{proc.stderr}"
    assert "Traceback (most recent call last)" not in proc.stderr


def test_build_exam_results_cli_missing_tabular_duckdb_fails_cleanly(tmp_path: Path) -> None:
    """Feature #11: build_exam_results.py fails cleanly without partial analytics.duckdb."""
    root = create_isolated_root(tmp_path, name="missing_tab", tenants=["no_such_db"])
    proc = subprocess.run(
        [project_python(), str(REPO_ROOT / "ingestion" / "build_exam_results.py"), "no_such_db"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        env=isolated_cli_env(root),
        timeout=30,
    )
    assert proc.returncode != 0, "Expected non-zero exit when tabular.duckdb does not exist"
    assert not (root / "data" / "tenants" / "no_such_db" / "analytics.duckdb").exists()


# ===========================================================================
# 5. Hybrid FTS5, Abstention, Zero-Egress & SSE Error Boundaries
# ===========================================================================
def test_fts5_special_characters_query_never_causes_500(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #8: Special FTS5 operators/punctuation in queries never raise OperationalError 500."""
    root = create_isolated_root(tmp_path, name="fts5_chars", tenants=[DEFAULT_TENANT])
    policy = synthetic_corpus_factory.write_policy_md()
    srv = rag_server_factory(root=root, ollama_url=mock_ollama_server.base_url)
    res = upload_and_process_file(srv.client, DEFAULT_TENANT, policy.name, policy.read_bytes())
    assert str(res["status_response"].get("status", "")).upper() == "SUCCESS"

    tricky_queries = [
        'foo:bar (baz)* OR "unclosed quote',
        "attendance -- NOT AND NEAR/3 ^^^ :::",
        "*** ??? [[[ ]]] {{{ }}}",
    ]
    for q in tricky_queries:
        resp = srv.client.post_json("/query", {"query": q, "tenant_id": DEFAULT_TENANT})
        assert resp.status == 200, (
            f"FTS5 special-char query crashed with {resp.status}: {q!r} -> {resp.text}"
        )


def test_zero_result_unrelated_query_abstains_strictly_without_hallucinating(
    tmp_path: Path,
    rag_server_factory,
    closed_local_port: int,
    synthetic_corpus_factory,
) -> None:
    """Feature #8/#9: Unrelated out-of-corpus query offline abstains cleanly without hallucination."""
    root = create_isolated_root(tmp_path, name="abstain_0", tenants=[DEFAULT_TENANT])
    policy = synthetic_corpus_factory.write_policy_md()
    srv = rag_server_factory(
        root=root,
        ollama_url=f"http://127.0.0.1:{closed_local_port}",
        env={"ALLOW_EXTERNAL_LLM": "0"},
    )
    res = upload_and_process_file(srv.client, DEFAULT_TENANT, policy.name, policy.read_bytes())
    assert str(res["status_response"].get("status", "")).upper() == "SUCCESS"

    resp = srv.client.post_json(
        "/query",
        {
            "query": "What is the Martian atmospheric xenon boiling point on Olympus Mons?",
            "tenant_id": DEFAULT_TENANT,
        },
    )
    assert resp.status == 200
    answer = str(resp.json().get("answer", "")).lower()
    assert any(
        cue in answer
        for cue in (
            "not found",
            "no relevant",
            "cannot answer",
            "not available",
            "insufficient",
            "don't have",
            "do not have",
            "institutional",
            "no matching",
        )
    ), f"Expected honest institutional abstention on completely unrelated query, got: {resp.json()}"


def test_allow_external_llm_zero_blocks_egress_even_when_multiple_keys_set(
    tmp_path: Path,
    rag_server_factory,
    closed_local_port: int,
    synthetic_corpus_factory,
) -> None:
    """Feature #9/#12: Zero-egress holds even if NVIDIA/GROQ/OPENAI keys are all populated."""
    trap = MockOllamaServer()
    try:
        root = create_isolated_root(tmp_path, name="egress_multi", tenants=[DEFAULT_TENANT])
        policy = synthetic_corpus_factory.write_policy_md()
        srv = rag_server_factory(
            root=root,
            ollama_url=f"http://127.0.0.1:{closed_local_port}",
            env={
                "ALLOW_EXTERNAL_LLM": "0",
                "LLM_PROVIDER": "openai_compatible",
                "OPENAI_API_KEY": "sk-test-blocked-1",
                "NVIDIA_API_KEY": "nvapi-test-blocked-2",
                "GROQ_API_KEY": "gsk-test-blocked-3",
                "OPENAI_BASE_URL": trap.base_url,
            },
        )
        res = upload_and_process_file(srv.client, DEFAULT_TENANT, policy.name, policy.read_bytes())
        assert str(res["status_response"].get("status", "")).upper() == "SUCCESS"

        trap.clear_requests()
        srv.client.post_json(
            "/query",
            {"query": "What is the scholarship deadline?", "tenant_id": DEFAULT_TENANT},
        )
        assert len(trap.received_requests) == 0, (
            f"External LLM trap received requests with ALLOW_EXTERNAL_LLM=0: "
            f"{trap.received_requests}"
        )
    finally:
        trap.close()


def test_query_stream_sse_bad_tenant_or_empty_query_returns_clean_error(
    rag_server_factory,
    closed_local_port: int,
) -> None:
    """Feature #9: POST /query/stream rejects traversal tenant or blank query cleanly."""
    srv = rag_server_factory(ollama_url=f"http://127.0.0.1:{closed_local_port}")

    status_bad_t, _, events_t = srv.client.stream_sse(
        "POST",
        "/query/stream",
        payload={"query": "Attendance?", "tenant_id": "../evil"},
    )
    assert status_bad_t in (400, 422) or any(ev["event"] == "error" for ev in events_t), (
        f"Expected 400 or SSE error event for bad tenant, got status={status_bad_t} events={events_t}"
    )

    status_blank, _, events_b = srv.client.stream_sse(
        "POST",
        "/query/stream",
        payload={"query": "   ", "tenant_id": DEFAULT_TENANT},
    )
    assert status_blank in (400, 422) or any(ev["event"] == "error" for ev in events_b), (
        f"Expected 400 or SSE error event for blank query, got status={status_blank} events={events_b}"
    )


def test_malformed_csv_rows_routed_to_needs_review_quarantine(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #11: Malformed CSV rows (missing roll / SGPA > 10) route to needs_review queue."""
    root = create_isolated_root(tmp_path, name="malformed_csv", tenants=[DEFAULT_TENANT])
    bad_csv = synthetic_corpus_factory.write_malformed_csv()
    srv = rag_server_factory(root=root, ollama_url=mock_ollama_server.base_url)

    res = upload_and_process_file(
        srv.client,
        DEFAULT_TENANT,
        bad_csv.name,
        bad_csv.read_bytes(),
        content_type="text/csv",
    )
    assert str(res["status_response"].get("status", "")).upper() == "SUCCESS"

    rev = srv.client.get("/review")
    assert rev.status == 200
    items = rev.json().get("items", [])
    assert len(items) >= 1, (
        f"Expected malformed CSV rows to be quarantined in GET /review, got: {rev.json()}"
    )


# ===========================================================================
# 6. INK-Q/agy-fast Negative & Security Boundaries
# ===========================================================================
@pytest.mark.parametrize("bad_stdin", ["{malformed json not closed\n", ""])
def test_agy_fast_session_start_malformed_json_and_empty_stdin_fail_open(
    bad_stdin: str,
    tmp_path: Path,
) -> None:
    """Feature #1: SessionStart hook strictly fails open returning exit 0 and `{}`."""
    hook_js = AGY_FAST_DIR / "dist" / "session-start.mjs"
    assert hook_js.is_file(), f"Missing SessionStart hook: {hook_js}"

    proc = subprocess.run(
        ["node", str(hook_js)],
        input=bad_stdin,
        capture_output=True,
        text=True,
        env=agy_fast_env(tmp_path),
        timeout=10,
    )
    assert proc.returncode == 0, f"SessionStart failed to fail-open: rc={proc.returncode}"
    assert json.loads(proc.stdout) == {}, f"Expected '{{}}' fail-open output, got: {proc.stdout!r}"


def test_agy_fast_session_start_plugin_dir_cwd_guard_returns_empty_json(tmp_path: Path) -> None:
    """Feature #1: SessionStart never emits snapshot when cwd is plugin's own install dir."""
    hook_js = AGY_FAST_DIR / "dist" / "session-start.mjs"
    assert hook_js.is_file(), f"Missing SessionStart hook: {hook_js}"

    proc = subprocess.run(
        ["node", str(hook_js)],
        input=json.dumps({"cwd": str(AGY_FAST_DIR)}) + "\n",
        capture_output=True,
        text=True,
        env=agy_fast_env(tmp_path),
        timeout=10,
    )
    assert proc.returncode == 0
    assert json.loads(proc.stdout) == {}, (
        f"Plugin-dir cwd guard failed; expected '{{}}', got: {proc.stdout!r}"
    )


def test_agy_fast_mcp_malformed_jsonrpc_returns_32700(tmp_path: Path) -> None:
    """Feature #1: Corrupt JSON-RPC frame yields standard JSON-RPC parse error -32700."""
    rc, responses, stderr = mcp_send_ndjson(
        ["{corrupt_json_frame_not_valid"],
        env=agy_fast_env(tmp_path),
    )
    assert rc == 0, f"MCP server crashed on malformed JSON: rc={rc} stderr={stderr}"
    errors = [r.get("error", {}) for r in responses if "error" in r]
    assert any(e.get("code") == -32700 for e in errors), (
        f"Expected JSON-RPC error -32700 for corrupt JSON, got: {responses}"
    )


def test_agy_fast_mcp_unknown_method_returns_32601(tmp_path: Path) -> None:
    """Feature #1: Unknown JSON-RPC method yields -32601 Method Not Found."""
    rc, responses, _ = mcp_send_ndjson(
        [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "e2e", "version": "1.0"},
                },
            },
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 77, "method": "definitely/unknown_method"},
        ],
        env=agy_fast_env(tmp_path),
    )
    assert rc == 0
    by_id = {m["id"]: m for m in responses if "id" in m}
    assert 77 in by_id and by_id[77].get("error", {}).get("code") == -32601, (
        f"Expected -32601 for unknown method, got: {by_id.get(77)}"
    )


def test_agy_fast_mcp_unknown_tool_returns_32602(tmp_path: Path) -> None:
    """Feature #1: Calling an unknown MCP tool returns -32602 Invalid Params."""
    rc, responses, _ = mcp_send_ndjson(
        [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "e2e", "version": "1.0"},
                },
            },
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {
                "jsonrpc": "2.0",
                "id": 78,
                "method": "tools/call",
                "params": {"name": "nonexistent_tool_xyz", "arguments": {}},
            },
        ],
        env=agy_fast_env(tmp_path),
    )
    assert rc == 0
    by_id = {m["id"]: m for m in responses if "id" in m}
    assert 78 in by_id and by_id[78].get("error", {}).get("code") == -32602, (
        f"Expected -32602 for unknown tool, got: {by_id.get(78)}"
    )


def test_agy_fast_cli_invalid_args_and_git_write_injection_rejected(tmp_path: Path) -> None:
    """Feature #1: Invalid --cli flags fail non-zero and git write injection is blocked."""
    server_js = AGY_FAST_DIR / "dist" / "mcp-server.mjs"
    assert server_js.is_file(), f"Missing MCP server: {server_js}"
    env = agy_fast_env(tmp_path)

    bad_cli = subprocess.run(
        ["node", str(server_js), "--cli", "definitely_not_a_cmd", "--unknown-flag"],
        capture_output=True,
        text=True,
        env=env,
        timeout=15,
    )
    assert bad_cli.returncode != 0 and (bad_cli.stderr.strip() or bad_cli.stdout.strip())

    rc, responses, _ = mcp_send_ndjson(
        [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "e2e", "version": "1.0"},
                },
            },
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {
                "jsonrpc": "2.0",
                "id": 79,
                "method": "tools/call",
                "params": {
                    "name": "batch_search",
                    "arguments": {
                        "cwd": str(REPO_ROOT),
                        "queries": [{"type": "git", "pattern": "push --force"}],
                    },
                },
            },
        ],
        env=env,
    )
    assert rc == 0
    by_id = {m["id"]: m for m in responses if "id" in m}
    assert 79 in by_id
    resp = by_id[79]
    blocked = bool(resp.get("error")) or bool(resp.get("result", {}).get("isError")) or (
        "not allowed" in json.dumps(resp).lower()
        or "disallowed" in json.dumps(resp).lower()
        or "invalid" in json.dumps(resp).lower()
        or "error" in json.dumps(resp).lower()
    )
    assert blocked, f"Expected read-only git allowlist to reject 'push --force', got: {resp}"


# ===========================================================================
# 7. Google Drive, Docs Secret Hygiene & Audit Tamper Boundaries
# ===========================================================================
def test_gdrive_sync_script_rejects_invalid_cli_flags_zero_mutation(fake_gdrive_guard) -> None:
    """Feature #2: Unknown CLI flags exit non-zero without invoking gdrive."""
    script = REPO_ROOT / "scripts" / "sync_gdrive_backup.py"
    assert script.is_file(), f"Missing Drive sync script: {script}"

    fake_bin, call_log = fake_gdrive_guard(mode="stub_readonly")
    env = os.environ.copy()
    env["PATH"] = f"{fake_bin}:{env.get('PATH', '')}"

    proc = subprocess.run(
        [project_python(), str(script), "--definitely-invalid-flag-xyz"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        env=env,
        timeout=15,
    )
    assert proc.returncode != 0
    assert not call_log.exists() or call_log.read_text(encoding="utf-8").strip() == "", (
        "Invalid CLI flags must never invoke gdrive"
    )


def test_gdrive_sync_script_handles_unauthenticated_gdrive_cleanly(fake_gdrive_guard) -> None:
    """Feature #2: Unauthenticated/failing gdrive does not produce unhandled traceback or mutate."""
    script = REPO_ROOT / "scripts" / "sync_gdrive_backup.py"
    assert script.is_file(), f"Missing Drive sync script: {script}"

    fake_bin, call_log = fake_gdrive_guard(mode="unauthenticated")
    env = os.environ.copy()
    env["PATH"] = f"{fake_bin}:{env.get('PATH', '')}"

    proc = subprocess.run(
        [project_python(), str(script), "--dry-run"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        env=env,
        timeout=45,
    )
    assert proc.returncode != 99, "Dry-run attempted gdrive mutate!"
    assert "Traceback (most recent call last)" not in proc.stderr, (
        f"Unhandled traceback on unauthenticated gdrive:\n{proc.stderr}"
    )
    if call_log.is_file():
        assert "mutate" not in call_log.read_text(encoding="utf-8").split()


def test_prd_and_trd_contain_zero_hardcoded_secrets_or_personal_pii() -> None:
    """Features #4 & #5: PRD and TRD contain zero API keys, PATs, or personal PII."""
    secret_patterns = [
        r"\bnvapi-[A-Za-z0-9_-]{12,}",
        r"\bsk-[A-Za-z0-9_-]{20,}",
        r"\bghp_[A-Za-z0-9]{20,}",
        r"\bgsk_[A-Za-z0-9]{20,}",
        r"1990648223",
        r"9503312346",
    ]
    for doc_name in ("PRD.md", "TRD.md"):
        doc_path = REPO_ROOT / "docs" / doc_name
        assert doc_path.is_file(), f"Missing deliverable: {doc_path}"
        content = doc_path.read_text(encoding="utf-8")
        for pat in secret_patterns:
            matches = re.findall(pat, content)
            assert not matches, f"Secret/PII match {pat!r} found in docs/{doc_name}: {matches}"


def test_audit_jsonl_tamper_detected_by_hash_chain_verifier(
    rag_server_factory,
    closed_local_port: int,
) -> None:
    """Feature #12: Mutating a recorded audit.jsonl line breaks hash-chain integrity detection."""
    srv = rag_server_factory(
        ollama_url=f"http://127.0.0.1:{closed_local_port}",
        env={"REQUIRE_API_KEY": "1", "API_KEY": VALID_ADMIN_KEY},
    )
    hdrs = {"X-API-Key": VALID_ADMIN_KEY}
    assert srv.client.get("/tenants", headers=hdrs).status == 200
    assert srv.client.get("/admin/status", headers=hdrs).status == 200

    audit_path = srv.root / "data" / "audit.jsonl"
    entries = verify_audit_jsonl_chain(audit_path)
    assert len(entries) >= 2

    # Tamper entry 0's entry_hash -> breaks entry 1's prev_hash link
    tampered = list(entries)
    tampered[0] = dict(tampered[0])
    tampered[0]["entry_hash"] = "f" * 64
    audit_path.write_text(
        "\n".join(json.dumps(e) for e in tampered) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(AssertionError, match="Hash chain broken"):
        verify_audit_jsonl_chain(audit_path)
