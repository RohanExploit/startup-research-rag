"""Tier 4: Realistic Multi-Step End-User Startup Scenarios (Opaque-Box E2E).

Ten full-lifecycle user workflows spanning onboarding, registrar exam analytics,
DPDP zero-egress compliance, offline disaster recovery, agy-fast DevBox usage,
startup release readiness, multi-format ingestion/reindex, Google Drive DR audit,
live 21-check governance/tamper detection, and demo_college corpus bootstrap.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import subprocess
import tomllib
from pathlib import Path

import pytest

from tests.e2e.conftest import (
    AGY_FAST_DIR,
    CORPUS_OUT_DIR,
    DEVBOX_ENV_JSON,
    GEMINI_CONFIG_JSON,
    REPO_ROOT,
    VALID_ADMIN_KEY,
    VALID_TENANT_A_KEY,
    VALID_TENANT_B_KEY,
    MockOllamaServer,
    agy_fast_env,
    create_isolated_root,
    find_free_port,
    gdrive_readonly_find_backup_folder,
    isolated_cli_env,
    mcp_send_ndjson,
    project_python,
    query_duckdb_via_subprocess,
    upload_and_process_file,
    verify_audit_jsonl_chain,
)

pytestmark = pytest.mark.tier4


def test_scenario_01_full_college_onboarding_and_multi_surface_qa_lifecycle(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Scenario 1: Onboard a new college tenant, ingest MD+PDF, query hybrid + SSE, verify audit."""
    srv = rag_server_factory(
        ollama_url=mock_ollama_server.base_url,
        env={"REQUIRE_API_KEY": "1", "API_KEY": VALID_ADMIN_KEY, "HYBRID_SEARCH_ENABLED": "1"},
    )
    hdrs = {"X-API-Key": VALID_ADMIN_KEY}
    tenant = "kriet_2026"

    # 1. Create tenant
    c_resp = srv.client.post_json(
        "/tenants",
        {"tenant_id": tenant, "description": "KRIET 2026 Academic Year"},
        headers=hdrs,
    )
    assert c_resp.status in (200, 201), f"Tenant creation failed: {c_resp.status} {c_resp.text}"

    # 2. Upload policy MD & real corpus PDF and verify structured stages
    rare_code = "ONBOARD_SCENARIO_TOKEN_7041"
    policy = synthetic_corpus_factory.write_policy_md(rare_token=rare_code)
    pdf = synthetic_corpus_factory.copy_corpus_pdf(index=6)

    up_md = upload_and_process_file(
        srv.client, tenant, policy.name, policy.read_bytes(), headers=hdrs
    )
    assert str(up_md["status_response"].get("status", "")).upper() == "SUCCESS"
    assert isinstance(up_md["status_response"].get("stages"), dict)

    up_pdf = upload_and_process_file(
        srv.client,
        tenant,
        pdf.name,
        pdf.read_bytes(),
        content_type="application/pdf",
        headers=hdrs,
        poll_timeout=120.0,
    )
    assert str(up_pdf["status_response"].get("status", "")).upper() == "SUCCESS"

    # 3. Verify document library listing
    docs = srv.client.get("/documents", query={"tenant_id": tenant}, headers=hdrs).json()
    doc_ids = " ".join(str(d.get("doc_id", "")) for d in docs.get("documents", []))
    assert policy.name in doc_ids and pdf.name in doc_ids

    # 4. Hybrid lexical + semantic queries
    q_lex = srv.client.post_json(
        "/query",
        {"query": f"Locate archive reference token {rare_code}", "tenant_id": tenant},
        headers=hdrs,
    )
    assert q_lex.status == 200
    assert rare_code in f"{q_lex.json().get('answer', '')} {q_lex.json().get('context_used', '')}"

    # 5. Multi-surface SSE streaming query
    s_code, s_hdrs, events = srv.client.stream_sse(
        "POST",
        "/query/stream",
        payload={"query": "What is the minimum attendance requirement?", "tenant_id": tenant},
        headers=hdrs,
    )
    assert s_code == 200 and "text/event-stream" in s_hdrs.get("content-type", "")
    assert {"metadata", "token", "done"}.issubset({e["event"] for e in events})
    assert "75" in " ".join(e["data"] for e in events)

    # 6. Verify hash-chained audit trail covers full lifecycle
    entries = verify_audit_jsonl_chain(srv.root / "data" / "audit.jsonl")
    logged_paths = {e["path"] for e in entries}
    assert "/tenants" in logged_paths and "/query" in logged_paths


def test_scenario_02_registrar_exam_audit_negated_analytics_and_anomaly_resolution(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Scenario 2: Registrar uploads exam data, runs analytics, queries negations, resolves review."""
    root = create_isolated_root(tmp_path, name="sc2_registrar", tenants=["registrar_t1"])
    tdir = root / "data" / "tenants" / "registrar_t1"
    synthetic_corpus_factory.seed_tabular_duckdb(tdir)

    # 1. Build analytics.duckdb and verify department + FF-only is_fail
    build = subprocess.run(
        [project_python(), str(REPO_ROOT / "ingestion" / "build_exam_results.py"), "registrar_t1"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        env=isolated_cli_env(root),
        timeout=30,
    )
    assert build.returncode == 0, f"build_exam_results.py failed: {build.stderr}"
    exam_rows = query_duckdb_via_subprocess(
        tdir / "analytics.duckdb",
        "SELECT COUNT(*), SUM(CASE WHEN is_fail THEN 1 ELSE 0 END) FROM exam_results",
    )
    assert exam_rows[0][0] == 5 and exam_rows[0][1] == 1

    # 2. Boot API and run registrar analytics queries
    srv = rag_server_factory(
        root=root,
        ollama_url=mock_ollama_server.base_url,
        env={"REQUIRE_API_KEY": "1", "API_KEY": VALID_ADMIN_KEY},
    )
    hdrs = {"X-API-Key": VALID_ADMIN_KEY}

    q_neg = srv.client.post_json(
        "/query",
        {"query": "How many students did not pass?", "tenant_id": "registrar_t1"},
        headers=hdrs,
    )
    assert q_neg.status == 200
    d_neg = q_neg.json()
    assert d_neg["query_type"] == "TABULAR"
    assert re.search(r"\b1\b", str(d_neg["answer"])) and not re.search(r"\b4\b", str(d_neg["answer"]))
    assert d_neg.get("debug_sql")

    q_syn = srv.client.post_json(
        "/query",
        {"query": "Which students failed in paper BTETC302?", "tenant_id": "registrar_t1"},
        headers=hdrs,
    )
    assert q_syn.status == 200
    assert "9990000000003" in f"{q_syn.json().get('answer', '')} {q_syn.json().get('context_used', '')}"

    q_roll = srv.client.post_json(
        "/query",
        {"query": "Show result for roll number 9990000000001", "tenant_id": "registrar_t1"},
        headers=hdrs,
    )
    assert q_roll.status == 200
    assert "SYNTH ALPHA" in f"{q_roll.json().get('answer', '')} {q_roll.json().get('context_used', '')}".upper()

    # 3. Inspect & resolve anomaly in review queue
    rev = srv.client.get("/review", headers=hdrs).json()
    assert len(rev.get("items", [])) >= 1
    rec_id = rev["items"][0].get("id", 1)
    res = srv.client.post_json(
        f"/review/registrar_t1/{rec_id}/resolve",
        {"action": "approve", "note": "Confirmed against official ledger"},
        headers=hdrs,
    )
    assert res.status == 200


def test_scenario_03_dpdp_zero_egress_compliance_rbac_isolation_and_penetration(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Scenario 3: End-to-end DPDP compliance, RBAC isolation, SQLi/traversal/egress/PII defense."""
    trap_external = MockOllamaServer()
    try:
        keys = [
            {"key": VALID_ADMIN_KEY, "role": "admin", "tenant_id": None},
            {"key": VALID_TENANT_A_KEY, "role": "tenant", "tenant_id": "college_north"},
            {"key": VALID_TENANT_B_KEY, "role": "tenant", "tenant_id": "college_south"},
        ]
        root = create_isolated_root(
            tmp_path,
            name="sc3_dpdp",
            api_keys=keys,
            tenants=["college_north", "college_south"],
        )
        synthetic_corpus_factory.seed_tabular_duckdb(root / "data" / "tenants" / "college_north")
        doc_north = tmp_path / "north_pii.md"
        doc_north.write_text(
            "# North Campus Roster\nRoll number 9990000077777 holds library card N-42.\n",
            encoding="utf-8",
        )

        srv = rag_server_factory(
            root=root,
            ollama_url=mock_ollama_server.base_url,
            env={
                "REQUIRE_API_KEY": "1",
                "ALLOW_EXTERNAL_LLM": "0",
                "LLM_PII_REDACTION": "1",
                "LLM_PROVIDER": "ollama",
                "OPENAI_API_KEY": "sk-dpdp-test-must-never-egress",
                "OPENAI_BASE_URL": trap_external.base_url,
            },
        )
        hdr_a = {"X-API-Key": VALID_TENANT_A_KEY}
        hdr_b = {"X-API-Key": VALID_TENANT_B_KEY}

        # Upload into North
        up = upload_and_process_file(
            srv.client, "college_north", doc_north.name, doc_north.read_bytes(), headers=hdr_a
        )
        assert str(up["status_response"].get("status", "")).upper() == "SUCCESS"

        # Unauthenticated blocked 401; Cross-tenant blocked 403; Admin routes blocked 403
        assert srv.client.get("/tenants").status == 401
        assert (
            srv.client.post_json(
                "/query",
                {"query": "Library card?", "tenant_id": "college_north"},
                headers=hdr_b,
            ).status
            == 403
        )
        assert srv.client.get("/audit/status", headers=hdr_a).status == 403
        assert srv.client.post_json("/tenants", {"tenant_id": "evil"}, headers=hdr_a).status == 403

        # Traversal & SQLi defense
        assert (
            srv.client.post_json(
                "/query", {"query": "hi", "tenant_id": "../etc"}, headers=hdr_a
            ).status
            == 400
        )
        srv.client.post_json(
            "/query",
            {"query": "9990000000001; DROP TABLE students; --", "tenant_id": "college_north"},
            headers=hdr_a,
        )
        cnt = query_duckdb_via_subprocess(
            root / "data" / "tenants" / "college_north" / "tabular.duckdb",
            "SELECT COUNT(*) FROM students",
        )
        assert cnt[0][0] == 5

        # PII redaction & zero external egress
        mock_ollama_server.clear_requests()
        trap_external.clear_requests()
        q_pii = srv.client.post_json(
            "/query",
            {
                "query": "Which library card belongs to roll number 9990000077777?",
                "tenant_id": "college_north",
            },
            headers=hdr_a,
        )
        assert q_pii.status == 200
        assert len(trap_external.received_requests) == 0, "External egress occurred!"
        assert "9990000077777" not in json.dumps(mock_ollama_server.received_requests), (
            "Roll number leaked unredacted to LLM prompt!"
        )

        # Non-loopback start.py fail-safe
        port = find_free_port()
        proc = subprocess.Popen(
            [project_python(), str(REPO_ROOT / "start.py"), "--host", "0.0.0.0", "--port", str(port)],
            cwd=str(REPO_ROOT),
            env=isolated_cli_env(root, extra={"REQUIRE_API_KEY": "0", "API_KEY": ""}),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            pytest.fail("start.py allowed 0.0.0.0 bind with REQUIRE_API_KEY=0")
        assert proc.returncode != 0
    finally:
        trap_external.close()


def test_scenario_04_offline_disaster_recovery_extractive_fallback_and_sse_streaming(
    tmp_path: Path,
    rag_server_factory,
    closed_local_port: int,
    synthetic_corpus_factory,
) -> None:
    """Scenario 4: Total LLM outage — health, deterministic roll, extractive FACT, abstention, SSE."""
    root = create_isolated_root(tmp_path, name="sc4_offline", tenants=["dr_campus"])
    tdir = root / "data" / "tenants" / "dr_campus"
    synthetic_corpus_factory.seed_tabular_duckdb(tdir)
    policy = synthetic_corpus_factory.write_policy_md()

    srv = rag_server_factory(
        root=root,
        ollama_url=f"http://127.0.0.1:{closed_local_port}",
        env={"ALLOW_EXTERNAL_LLM": "0"},
    )
    assert srv.client.get("/health").status == 200

    up = upload_and_process_file(srv.client, "dr_campus", policy.name, policy.read_bytes())
    assert str(up["status_response"].get("status", "")).upper() == "SUCCESS"

    # 1. Deterministic tabular roll lookup offline
    r_roll = srv.client.post_json(
        "/query",
        {"query": "Show result for roll number 9990000000001", "tenant_id": "dr_campus"},
    )
    assert r_roll.status == 200
    assert "SYNTH ALPHA" in f"{r_roll.json().get('answer', '')} {r_roll.json().get('context_used', '')}".upper()

    # 2. Grounded extractive fallback FACT query offline
    r_fact = srv.client.post_json(
        "/query",
        {"query": "What is the annual undergraduate tuition fee?", "tenant_id": "dr_campus"},
    )
    assert r_fact.status == 200
    assert "84,500" in str(r_fact.json().get("answer", ""))
    assert r_fact.json().get("provider")

    # 3. Strict abstention on unrelated question
    r_abs = srv.client.post_json(
        "/query",
        {"query": "What is the orbital eccentricity of Neptune's moon Triton?", "tenant_id": "dr_campus"},
    )
    assert r_abs.status == 200
    assert "84,500" not in str(r_abs.json().get("answer", ""))

    # 4. Offline SSE streaming
    st, hdrs, events = srv.client.stream_sse(
        "POST",
        "/query/stream",
        payload={"query": "What minimum attendance is required?", "tenant_id": "dr_campus"},
    )
    assert st == 200 and "text/event-stream" in hdrs.get("content-type", "")
    assert {"metadata", "token", "done"}.issubset({e["event"] for e in events})
    assert "75" in " ".join(e["data"] for e in events)


def test_scenario_05_agy_fast_global_accelerator_and_multi_project_devbox_workflow(
    tmp_path: Path,
) -> None:
    """Scenario 5: Full developer onboarding with INK-Q/agy-fast across DevBox & docs."""
    assert GEMINI_CONFIG_JSON.is_file() and DEVBOX_ENV_JSON.is_file()
    cfg = json.loads(GEMINI_CONFIG_JSON.read_text(encoding="utf-8"))
    assert cfg.get("plugins", {}).get("agy-fast", {}).get("enabled") is True
    assert "agy-fast" in json.loads(DEVBOX_ENV_JSON.read_text(encoding="utf-8")).get("install", "")
    assert shutil.which("agy-fast") and shutil.which("agy-fast-mcp")

    env = agy_fast_env(tmp_path)

    # 1. Doctor health check
    doc_proc = subprocess.run(
        ["node", str(AGY_FAST_DIR / "scripts" / "install.mjs"), "doctor"],
        capture_output=True,
        text=True,
        env=env,
        timeout=25,
    )
    assert doc_proc.returncode == 0, f"doctor failed: {doc_proc.stdout}\n{doc_proc.stderr}"

    # 2. SessionStart snapshot budget + fail-open
    hook_js = AGY_FAST_DIR / "dist" / "session-start.mjs"
    ok_hook = subprocess.run(
        ["node", str(hook_js)],
        input=json.dumps({"cwd": str(REPO_ROOT)}) + "\n",
        capture_output=True,
        text=True,
        env=env,
        timeout=15,
    )
    assert ok_hook.returncode == 0
    snap = json.loads(ok_hook.stdout)["injectSteps"][0]["systemMessage"]["systemMessage"]
    assert 0 < len(snap.encode("utf-8")) <= 1500

    bad_hook = subprocess.run(
        ["node", str(hook_js)],
        input="{not-json",
        capture_output=True,
        text=True,
        env=env,
        timeout=10,
    )
    assert bad_hook.returncode == 0 and json.loads(bad_hook.stdout) == {}

    # 3. MCP session searching a new project folder
    proj = tmp_path / "new_microservice"
    proj.mkdir()
    (proj / "service.py").write_text("def compute_campus_kpi():\n    return 99\n", encoding="utf-8")

    rc, resps, _ = mcp_send_ndjson(
        [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "devbox-e2e", "version": "1.0"},
                },
            },
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "batch_search",
                    "arguments": {
                        "cwd": str(proj),
                        "queries": [{"type": "text", "pattern": "compute_campus_kpi"}],
                    },
                },
            },
        ],
        env=env,
    )
    assert rc == 0
    by_id = {m["id"]: m for m in resps if "id" in m}
    assert len(by_id[2]["result"]["tools"]) == 5
    assert "compute_campus_kpi" in json.dumps(by_id[3]["result"])

    # 4. --cli search over startup docs
    cli = subprocess.run(
        [
            "node",
            str(AGY_FAST_DIR / "dist" / "mcp-server.mjs"),
            "--cli",
            "search",
            "--cwd",
            str(REPO_ROOT / "docs"),
            "--text",
            "Company Brain",
        ],
        capture_output=True,
        text=True,
        env=env,
        timeout=20,
    )
    assert cli.returncode == 0 and ("PRD.md" in cli.stdout or "TRD.md" in cli.stdout)


def test_scenario_06_startup_documentation_and_release_readiness_gate() -> None:
    """Scenario 6: Pre-release startup audit of PRD, TRD, packaging, Docker, CI, clients & PII."""
    prd = REPO_ROOT / "docs" / "PRD.md"
    trd = REPO_ROOT / "docs" / "TRD.md"
    assert prd.is_file() and trd.is_file()
    prd_text = prd.read_text(encoding="utf-8")
    trd_text = trd.read_text(encoding="utf-8")
    assert len(prd_text) >= 4000 and len(trd_text) >= 5000
    assert "DPDP" in prd_text.upper() and "RRF" in trd_text.upper()

    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "docs/PRD.md" in readme and "docs/TRD.md" in readme

    # Packaging + Docker + CI
    pyp = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    deps_blob = json.dumps(pyp).lower()
    assert "pytest-asyncio" in deps_blob and "reportlab" in deps_blob
    assert "python:3.12-slim" in (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "healthcheck:" in (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    ci = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "uv pip install pytest-asyncio reportlab" not in ci

    # Clients & PII hygiene
    dash_api = (REPO_ROOT / "dashboard" / "src" / "lib" / "api.ts").read_text(encoding="utf-8")
    assert "NEXT_PUBLIC_API_BASE" in dash_api and "/query/stream" in dash_api
    mob_ret = (REPO_ROOT / "mobile" / "lib" / "local" / "local_retriever.dart").read_text(
        encoding="utf-8"
    )
    assert "graph_edges" in mob_ret
    allowlist = (REPO_ROOT / "auth" / "allowlist.json").read_text(encoding="utf-8").lower()
    assert "gaikwad" not in allowlist and "1990648223" not in allowlist


def test_scenario_07_multi_format_adapter_ingestion_and_live_reindex_lifecycle(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Scenario 7: Ingest PDF + CSV + MD table -> query all 3 -> delete MD -> reindex -> verify."""
    root = create_isolated_root(tmp_path, name="sc7_multiformat", tenants=["multi_t1"])
    pdf = synthetic_corpus_factory.copy_corpus_pdf(index=6)
    csv_f = synthetic_corpus_factory.write_exam_csv()
    md_tbl = synthetic_corpus_factory.write_fee_markdown_table()

    srv = rag_server_factory(
        root=root,
        ollama_url=mock_ollama_server.base_url,
        env={"REQUIRE_API_KEY": "1", "API_KEY": VALID_ADMIN_KEY},
    )
    hdrs = {"X-API-Key": VALID_ADMIN_KEY}

    for path, ctype in (
        (pdf, "application/pdf"),
        (csv_f, "text/csv"),
        (md_tbl, "text/markdown"),
    ):
        res = upload_and_process_file(
            srv.client,
            "multi_t1",
            path.name,
            path.read_bytes(),
            content_type=ctype,
            headers=hdrs,
            poll_timeout=120.0,
        )
        assert str(res["status_response"].get("status", "")).upper() == "SUCCESS"

    tdir = root / "data" / "tenants" / "multi_t1"
    assert (tdir / "manifest.db").is_file()
    assert (tdir / "bm25.sqlite").is_file()
    assert (tdir / "tabular.duckdb").is_file()
    assert not list(tdir.rglob("*.pkl")), "Unsafe .pkl must never be created"

    # Query MD fee table before delete
    q_fee = srv.client.post_json(
        "/query",
        {"query": "What is the MECH Lab_Fee_INR in the departmental fee schedule?", "tenant_id": "multi_t1"},
        headers=hdrs,
    )
    assert q_fee.status == 200
    assert "7500" in f"{q_fee.json().get('answer', '')} {q_fee.json().get('context_used', '')}"

    # Delete MD fee table and reindex
    assert srv.client.delete(f"/documents/multi_t1/{md_tbl.name}", headers=hdrs).status in (200, 204)
    assert (
        srv.client.post_json("/documents/multi_t1/reindex", {}, headers=hdrs, timeout=120.0).status
        in (200, 202)
    )

    # CSV tabular analytics still works after reindex
    q_tab = srv.client.post_json(
        "/query",
        {"query": "How many students failed?", "tenant_id": "multi_t1"},
        headers=hdrs,
    )
    assert q_tab.status == 200 and re.search(r"\b1\b", str(q_tab.json().get("answer", "")))


def test_scenario_08_google_drive_backup_integrity_and_zero_mutation_sync_workflow(
    fake_gdrive_guard,
) -> None:
    """Scenario 8: SRE zero-mutation dry-run + live readonly Drive backup integrity check."""
    script = REPO_ROOT / "scripts" / "sync_gdrive_backup.py"
    assert script.is_file()

    # 1. Dry-run behind mutation-trapping gdrive sentinel
    fake_bin, call_log = fake_gdrive_guard(mode="stub_readonly")
    env = os.environ.copy()
    env["PATH"] = f"{fake_bin}:{env.get('PATH', '')}"
    dry = subprocess.run(
        [project_python(), str(script), "--dry-run"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    assert dry.returncode == 0, f"Dry-run failed: {dry.stdout}\n{dry.stderr}"
    if call_log.is_file():
        assert "mutate" not in call_log.read_text(encoding="utf-8").split()

    # 2. Live read-only verification of Drive folder, archives, tree, and docs/
    folder = gdrive_readonly_find_backup_folder()
    folder_id = str(folder["id"])
    gdrive_bin = shutil.which("gdrive")
    assert gdrive_bin

    ls_proc = subprocess.run(
        [gdrive_bin, "readonly", "ls", folder_id, "--max", "200", "--json"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert ls_proc.returncode == 0
    raw = json.loads(ls_proc.stdout)
    children = raw.get("files", raw) if isinstance(raw, dict) else raw
    names = {str(c.get("name", "")) for c in children if isinstance(c, dict)}
    assert any(n.endswith(".bundle") for n in names)
    assert any(n.endswith(".zip") for n in names)
    assert "docs" in names or "README.md" in names


def test_scenario_09_live_21_check_audit_engine_tamper_detection_and_scorecard_governance(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Scenario 9: Live traffic -> audit.jsonl chain -> 21-check audit & scorecard -> tamper detect."""
    root = create_isolated_root(tmp_path, name="sc9_gov", tenants=["gov_t1"])
    synthetic_corpus_factory.seed_tabular_duckdb(root / "data" / "tenants" / "gov_t1")
    policy = synthetic_corpus_factory.write_policy_md()

    srv = rag_server_factory(
        root=root,
        ollama_url=mock_ollama_server.base_url,
        env={"REQUIRE_API_KEY": "1", "API_KEY": VALID_ADMIN_KEY},
    )
    hdrs = {"X-API-Key": VALID_ADMIN_KEY}

    up = upload_and_process_file(
        srv.client, "gov_t1", policy.name, policy.read_bytes(), headers=hdrs
    )
    assert str(up["status_response"].get("status", "")).upper() == "SUCCESS"
    assert (
        srv.client.post_json(
            "/query", {"query": "Attendance rule?", "tenant_id": "gov_t1"}, headers=hdrs
        ).status
        == 200
    )

    audit_path = root / "data" / "audit.jsonl"
    entries = verify_audit_jsonl_chain(audit_path)
    assert len(entries) >= 3

    # Run live 21-check audit and validate normalized scorecard weights
    s_code, _, events = srv.client.stream_sse("GET", "/audit/stream", headers=hdrs, timeout=90.0)
    assert s_code == 200
    results = [
        e["json"] for e in events if isinstance(e["json"], dict) and e["json"].get("type") == "result"
    ]
    assert len(results) == 21

    sc = srv.client.get("/audit/scorecard", headers=hdrs).json()
    assert sc.get("total_audits") == 21
    cat_scores = sc.get("category_scores", {})
    weights = [float(v["weight"]) for v in cat_scores.values() if isinstance(v, dict) and "weight" in v]
    assert len(weights) == len(cat_scores) and abs(sum(weights) - 1.0) < 1e-6

    # Tamper audit.jsonl and verify detection
    tampered = list(entries)
    tampered[0] = dict(tampered[0])
    tampered[0]["entry_hash"] = "0" * 64
    audit_path.write_text("\n".join(json.dumps(x) for x in tampered) + "\n", encoding="utf-8")
    with pytest.raises(AssertionError):
        verify_audit_jsonl_chain(audit_path)


def test_scenario_10_demo_college_corpus_bootstrap_and_hybrid_fact_retrieval(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
) -> None:
    """Scenario 10: Bootstrap demo_college from 47-PDF corpus/out into isolated root & query via API."""
    pdfs = sorted(CORPUS_OUT_DIR.glob("*.pdf"))
    assert len(pdfs) == 47, f"Expected 47 committed PDFs in corpus/out, got {len(pdfs)}"

    script = REPO_ROOT / "scripts" / "bootstrap_demo_tenant.py"
    assert script.is_file(), "Missing scripts/bootstrap_demo_tenant.py"

    root = create_isolated_root(tmp_path, name="sc10_demo")
    env = isolated_cli_env(root, ollama_url=mock_ollama_server.base_url)

    help_p = subprocess.run(
        [project_python(), str(script), "--help"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
    )
    assert help_p.returncode == 0

    cmd = [project_python(), str(script)]
    if "--limit" in help_p.stdout:
        cmd.extend(["--limit", "3"])
    boot = subprocess.run(
        cmd,
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        env=env,
        timeout=240,
    )
    assert boot.returncode == 0, f"Bootstrap failed:\n{boot.stdout}\n{boot.stderr}"

    demo_dir = root / "data" / "tenants" / "demo_college"
    assert (demo_dir / "manifest.db").is_file()
    assert (demo_dir / "bm25.sqlite").is_file()
    assert (demo_dir / "embeddings" / "faiss.index").is_file()

    # Check canonical manifest schema in demo_college
    con = sqlite3.connect(str(demo_dir / "manifest.db"))
    try:
        cnt = con.execute("SELECT COUNT(*) FROM manifest").fetchone()[0]
    finally:
        con.close()
    assert cnt >= 1

    # Boot API against isolated bootstrapped root and run hybrid query
    srv = rag_server_factory(root=root, ollama_url=mock_ollama_server.base_url)
    tenants = srv.client.get("/tenants").json().get("tenants", [])
    assert any(t["id"] == "demo_college" for t in tenants)

    docs = srv.client.get("/documents", query={"tenant_id": "demo_college"}).json()
    assert docs.get("total", 0) >= 1

    q_resp = srv.client.post_json(
        "/query",
        {
            "query": "What is the academic calendar or institute name for KRIET?",
            "tenant_id": "demo_college",
        },
    )
    assert q_resp.status == 200
    data = q_resp.json()
    assert data.get("answer") and len(str(data["answer"]).strip()) > 10
    assert isinstance(data.get("metadata", {}).get("sources"), list)
    assert len(data["metadata"]["sources"]) >= 1
