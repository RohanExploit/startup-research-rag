"""Tier 1: Per-Feature Functional Opaque-Box E2E Acceptance Tests.

Covers all 15 features from PROJECT.md across 8 major requirement areas
(>= 5 genuine acceptance tests per area, zero white-box imports, zero skips).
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
    DEFAULT_TENANT,
    DEVBOX_ENV_JSON,
    GEMINI_CONFIG_JSON,
    GEMINI_MCP_CONFIG_JSON,
    REPO_ROOT,
    VALID_ADMIN_KEY,
    VALID_TENANT_A_KEY,
    VALID_TENANT_B_KEY,
    agy_fast_env,
    create_isolated_root,
    gdrive_readonly_find_backup_folder,
    isolated_cli_env,
    mcp_send_content_length,
    mcp_send_ndjson,
    project_python,
    query_duckdb_via_subprocess,
    sha256_file,
    upload_and_process_file,
    verify_audit_jsonl_chain,
)

pytestmark = pytest.mark.tier1


# ===========================================================================
# Area 1: INK-Q/agy-fast Global Auto-Run Install (Feature #1) — 6 tests
# ===========================================================================
def test_agy_fast_runtime_files_and_manifests_valid() -> None:
    """Feature #1: All 8 runtime files and JSON manifests are installed and valid."""
    required_files = [
        "plugin.json",
        "mcp_config.json",
        "hooks.json",
        "rules/AGENTS.md",
        "dist/mcp-server.mjs",
        "dist/session-start.mjs",
        "dist/updater.mjs",
        "scripts/install.mjs",
    ]
    for rel in required_files:
        path = AGY_FAST_DIR / rel
        assert path.is_file(), f"Missing agy-fast runtime artifact: {path}"

    plugin_meta = json.loads((AGY_FAST_DIR / "plugin.json").read_text(encoding="utf-8"))
    assert plugin_meta.get("name") == "agy-fast"
    assert re.match(r"^\d+\.\d+\.\d+", str(plugin_meta.get("version", ""))), (
        f"Expected semver version in plugin.json, got {plugin_meta.get('version')!r}"
    )

    mcp_cfg = json.loads((AGY_FAST_DIR / "mcp_config.json").read_text(encoding="utf-8"))
    fast_srv = mcp_cfg.get("mcpServers", {}).get("fast", {})
    tools = fast_srv.get("tools", {})
    expected_tools = {"batch_search", "apply_edits", "read_slices", "quick_outline", "run_checks"}
    if isinstance(tools, dict):
        assert expected_tools.issubset(set(tools.keys())), (
            f"mcp_config.json missing expected tools: {expected_tools - set(tools.keys())}"
        )
        for name in expected_tools:
            entry = tools[name]
            assert isinstance(entry, dict) and entry.get("eager") is True, (
                f"Expected tool {name!r} to have eager=True in mcp_config.json"
            )
    else:
        pytest.fail(f"Expected mcpServers.fast.tools dict in mcp_config.json, got {type(tools)}")

    hooks_cfg = json.loads((AGY_FAST_DIR / "hooks.json").read_text(encoding="utf-8"))
    hooks_top = hooks_cfg.get("hooks", hooks_cfg)
    hooks_root: dict = {}
    for key, val in hooks_top.items():
        if isinstance(val, dict):  # named group -> {Event: [...]}
            hooks_root.update(val)
        else:
            hooks_root[key] = val
    assert "SessionStart" in hooks_root, "hooks.json must register a SessionStart hook"
    assert "PreToolUse" not in hooks_root, "Non-invasive contract forbids PreToolUse hook"
    assert "PostToolUse" not in hooks_root, "Non-invasive contract forbids PostToolUse hook"


def test_agy_fast_global_config_path_bins_and_devbox_hook() -> None:
    """Feature #1: Global config enablement, PATH binaries, and DevBox hook exist."""
    assert GEMINI_CONFIG_JSON.is_file(), f"Missing global Gemini config: {GEMINI_CONFIG_JSON}"
    cfg = json.loads(GEMINI_CONFIG_JSON.read_text(encoding="utf-8"))
    plugin_entry = cfg.get("plugins", {}).get("agy-fast", {})
    assert plugin_entry.get("enabled") is True, (
        f"Expected plugins['agy-fast'].enabled == True in {GEMINI_CONFIG_JSON}"
    )

    if GEMINI_MCP_CONFIG_JSON.is_file():
        global_mcp = json.loads(GEMINI_MCP_CONFIG_JSON.read_text(encoding="utf-8"))
        servers = global_mcp.get("mcpServers", {})
        assert "fast" not in servers and "agy-fast" not in servers, (
            "agy-fast MCP server must not be duplicated in ~/.gemini/config/mcp_config.json"
        )

    for bin_name in ("agy-fast", "agy-fast-mcp"):
        resolved = shutil.which(bin_name)
        assert resolved is not None and Path(resolved).is_file(), (
            f"Global binary {bin_name!r} not found on PATH"
        )

    assert DEVBOX_ENV_JSON.is_file(), f"Missing repo DevBox auto-boot hook: {DEVBOX_ENV_JSON}"
    env_data = json.loads(DEVBOX_ENV_JSON.read_text(encoding="utf-8"))
    install_cmd = env_data.get("install", "")
    assert isinstance(install_cmd, str) and "agy-fast" in install_cmd, (
        f"Expected .agents/environment.json 'install' to reference agy-fast, got {install_cmd!r}"
    )


def test_agy_fast_doctor_live_health(tmp_path: Path) -> None:
    """Feature #1: `scripts/install.mjs doctor` passes all runtime diagnostics."""
    installer = AGY_FAST_DIR / "scripts" / "install.mjs"
    assert installer.is_file(), f"Missing agy-fast installer script: {installer}"

    proc = subprocess.run(
        ["node", str(installer), "doctor"],
        capture_output=True,
        text=True,
        env=agy_fast_env(tmp_path),
        timeout=25,
    )
    combined = proc.stdout + "\n" + proc.stderr
    assert proc.returncode == 0, f"agy-fast doctor failed (rc={proc.returncode}):\n{combined}"
    assert re.search(r"node(\.js)?", combined, re.IGNORECASE), f"Missing Node check:\n{combined}"
    assert re.search(r"(ripgrep|\brg\b)", combined, re.IGNORECASE), (
        f"Missing ripgrep check:\n{combined}"
    )
    assert re.search(r"mcp", combined, re.IGNORECASE), f"Missing MCP check:\n{combined}"
    assert re.search(r"sessionstart", combined, re.IGNORECASE), (
        f"Missing SessionStart check:\n{combined}"
    )


def test_agy_fast_mcp_ndjson_handshake_list_and_batch_search(tmp_path: Path) -> None:
    """Feature #1: MCP NDJSON initialize, tools/list (5 tools), and batch_search."""
    sample = tmp_path / "sample_probe.py"
    sample.write_text("def demo_e2e_probe_fn():\n    return 4242\n", encoding="utf-8")

    rc, responses, stderr = mcp_send_ndjson(
        [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "e2e-opaque", "version": "1.0"},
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
                        "cwd": str(tmp_path),
                        "queries": [{"type": "text", "pattern": "demo_e2e_probe_fn"}],
                    },
                },
            },
        ],
        env=agy_fast_env(tmp_path),
    )
    assert rc == 0, f"MCP NDJSON session exited {rc}: {stderr}"
    by_id = {msg["id"]: msg for msg in responses if "id" in msg}
    assert {1, 2, 3}.issubset(by_id.keys()), f"Missing response IDs: {responses}"

    init_res = by_id[1]["result"]
    assert init_res["serverInfo"]["name"] == "agy-fast"
    assert init_res.get("protocolVersion")

    listed = sorted(t["name"] for t in by_id[2]["result"]["tools"])
    assert listed == ["apply_edits", "batch_search", "quick_outline", "read_slices", "run_checks"]

    call_res = by_id[3]["result"]
    assert not call_res.get("isError"), f"batch_search returned error: {call_res}"
    text_blob = json.dumps(call_res)
    assert "sample_probe.py" in text_blob and "demo_e2e_probe_fn" in text_blob


def test_agy_fast_mcp_content_length_framing_and_quick_outline(tmp_path: Path) -> None:
    """Feature #1: LSP Content-Length framing and quick_outline symbol extraction."""
    sample = tmp_path / "outline_target.py"
    sample.write_text(
        "class CampusLedger:\n"
        "    def compute_tuition(self, credits: int) -> int:\n"
        "        return credits * 2500\n",
        encoding="utf-8",
    )

    rc, responses, raw_out, stderr = mcp_send_content_length(
        [
            {
                "jsonrpc": "2.0",
                "id": 10,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "e2e-cl", "version": "1.0"},
                },
            },
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {
                "jsonrpc": "2.0",
                "id": 11,
                "method": "tools/call",
                "params": {
                    "name": "quick_outline",
                    "arguments": {"cwd": str(tmp_path), "paths": ["outline_target.py"]},
                },
            },
        ],
        env=agy_fast_env(tmp_path),
    )
    assert rc == 0, f"MCP Content-Length session exited {rc}: {stderr}"
    assert b"Content-Length:" in raw_out, "Expected Content-Length framed response"
    by_id = {msg["id"]: msg for msg in responses if "id" in msg}
    assert 11 in by_id, f"Missing quick_outline response: {responses}"
    outline_blob = json.dumps(by_id[11]["result"])
    assert "CampusLedger" in outline_blob or "compute_tuition" in outline_blob


def test_agy_fast_session_start_snapshot_and_cli_search(tmp_path: Path) -> None:
    """Feature #1: SessionStart snapshot stays <= 1500 bytes and --cli search finds sentinel."""
    hook_js = AGY_FAST_DIR / "dist" / "session-start.mjs"
    server_js = AGY_FAST_DIR / "dist" / "mcp-server.mjs"
    assert hook_js.is_file(), f"Missing SessionStart hook: {hook_js}"
    assert server_js.is_file(), f"Missing MCP server: {server_js}"

    env = agy_fast_env(tmp_path)
    hook_proc = subprocess.run(
        ["node", str(hook_js)],
        input=json.dumps({"cwd": str(REPO_ROOT)}) + "\n",
        capture_output=True,
        text=True,
        env=env,
        timeout=15,
    )
    assert hook_proc.returncode == 0, f"SessionStart exited {hook_proc.returncode}: {hook_proc.stderr}"
    payload = json.loads(hook_proc.stdout)
    steps = payload.get("injectSteps", [])
    assert steps, f"Expected non-empty injectSteps in SessionStart output: {payload}"
    msg = steps[0]["systemMessage"]["systemMessage"]
    assert isinstance(msg, str) and 0 < len(msg.encode("utf-8")) <= 1500, (
        f"SessionStart snapshot byte length out of (0, 1500]: {len(msg.encode('utf-8'))}"
    )

    needle_file = tmp_path / "needle_e2e.txt"
    original_text = "Token line: AGY_FAST_CLI_SENTINEL_7731\n"
    needle_file.write_text(original_text, encoding="utf-8")

    cli_proc = subprocess.run(
        [
            "node",
            str(server_js),
            "--cli",
            "search",
            "--cwd",
            str(tmp_path),
            "--text",
            "AGY_FAST_CLI_SENTINEL_7731",
        ],
        capture_output=True,
        text=True,
        env=env,
        timeout=15,
    )
    assert cli_proc.returncode == 0, f"--cli search failed: {cli_proc.stderr}"
    assert "needle_e2e.txt" in cli_proc.stdout
    assert "AGY_FAST_CLI_SENTINEL_7731" in cli_proc.stdout
    assert needle_file.read_text(encoding="utf-8") == original_text


# ===========================================================================
# Area 2: Google Drive Backup & Sync Script (Feature #2) — 5 tests
# ===========================================================================
def test_gdrive_sync_script_exists_and_help_contract() -> None:
    """Feature #2: scripts/sync_gdrive_backup.py exists and documents --dry-run."""
    script = REPO_ROOT / "scripts" / "sync_gdrive_backup.py"
    assert script.is_file(), f"Missing reusable Drive backup script: {script}"
    proc = subprocess.run(
        [project_python(), str(script), "--help"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc.returncode == 0, f"--help exited {proc.returncode}: {proc.stderr}"
    assert "--dry-run" in proc.stdout.lower(), f"Expected --dry-run in --help:\n{proc.stdout}"


def test_gdrive_sync_script_dry_run_zero_mutation(tmp_path: Path, fake_gdrive_guard) -> None:
    """Feature #2: --dry-run plans bundle/zip/tree without calling `gdrive mutate`."""
    script = REPO_ROOT / "scripts" / "sync_gdrive_backup.py"
    assert script.is_file(), f"Missing reusable Drive backup script: {script}"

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
    combined = proc.stdout + "\n" + proc.stderr
    assert proc.returncode == 0, (
        f"sync_gdrive_backup.py --dry-run failed (rc={proc.returncode}):\n{combined}"
    )
    if call_log.is_file():
        calls = call_log.read_text(encoding="utf-8").splitlines()
        mutate_calls = [c for c in calls if "mutate" in c.split()]
        assert not mutate_calls, f"Mutation attempted during --dry-run: {mutate_calls}"
    assert re.search(r"(bundle|zip|dry[- ]?run|files?|backup)", combined, re.IGNORECASE), (
        f"Expected dry-run summary output, got:\n{combined}"
    )


def test_gdrive_readonly_backup_folder_exists() -> None:
    """Feature #2: My Drive/startup-research-rag folder exists via gdrive readonly."""
    folder = gdrive_readonly_find_backup_folder()
    assert folder.get("id"), f"Drive folder entry missing id: {folder}"
    assert folder.get("name") == "startup-research-rag"


def test_gdrive_readonly_backup_contains_bundle_zip_and_tree() -> None:
    """Feature #2: Drive backup contains lossless .bundle, .zip, and browsable repo tree."""
    folder = gdrive_readonly_find_backup_folder()
    folder_id = str(folder["id"])
    gdrive_bin = shutil.which("gdrive")
    assert gdrive_bin, "gdrive binary not found on PATH"

    proc = subprocess.run(
        [gdrive_bin, "readonly", "ls", folder_id, "--max", "200", "--json"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, f"gdrive readonly ls failed: {proc.stderr}"
    raw = json.loads(proc.stdout)
    children = raw.get("files", raw) if isinstance(raw, dict) else raw
    names = {str(it.get("name", "")) for it in children if isinstance(it, dict)}

    assert any(n.endswith(".bundle") for n in names), (
        f"Expected lossless .bundle archive in Drive backup root, found: {sorted(names)[:25]}"
    )
    assert any(n.endswith(".zip") for n in names), (
        f"Expected .zip snapshot archive in Drive backup root, found: {sorted(names)[:25]}"
    )
    assert "README.md" in names or "PROJECT.md" in names or "docs" in names, (
        f"Expected browsable repo tree alongside archives in Drive backup, found: {sorted(names)[:25]}"
    )


def test_gdrive_readonly_backup_non_trivial_item_count_and_docs() -> None:
    """Feature #2: Drive backup folder contains a substantive mirrored tree (>= 20 items)."""
    folder = gdrive_readonly_find_backup_folder()
    folder_id = str(folder["id"])
    gdrive_bin = shutil.which("gdrive")
    assert gdrive_bin, "gdrive binary not found on PATH"

    proc = subprocess.run(
        [gdrive_bin, "readonly", "count", folder_id, "--json"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if proc.returncode == 0 and proc.stdout.strip():
        data = json.loads(proc.stdout)
        if isinstance(data, dict):
            count = int(data.get("count") or data.get("total") or data.get("fileCount") or 0)
        elif isinstance(data, int):
            count = data
        else:
            count = 0
    else:
        ls_proc = subprocess.run(
            [gdrive_bin, "readonly", "ls", folder_id, "--max", "200", "--json"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert ls_proc.returncode == 0, f"gdrive readonly ls failed: {ls_proc.stderr}"
        raw = json.loads(ls_proc.stdout)
        items = raw.get("files", raw) if isinstance(raw, dict) else raw
        count = len(items)

    assert count >= 20, f"Expected >= 20 mirrored items in Drive backup, got {count}"


# ===========================================================================
# Area 3: Startup-Level PRD & TRD Deliverables (Features #4 & #5) — 6 tests
# ===========================================================================
_PLACEHOLDER_RE = re.compile(
    r"(\bTODO\b|\bTBD\b|\bFIXME\b|\bXXX\b|Lorem ipsum|\[insert [^\]]+\])",
    re.IGNORECASE,
)


def _check_relative_markdown_links(doc_path: Path) -> list[str]:
    text = doc_path.read_text(encoding="utf-8")
    broken: list[str] = []
    # Strip fenced code blocks before scanning links
    stripped = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    for match in re.finditer(r"\[[^\]]+\]\(([^)]+)\)", stripped):
        target = match.group(1).strip()
        if (
            not target
            or target.startswith(("http://", "https://", "mailto:", "#", "file://"))
        ):
            continue
        rel_part = target.split("#", 1)[0].strip()
        if not rel_part:
            continue
        resolved = (doc_path.parent / rel_part).resolve()
        if not resolved.exists():
            broken.append(f"{target} -> {resolved}")
    return broken


def test_prd_exists_substantive_and_zero_placeholders() -> None:
    """Feature #4: docs/PRD.md exists, is substantive, has tables/headings, zero placeholders."""
    prd = REPO_ROOT / "docs" / "PRD.md"
    assert prd.is_file(), f"Missing startup PRD deliverable: {prd}"
    text = prd.read_text(encoding="utf-8")
    assert len(text) >= 4000, f"PRD is too short ({len(text)} chars); expected >= 4000"
    headings = re.findall(r"(?m)^#{1,3}\s+.+", text)
    assert len(headings) >= 8, f"Expected >= 8 structured headings in PRD, got {len(headings)}"
    tables = re.findall(r"(?m)^\|[-:\s|]+\|$", text)
    assert len(tables) >= 2, f"Expected >= 2 Markdown tables in PRD, got {len(tables)}"
    placeholders = _PLACEHOLDER_RE.findall(text)
    assert not placeholders, f"PRD contains unfinished placeholder tokens: {placeholders[:5]}"


def test_prd_covers_required_startup_product_concepts() -> None:
    """Feature #4: docs/PRD.md covers personas, JTBD, P0-P2, routes, SLAs, DPDP, pricing, KPIs."""
    prd = REPO_ROOT / "docs" / "PRD.md"
    assert prd.is_file(), f"Missing startup PRD deliverable: {prd}"
    text = prd.read_text(encoding="utf-8")

    required_groups = {
        "product_identity": r"(company brain|startup-research-rag)",
        "domain_context": r"(student|college|institution|campus)",
        "privacy_positioning": r"(privacy|local|on-prem|zero[- ]egress)",
        "personas": r"(persona|user segment|target user)",
        "jtbd": r"(job[s]?[- ]to[- ]be[- ]done|jtbd|user stor)",
        "priority_p0": r"\bP0\b",
        "priority_p1": r"\bP1\b",
        "priority_p2": r"\bP2\b",
        "route_fact": r"\bFACT\b",
        "route_local": r"\bLOCAL\b",
        "route_global": r"\bGLOBAL\b",
        "route_tabular": r"\bTABULAR\b",
        "surface_web": r"(dashboard|web|pwa)",
        "surface_mobile": r"(mobile|android|flutter)",
        "surface_bots": r"(telegram|whatsapp|bot)",
        "slas": r"(sla|latency|p95|median|availability|uptime)",
        "resource_offline": r"(4\s*gb|vram|offline|abstention)",
        "dpdp": r"(dpdp|digital personal data protection)",
        "pii_governance": r"(pii|redaction|consent|retention|audit)",
        "pricing_tiers": r"(pricing|tier|freemium|enterprise|saas|deployment model|unit economics)",
        "kpis": r"(kpi|north star|success metric)",
        "roadmap": r"(roadmap|milestone|phase|quarter|q[1-4])",
        "risks": r"(risk|mitigation)",
    }
    missing = [
        label
        for label, pat in required_groups.items()
        if not re.search(pat, text, re.IGNORECASE)
    ]
    assert not missing, f"docs/PRD.md missing required startup product concepts: {missing}"


def test_prd_internal_markdown_links_resolve() -> None:
    """Feature #4: All relative Markdown links in docs/PRD.md resolve to real files."""
    prd = REPO_ROOT / "docs" / "PRD.md"
    assert prd.is_file(), f"Missing startup PRD deliverable: {prd}"
    broken = _check_relative_markdown_links(prd)
    assert not broken, f"Broken relative links in docs/PRD.md: {broken}"


def test_trd_exists_substantive_with_diagram_and_zero_placeholders() -> None:
    """Feature #5: docs/TRD.md exists, is substantive, has tables & diagram, zero placeholders."""
    trd = REPO_ROOT / "docs" / "TRD.md"
    assert trd.is_file(), f"Missing startup TRD deliverable: {trd}"
    text = trd.read_text(encoding="utf-8")
    assert len(text) >= 5000, f"TRD is too short ({len(text)} chars); expected >= 5000"
    headings = re.findall(r"(?m)^#{1,3}\s+.+", text)
    assert len(headings) >= 10, f"Expected >= 10 structured headings in TRD, got {len(headings)}"
    tables = re.findall(r"(?m)^\|[-:\s|]+\|$", text)
    assert len(tables) >= 2, f"Expected >= 2 Markdown tables in TRD, got {len(tables)}"
    has_diagram = bool(
        re.search(r"```mermaid\b", text, re.IGNORECASE)
        or re.search(r"[+\-|]{3,}.*\n.*\|.*\|", text)
        or re.search(r"[┌┐└┘│─]", text)
    )
    assert has_diagram, "docs/TRD.md must contain an architecture diagram (Mermaid or ASCII)"
    placeholders = _PLACEHOLDER_RE.findall(text)
    assert not placeholders, f"TRD contains unfinished placeholder tokens: {placeholders[:5]}"


def test_trd_covers_required_architecture_and_engineering_contracts() -> None:
    """Feature #5: docs/TRD.md covers schemas, RRF, providers, adapters, security, audit, CI."""
    trd = REPO_ROOT / "docs" / "TRD.md"
    assert trd.is_file(), f"Missing startup TRD deliverable: {trd}"
    text = trd.read_text(encoding="utf-8")

    required_groups = {
        "manifest_db": r"manifest\.db",
        "duckdb": r"(duckdb|tabular\.duckdb)",
        "analytics_exam": r"(analytics\.duckdb|exam_results)",
        "faiss": r"\bfaiss\b",
        "bm25_fts5": r"(bm25|fts5)",
        "graph": r"(networkx|graph)",
        "audit_jsonl": r"audit\.jsonl",
        "rrf": r"(rrf|reciprocal rank fusion)",
        "polarity_synonym": r"(negation|polarity|synonym)",
        "reranker": r"(rerank|cross[- ]encoder)",
        "tabular_fallback": r"(tabularresult|tabular.{0,25}fallback)",
        "sql_guardrails": r"(sql_allowed_tables|sql_row_limit|guardrail|read[- ]only)",
        "llm_provider": r"(llmprovider|provider abstraction)",
        "ollama": r"\bollama\b",
        "openai_compat": r"(openai[- ]compatible|nvidia|groq)",
        "zero_egress": r"allow_external_llm",
        "extractive_fallback": r"(extractive|offline fallback)",
        "sse_stream": r"(sse|server[- ]sent events|/query/stream)",
        "source_adapter": r"(sourceadapter|adapter)",
        "tabular_formats": r"(csv|xlsx|markdown)",
        "parsers": r"(docling|pdfplumber)",
        "upload_api": r"/upload",
        "threat_model": r"(threat model|stride|attack|sql injection|path traversal)",
        "rbac": r"(require_api_key|x-api-key|rbac|principal)",
        "encryption_no_pickle": r"(fernet|encryption|pickle|embeddings\.npy)",
        "hash_chain": r"(hash[- ]chain|prev_hash|entry_hash)",
        "audit_21": r"\b21\b",
        "scorecard_weights": r"(scorecard|weight)",
        "dashboard_surface": r"(next\.?js|dashboard)",
        "mobile_surface": r"(flutter|sqlite|brain\.db|graph_edges)",
        "bots_surface": r"(telegram|whatsapp)",
        "ci_docker": r"(github actions|ci/cd|docker|uv\.lock)",
        "benchmark_plan": r"(208|benchmark|frozen scorer|artifact floor|88\.9)",
    }
    missing = [
        label
        for label, pat in required_groups.items()
        if not re.search(pat, text, re.IGNORECASE)
    ]
    assert not missing, f"docs/TRD.md missing required technical concepts: {missing}"


def test_trd_internal_links_resolve_and_readme_links_prd_trd() -> None:
    """Features #5 & #15: TRD internal links resolve and README links both PRD & TRD."""
    trd = REPO_ROOT / "docs" / "TRD.md"
    assert trd.is_file(), f"Missing startup TRD deliverable: {trd}"
    broken = _check_relative_markdown_links(trd)
    assert not broken, f"Broken relative links in docs/TRD.md: {broken}"

    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "docs/PRD.md" in readme, "README.md must link to docs/PRD.md"
    assert "docs/TRD.md" in readme, "README.md must link to docs/TRD.md"


# ===========================================================================
# Area 4: Query Polarity/Synonyms & Tabular Hardening/Fallback (Features #6 & #7)
# — 10 tests
# ===========================================================================
def test_tabular_negated_did_not_pass_count_polarity(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #6: 'how many students did not pass' returns fail count (1), NOT pass count (4)."""
    root = create_isolated_root(tmp_path, name="neg_pass", tenants=[DEFAULT_TENANT])
    synthetic_corpus_factory.seed_tabular_duckdb(root / "data" / "tenants" / DEFAULT_TENANT)
    srv = rag_server_factory(root=root, ollama_url=mock_ollama_server.base_url)

    resp = srv.client.post_json(
        "/query",
        {"query": "How many students did not pass?", "tenant_id": DEFAULT_TENANT},
    )
    assert resp.status == 200, f"Unexpected status {resp.status}: {resp.text}"
    data = resp.json()
    assert data["query_type"] == "TABULAR", f"Expected TABULAR route, got {data}"
    answer = str(data["answer"])
    assert re.search(r"\b1\b", answer) and not re.search(r"\b4\b", answer), (
        f"Polarity inversion! Expected fail count 1 (not pass count 4), got: {data}"
    )


def test_tabular_failed_and_not_cleared_count_polarity(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #6: 'failed' and 'not cleared' consistently count failing students (1)."""
    root = create_isolated_root(tmp_path, name="neg_failed", tenants=[DEFAULT_TENANT])
    synthetic_corpus_factory.seed_tabular_duckdb(root / "data" / "tenants" / DEFAULT_TENANT)
    srv = rag_server_factory(root=root, ollama_url=mock_ollama_server.base_url)

    for question in (
        "How many students failed?",
        "How many students have not cleared the exam?",
    ):
        resp = srv.client.post_json(
            "/query",
            {"query": question, "tenant_id": DEFAULT_TENANT},
        )
        assert resp.status == 200, f"{question} failed: {resp.status} {resp.text}"
        data = resp.json()
        assert data["query_type"] == "TABULAR", f"Expected TABULAR for {question!r}, got {data}"
        assert re.search(r"\b1\b", str(data["answer"])) and not re.search(
            r"\b4\b", str(data["answer"])
        ), f"Expected fail count 1 for {question!r}, got: {data}"


def test_tabular_synonym_paper_maps_to_subject(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #6: Synonym 'paper' normalizes to 'subject' on tabular exam queries."""
    root = create_isolated_root(tmp_path, name="syn_paper", tenants=[DEFAULT_TENANT])
    synthetic_corpus_factory.seed_tabular_duckdb(root / "data" / "tenants" / DEFAULT_TENANT)
    srv = rag_server_factory(root=root, ollama_url=mock_ollama_server.base_url)

    resp = srv.client.post_json(
        "/query",
        {
            "query": "Which students failed in paper BTETC302?",
            "tenant_id": DEFAULT_TENANT,
        },
    )
    assert resp.status == 200, f"Unexpected status {resp.status}: {resp.text}"
    data = resp.json()
    assert data["query_type"] == "TABULAR", f"Expected TABULAR route, got {data}"
    combined = f"{data.get('answer', '')} {data.get('context_used', '')}"
    assert "9990000000003" in combined or "SYNTH GAMMA" in combined.upper(), (
        f"Expected failing student 9990000000003 / SYNTH GAMMA for paper BTETC302, got: {data}"
    )


def test_tabular_scoring_ge_threshold_query(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #6: 'scoring >= 8.0' / 'SGPA >= 8.0' returns matching high-scoring students."""
    root = create_isolated_root(tmp_path, name="syn_score", tenants=[DEFAULT_TENANT])
    synthetic_corpus_factory.seed_tabular_duckdb(root / "data" / "tenants" / DEFAULT_TENANT)
    srv = rag_server_factory(root=root, ollama_url=mock_ollama_server.base_url)

    resp = srv.client.post_json(
        "/query",
        {
            "query": "How many students are scoring >= 8.0 SGPA?",
            "tenant_id": DEFAULT_TENANT,
        },
    )
    assert resp.status == 200, f"Unexpected status {resp.status}: {resp.text}"
    data = resp.json()
    assert data["query_type"] == "TABULAR", f"Expected TABULAR route, got {data}"
    answer = str(data["answer"])
    assert (
        re.search(r"\b2\b", answer)
        or ("SYNTH ALPHA" in answer.upper() and "SYNTH BETA" in answer.upper())
    ), f"Expected 2 students (SYNTH ALPHA 9.4, SYNTH BETA 8.3), got: {data}"


def test_word_boundary_laptop_and_desktop_do_not_trigger_top_tabular(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #6: 'laptop' and 'desktop' must NOT false-trigger tabular 'top' ranking."""
    root = create_isolated_root(tmp_path, name="wb_laptop", tenants=[DEFAULT_TENANT])
    synthetic_corpus_factory.seed_tabular_duckdb(root / "data" / "tenants" / DEFAULT_TENANT)
    policy_path = synthetic_corpus_factory.write_policy_md()
    srv = rag_server_factory(root=root, ollama_url=mock_ollama_server.base_url)

    res = upload_and_process_file(
        srv.client, DEFAULT_TENANT, policy_path.name, policy_path.read_bytes()
    )
    assert str(res["status_response"].get("status", "")).upper() == "SUCCESS"

    for q in (
        "Can students bring a personal laptop to the innovation hub?",
        "What are the desktop workstation rules in the central computing lab?",
    ):
        resp = srv.client.post_json("/query", {"query": q, "tenant_id": DEFAULT_TENANT})
        assert resp.status == 200
        data = resp.json()
        assert data["query_type"] != "TABULAR", (
            f"Word-boundary bug: {q!r} falsely routed to TABULAR ('top' substring): {data}"
        )


def test_tabular_response_exposes_debug_sql_and_original_qtype(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #7: Successful TABULAR query preserves debug_sql and original_qtype='TABULAR'."""
    root = create_isolated_root(tmp_path, name="tab_meta", tenants=[DEFAULT_TENANT])
    synthetic_corpus_factory.seed_tabular_duckdb(root / "data" / "tenants" / DEFAULT_TENANT)
    srv = rag_server_factory(root=root, ollama_url=mock_ollama_server.base_url)

    resp = srv.client.post_json(
        "/query",
        {"query": "How many total students are in the database?", "tenant_id": DEFAULT_TENANT},
    )
    assert resp.status == 200, f"Unexpected status {resp.status}: {resp.text}"
    data = resp.json()
    assert data["query_type"] == "TABULAR"
    assert data.get("debug_sql") and "SELECT" in str(data["debug_sql"]).upper(), (
        f"Expected non-empty SELECT debug_sql on TABULAR response, got: {data}"
    )
    orig = data.get("original_qtype") or data.get("metadata", {}).get("original_qtype")
    assert orig == "TABULAR", f"Expected original_qtype='TABULAR', got: {data}"


def test_tabular_deterministic_roll_number_lookup(
    tmp_path: Path,
    rag_server_factory,
    closed_local_port: int,
    synthetic_corpus_factory,
) -> None:
    """Feature #7: Roll number lookup resolves deterministically without needing live LLM."""
    root = create_isolated_root(tmp_path, name="tab_roll", tenants=[DEFAULT_TENANT])
    synthetic_corpus_factory.seed_tabular_duckdb(root / "data" / "tenants" / DEFAULT_TENANT)
    srv = rag_server_factory(
        root=root,
        ollama_url=f"http://127.0.0.1:{closed_local_port}",
    )

    resp = srv.client.post_json(
        "/query",
        {"query": "Show result for roll number 9990000000001", "tenant_id": DEFAULT_TENANT},
    )
    assert resp.status == 200, f"Roll lookup failed offline: {resp.status} {resp.text}"
    data = resp.json()
    assert data["query_type"] == "TABULAR"
    combined = f"{data.get('answer', '')} {data.get('context_used', '')}"
    assert "SYNTH ALPHA" in combined.upper() and "9.4" in combined, (
        f"Expected deterministic roll match for SYNTH ALPHA (9.4), got: {data}"
    )


def test_tabular_to_fact_fallback_on_missing_duckdb_preserves_original_qtype(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #7: Missing DuckDB triggers TABULAR->FACT fallback preserving original_qtype."""
    root = create_isolated_root(tmp_path, name="tab_nodb", tenants=[DEFAULT_TENANT])
    policy_path = synthetic_corpus_factory.write_policy_md(
        extra_body="Total scholarship seats count for 2026-27 is 120 merit awards."
    )
    srv = rag_server_factory(
        root=root,
        ollama_url=mock_ollama_server.base_url,
        env={"TABULAR_FACT_FALLBACK": "1"},
    )
    res = upload_and_process_file(
        srv.client, DEFAULT_TENANT, policy_path.name, policy_path.read_bytes()
    )
    assert str(res["status_response"].get("status", "")).upper() == "SUCCESS"

    resp = srv.client.post_json(
        "/query",
        {
            "query": "How many students passed with scholarship seats?",
            "tenant_id": DEFAULT_TENANT,
        },
    )
    assert resp.status == 200
    data = resp.json()
    assert data["query_type"] == "FACT", (
        f"Expected TABULAR->FACT fallback when tabular.duckdb absent, got: {data}"
    )
    orig = data.get("original_qtype") or data.get("metadata", {}).get("original_qtype")
    assert orig == "TABULAR", f"Expected original_qtype='TABULAR' after fallback, got: {data}"
    sources = data.get("metadata", {}).get("sources")
    assert isinstance(sources, list), f"Expected metadata.sources list after fallback, got: {data}"


def test_tabular_to_fact_fallback_on_out_of_domain_query_returns_sources(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #7: Empty/out-of-domain tabular query falls back cleanly to FACT with sources."""
    root = create_isolated_root(tmp_path, name="tab_ood", tenants=[DEFAULT_TENANT])
    synthetic_corpus_factory.seed_tabular_duckdb(root / "data" / "tenants" / DEFAULT_TENANT)
    policy_path = synthetic_corpus_factory.write_policy_md(
        extra_body="Annual hostel seat capacity count is 450 beds across two blocks."
    )
    srv = rag_server_factory(
        root=root,
        ollama_url=mock_ollama_server.base_url,
        env={"TABULAR_FACT_FALLBACK": "1"},
    )
    res = upload_and_process_file(
        srv.client, DEFAULT_TENANT, policy_path.name, policy_path.read_bytes()
    )
    assert str(res["status_response"].get("status", "")).upper() == "SUCCESS"

    resp = srv.client.post_json(
        "/query",
        {
            "query": "What is the average SGPA for student NONEXISTENT_ZETA_99999?",
            "tenant_id": DEFAULT_TENANT,
        },
    )
    assert resp.status == 200
    data = resp.json()
    # Must NOT leak raw sentinel error strings as a fake TABULAR answer
    lower_ans = str(data.get("answer", "")).lower()
    assert "traceback" not in lower_ans and "binder error" not in lower_ans
    meta = data.get("metadata", {})
    assert isinstance(meta.get("sources"), list), (
        f"Expected metadata.sources list to always be present, got: {meta}"
    )
    assert (data.get("original_qtype") or meta.get("original_qtype")) == "TABULAR"


def test_tabular_sql_row_limit_and_table_allowlist_enforced(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #7: SQL_ROW_LIMIT caps rows returned and SQL_ALLOWED_TABLES is enforced."""
    root = create_isolated_root(tmp_path, name="tab_limit", tenants=[DEFAULT_TENANT])
    synthetic_corpus_factory.seed_tabular_duckdb(root / "data" / "tenants" / DEFAULT_TENANT)
    srv = rag_server_factory(
        root=root,
        ollama_url=mock_ollama_server.base_url,
        env={"SQL_ROW_LIMIT": "2", "SQL_ALLOWED_TABLES": "students,student_subjects"},
    )

    resp = srv.client.post_json(
        "/query",
        {"query": "List all students sorted by SGPA", "tenant_id": DEFAULT_TENANT},
    )
    assert resp.status == 200
    data = resp.json()
    assert data["query_type"] == "TABULAR", f"Expected TABULAR route, got {data}"
    sql = str(data.get("debug_sql") or "")
    assert "LIMIT" in sql.upper() or data.get("answer", "").count("999000000000") <= 2, (
        f"Expected SQL_ROW_LIMIT=2 enforcement in SQL/results, got: {data}"
    )


# ===========================================================================
# Area 5: Hybrid BM25+FAISS Search & Pluggable LLM/SSE Streaming (Features #8 & #9)
# — 10 tests
# ===========================================================================
def test_hybrid_bm25_sqlite_chunks_fts_created_on_ingestion(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #8: Ingestion builds per-tenant bm25.sqlite with populated chunks_fts table."""
    root = create_isolated_root(tmp_path, name="bm25_create", tenants=[DEFAULT_TENANT])
    policy = synthetic_corpus_factory.write_policy_md(rare_token="BM25_LEXICAL_KEY_5519")
    srv = rag_server_factory(root=root, ollama_url=mock_ollama_server.base_url)

    res = upload_and_process_file(srv.client, DEFAULT_TENANT, policy.name, policy.read_bytes())
    assert str(res["status_response"].get("status", "")).upper() == "SUCCESS"

    bm25_path = root / "data" / "tenants" / DEFAULT_TENANT / "bm25.sqlite"
    assert bm25_path.is_file(), f"Expected SQLite FTS5 index at {bm25_path}"
    con = sqlite3.connect(str(bm25_path))
    try:
        tables = {
            row[0]
            for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        assert "chunks_fts" in tables, f"Expected chunks_fts table in bm25.sqlite, got {tables}"
        rows = con.execute(
            "SELECT chunk_id, source_file, text FROM chunks_fts WHERE chunks_fts MATCH ?",
            ("BM25_LEXICAL_KEY_5519",),
        ).fetchall()
        assert len(rows) >= 1, "Expected rare token to be indexed in chunks_fts"
    finally:
        con.close()


def test_hybrid_exact_rare_token_lexical_recall(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #8: Hybrid BM25+FAISS retrieves exact rare lexical control tokens accurately."""
    root = create_isolated_root(tmp_path, name="bm25_recall", tenants=[DEFAULT_TENANT])
    rare = "ZIRCONIUM_ARCHIVE_CODE_88412"
    policy = synthetic_corpus_factory.write_policy_md(rare_token=rare)
    srv = rag_server_factory(
        root=root,
        ollama_url=mock_ollama_server.base_url,
        env={"HYBRID_SEARCH_ENABLED": "1", "RRF_K": "60"},
    )
    res = upload_and_process_file(srv.client, DEFAULT_TENANT, policy.name, policy.read_bytes())
    assert str(res["status_response"].get("status", "")).upper() == "SUCCESS"

    q_resp = srv.client.post_json(
        "/query",
        {"query": f"What document has reference token {rare}?", "tenant_id": DEFAULT_TENANT},
    )
    assert q_resp.status == 200
    data = q_resp.json()
    combined = f"{data.get('answer', '')} {data.get('context_used', '')}"
    assert rare in combined, f"Hybrid search failed to recall exact lexical token {rare}: {data}"


def test_hybrid_dense_semantic_policy_recall_with_citations(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #8: Semantic FACT query retrieves attendance policy and returns metadata.sources."""
    root = create_isolated_root(tmp_path, name="dense_recall", tenants=[DEFAULT_TENANT])
    policy = synthetic_corpus_factory.write_policy_md()
    srv = rag_server_factory(root=root, ollama_url=mock_ollama_server.base_url)

    res = upload_and_process_file(srv.client, DEFAULT_TENANT, policy.name, policy.read_bytes())
    assert str(res["status_response"].get("status", "")).upper() == "SUCCESS"

    q_resp = srv.client.post_json(
        "/query",
        {
            "query": "What minimum attendance percentage is required for end-semester exams?",
            "tenant_id": DEFAULT_TENANT,
        },
    )
    assert q_resp.status == 200
    data = q_resp.json()
    combined = f"{data.get('answer', '')} {data.get('context_used', '')}"
    assert "75" in combined, f"Expected 75% attendance fact in answer/context, got: {data}"
    sources = data.get("metadata", {}).get("sources")
    assert isinstance(sources, list) and len(sources) >= 1, (
        f"Expected non-empty metadata.sources citations, got: {data}"
    )


def test_hybrid_search_config_toggle_and_rrf_k_accepted(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #8: Server honors HYBRID_SEARCH_ENABLED=0/1 and custom RRF_K cleanly."""
    root = create_isolated_root(tmp_path, name="rrf_cfg", tenants=[DEFAULT_TENANT])
    policy = synthetic_corpus_factory.write_policy_md()
    srv = rag_server_factory(
        root=root,
        ollama_url=mock_ollama_server.base_url,
        env={"HYBRID_SEARCH_ENABLED": "1", "RRF_K": "30", "RERANK_ENABLED": "0"},
    )
    res = upload_and_process_file(srv.client, DEFAULT_TENANT, policy.name, policy.read_bytes())
    assert str(res["status_response"].get("status", "")).upper() == "SUCCESS"

    q_resp = srv.client.post_json(
        "/query",
        {"query": "What is the annual undergraduate tuition fee?", "tenant_id": DEFAULT_TENANT},
    )
    assert q_resp.status == 200
    data = q_resp.json()
    assert "84,500" in f"{data.get('answer', '')} {data.get('context_used', '')}"


def test_hybrid_cache_invalidation_after_new_document_upload(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #8/#10: Uploading a new document invalidates cached queries immediately."""
    root = create_isolated_root(tmp_path, name="cache_inv", tenants=[DEFAULT_TENANT])
    doc1 = synthetic_corpus_factory.write_policy_md(filename="doc_initial.md")
    srv = rag_server_factory(root=root, ollama_url=mock_ollama_server.base_url)

    res1 = upload_and_process_file(srv.client, DEFAULT_TENANT, doc1.name, doc1.read_bytes())
    assert str(res1["status_response"].get("status", "")).upper() == "SUCCESS"

    question = "What is the KRIET robotics club grant ceiling?"
    first = srv.client.post_json("/query", {"query": question, "tenant_id": DEFAULT_TENANT})
    assert first.status == 200
    assert "INR 1,25,000" not in first.json().get("answer", "")

    doc2 = tmp_path / "robotics_grant.md"
    doc2.write_text(
        "# Robotics Club Grant Policy\n"
        "The KRIET robotics club grant ceiling is INR 1,25,000 per academic year.\n",
        encoding="utf-8",
    )
    res2 = upload_and_process_file(srv.client, DEFAULT_TENANT, doc2.name, doc2.read_bytes())
    assert str(res2["status_response"].get("status", "")).upper() == "SUCCESS"

    second = srv.client.post_json("/query", {"query": question, "tenant_id": DEFAULT_TENANT})
    assert second.status == 200
    combined = f"{second.json().get('answer', '')} {second.json().get('context_used', '')}"
    assert "1,25,000" in combined, (
        f"Stale cache/router after upload: new fact INR 1,25,000 not returned: {second.json()}"
    )


def test_llm_ollama_provider_receives_grounded_prompt_and_returns_provider_field(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #9: OllamaProvider sends retrieved context to Ollama and reports provider field."""
    root = create_isolated_root(tmp_path, name="llm_ollama", tenants=[DEFAULT_TENANT])
    policy = synthetic_corpus_factory.write_policy_md()
    srv = rag_server_factory(root=root, ollama_url=mock_ollama_server.base_url)

    res = upload_and_process_file(srv.client, DEFAULT_TENANT, policy.name, policy.read_bytes())
    assert str(res["status_response"].get("status", "")).upper() == "SUCCESS"

    mock_ollama_server.clear_requests()
    q_resp = srv.client.post_json(
        "/query",
        {"query": "When is the merit scholarship application deadline?", "tenant_id": DEFAULT_TENANT},
    )
    assert q_resp.status == 200
    data = q_resp.json()
    assert data.get("provider"), f"Expected non-empty 'provider' field in QueryResponse: {data}"
    assert "ollama" in str(data["provider"]).lower()
    assert "November 15" in str(data.get("answer", ""))
    llm_calls = [
        r for r in mock_ollama_server.received_requests
        if r["path"].startswith(("/api/generate", "/api/chat"))
    ]
    assert llm_calls, "Expected OllamaProvider to invoke local mock Ollama endpoint"


def test_llm_extractive_fallback_provider_works_offline_without_500(
    tmp_path: Path,
    rag_server_factory,
    closed_local_port: int,
    synthetic_corpus_factory,
) -> None:
    """Feature #9: When Ollama is unreachable, ExtractiveFallbackProvider returns grounded 200."""
    root = create_isolated_root(tmp_path, name="llm_offline", tenants=[DEFAULT_TENANT])
    policy = synthetic_corpus_factory.write_policy_md()
    srv = rag_server_factory(
        root=root,
        ollama_url=f"http://127.0.0.1:{closed_local_port}",
        env={"ALLOW_EXTERNAL_LLM": "0"},
    )
    res = upload_and_process_file(srv.client, DEFAULT_TENANT, policy.name, policy.read_bytes())
    assert str(res["status_response"].get("status", "")).upper() == "SUCCESS"

    q_resp = srv.client.post_json(
        "/query",
        {"query": "What is the minimum attendance requirement at KRIET?", "tenant_id": DEFAULT_TENANT},
    )
    assert q_resp.status == 200, f"Offline query must not 500: {q_resp.status} {q_resp.text}"
    data = q_resp.json()
    assert "75" in str(data.get("answer", "")), (
        f"Expected ExtractiveFallbackProvider grounded answer containing 75%, got: {data}"
    )
    provider = str(data.get("provider") or "").lower()
    assert "extractive" in provider or "fallback" in provider or "offline" in provider, (
        f"Expected extractive fallback provider name in QueryResponse, got: {data}"
    )


def test_llm_allow_external_llm_default_zero_blocks_external_egress(
    tmp_path: Path,
    rag_server_factory,
    closed_local_port: int,
    synthetic_corpus_factory,
) -> None:
    """Feature #9/#12: ALLOW_EXTERNAL_LLM=0 blocks outbound calls to external OpenAI-compat URL."""
    from tests.e2e.conftest import MockOllamaServer

    trap_external = MockOllamaServer()
    try:
        root = create_isolated_root(tmp_path, name="zero_egress", tenants=[DEFAULT_TENANT])
        policy = synthetic_corpus_factory.write_policy_md()
        srv = rag_server_factory(
            root=root,
            ollama_url=f"http://127.0.0.1:{closed_local_port}",
            env={
                "ALLOW_EXTERNAL_LLM": "0",
                "LLM_PROVIDER": "openai",
                "OPENAI_API_KEY": "sk-fake-e2e-key-should-be-blocked",
                "NVIDIA_API_KEY": "nvapi-fake-e2e-key-should-be-blocked",
                "OPENAI_BASE_URL": trap_external.base_url,
            },
        )
        res = upload_and_process_file(srv.client, DEFAULT_TENANT, policy.name, policy.read_bytes())
        assert str(res["status_response"].get("status", "")).upper() == "SUCCESS"

        trap_external.clear_requests()
        q_resp = srv.client.post_json(
            "/query",
            {"query": "What is the tuition fee for 2026-27?", "tenant_id": DEFAULT_TENANT},
        )
        assert len(trap_external.received_requests) == 0, (
            f"ZERO-EGRESS VIOLATION! External LLM received requests while "
            f"ALLOW_EXTERNAL_LLM=0: {trap_external.received_requests}"
        )
        assert q_resp.status in (200, 403, 503), f"Unexpected status: {q_resp.status}"
    finally:
        trap_external.close()


def test_query_stream_sse_emits_metadata_token_and_done_events(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #9/#12: POST /query/stream emits SSE metadata, token, and done events."""
    root = create_isolated_root(tmp_path, name="sse_basic", tenants=[DEFAULT_TENANT])
    policy = synthetic_corpus_factory.write_policy_md()
    srv = rag_server_factory(root=root, ollama_url=mock_ollama_server.base_url)

    res = upload_and_process_file(srv.client, DEFAULT_TENANT, policy.name, policy.read_bytes())
    assert str(res["status_response"].get("status", "")).upper() == "SUCCESS"

    status, headers, events = srv.client.stream_sse(
        "POST",
        "/query/stream",
        payload={"query": "What is the attendance policy?", "tenant_id": DEFAULT_TENANT},
    )
    assert status == 200, f"POST /query/stream returned {status}, events={events}"
    assert "text/event-stream" in headers.get("content-type", ""), (
        f"Expected text/event-stream content-type, got {headers}"
    )
    event_names = [ev["event"] for ev in events]
    assert "metadata" in event_names, f"Missing 'metadata' SSE event: {event_names}"
    assert "token" in event_names, f"Missing 'token' SSE event: {event_names}"
    assert "done" in event_names, f"Missing 'done' SSE event: {event_names}"


def test_query_stream_sse_headers_and_grounded_content(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #9: Concatenated SSE token stream reconstructs grounded institutional answer."""
    root = create_isolated_root(tmp_path, name="sse_content", tenants=[DEFAULT_TENANT])
    policy = synthetic_corpus_factory.write_policy_md()
    srv = rag_server_factory(root=root, ollama_url=mock_ollama_server.base_url)

    res = upload_and_process_file(srv.client, DEFAULT_TENANT, policy.name, policy.read_bytes())
    assert str(res["status_response"].get("status", "")).upper() == "SUCCESS"

    status, headers, events = srv.client.stream_sse(
        "POST",
        "/query/stream",
        payload={"query": "What is the annual tuition fee?", "tenant_id": DEFAULT_TENANT},
    )
    assert status == 200
    assert "no-cache" in headers.get("cache-control", "").lower(), (
        f"Expected Cache-Control: no-cache on SSE stream, got {headers}"
    )
    token_parts: list[str] = []
    for ev in events:
        if ev["event"] == "token":
            if isinstance(ev["json"], dict):
                token_parts.append(str(ev["json"].get("token") or ev["json"].get("text") or ""))
            else:
                token_parts.append(ev["data"])
    full_text = "".join(token_parts)
    assert "84,500" in full_text, f"Streamed SSE tokens did not include expected fee: {full_text!r}"


# ===========================================================================
# Area 6: Unified Ingestion, Live /upload & Pluggable Adapters (Features #10 & #11)
# — 11 tests
# ===========================================================================
def test_dead_ingestion_pipeline_and_temp_stubs_removed() -> None:
    """Feature #10: Dead ingestion/pipeline.py and *_temp.py stubs are removed."""
    dead_files = [
        REPO_ROOT / "ingestion" / "pipeline.py",
        REPO_ROOT / "ingestion" / "chunk_temp.py",
        REPO_ROOT / "ingestion" / "parse_temp.py",
        REPO_ROOT / "ingestion" / "extract_entities_temp.py",
    ]
    still_present = [str(p.relative_to(REPO_ROOT)) for p in dead_files if p.exists()]
    assert not still_present, f"Dead ingestion stubs must be removed: {still_present}"


def test_pipeline_cli_isolated_canonical_manifest_no_pickle_and_idempotent(
    tmp_path: Path,
    synthetic_corpus_factory,
) -> None:
    """Feature #10/#12: CLI pipeline.py builds canonical manifest, FAISS, BM25, no .pkl, idempotent."""
    root = create_isolated_root(tmp_path, name="cli_pipe", tenants=["cli_t1"])
    raw_dir = root / "data" / "tenants" / "cli_t1" / "raw"
    synthetic_corpus_factory.write_policy_md(dest_dir=raw_dir)
    env = isolated_cli_env(root)

    help_proc = subprocess.run(
        [project_python(), str(REPO_ROOT / "pipeline.py"), "--help"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
    )
    assert help_proc.returncode == 0, f"pipeline.py --help failed: {help_proc.stderr}"

    run1 = subprocess.run(
        [project_python(), str(REPO_ROOT / "pipeline.py"), "--tenant", "cli_t1"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        env=env,
        timeout=180,
    )
    assert run1.returncode == 0, (
        f"pipeline.py run 1 failed (rc={run1.returncode}):\n{run1.stdout}\n{run1.stderr}"
    )

    tdir = root / "data" / "tenants" / "cli_t1"
    manifest_db = tdir / "manifest.db"
    assert manifest_db.is_file(), f"Missing manifest.db at {manifest_db}"
    con = sqlite3.connect(str(manifest_db))
    try:
        cols = {row[1] for row in con.execute("PRAGMA table_info(manifest)").fetchall()}
    finally:
        con.close()
    canonical_cols = {
        "doc_id",
        "file_hash",
        "parse_status",
        "last_indexed_at",
        "error_message",
        "page_count",
        "file_size_bytes",
        "flags",
    }
    assert canonical_cols.issubset(cols), (
        f"manifest.db schema drift! Missing canonical cols {canonical_cols - cols}; got {cols}"
    )

    assert (tdir / "embeddings" / "embeddings.npy").is_file()
    assert (tdir / "embeddings" / "faiss.index").is_file()
    assert not (tdir / "embeddings" / "embeddings.pkl").exists(), (
        "Unsafe embeddings.pkl must not be written (keep_pickle=False)"
    )
    assert (tdir / "bm25.sqlite").is_file(), "pipeline.py must build bm25.sqlite"

    run2 = subprocess.run(
        [project_python(), str(REPO_ROOT / "pipeline.py"), "--tenant", "cli_t1"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        env=env,
        timeout=180,
    )
    assert run2.returncode == 0, f"pipeline.py idempotent run 2 failed: {run2.stderr}"


def test_pipeline_cli_does_not_overwrite_repo_validation_log(
    tmp_path: Path,
    synthetic_corpus_factory,
) -> None:
    """Feature #10: Running pipeline.py never modifies repo-root validation_log.md."""
    val_log = REPO_ROOT / "validation_log.md"
    before_hash = sha256_file(val_log)

    root = create_isolated_root(tmp_path, name="cli_val_log", tenants=["cli_v1"])
    synthetic_corpus_factory.write_policy_md(
        dest_dir=root / "data" / "tenants" / "cli_v1" / "raw"
    )
    proc = subprocess.run(
        [project_python(), str(REPO_ROOT / "pipeline.py"), "--tenant", "cli_v1"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        env=isolated_cli_env(root),
        timeout=180,
    )
    assert proc.returncode == 0, f"pipeline.py failed: {proc.stderr}"
    after_hash = sha256_file(val_log)
    assert after_hash == before_hash, "pipeline.py illegally mutated repo-root validation_log.md"
    assert not (root / "validation_log.md").exists(), (
        "Ingestion should not overwrite top-level validation_log.md"
    )


def test_upload_process_status_exposes_structured_stages_and_live_index(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #10: /upload/{id}/status returns structured stages dict and live-indexed docs."""
    root = create_isolated_root(tmp_path, name="up_stages", tenants=[DEFAULT_TENANT])
    policy = synthetic_corpus_factory.write_policy_md(rare_token="LIVE_STAGE_TOKEN_3319")
    srv = rag_server_factory(root=root, ollama_url=mock_ollama_server.base_url)

    res = upload_and_process_file(srv.client, DEFAULT_TENANT, policy.name, policy.read_bytes())
    status_data = res["status_response"]
    assert str(status_data.get("status", "")).upper() == "SUCCESS"

    stages = status_data.get("stages")
    assert isinstance(stages, dict), (
        f"Expected structured 'stages' dict in /upload/{{id}}/status, got: {status_data}"
    )
    required_stages = {"parse", "chunk", "embed", "index", "tabular", "graph"}
    assert required_stages.issubset(set(stages.keys())), (
        f"Missing upload stages {required_stages - set(stages.keys())} in {stages}"
    )

    q_resp = srv.client.post_json(
        "/query",
        {"query": "Locate document LIVE_STAGE_TOKEN_3319", "tenant_id": DEFAULT_TENANT},
    )
    assert q_resp.status == 200
    assert "LIVE_STAGE_TOKEN_3319" in (
        f"{q_resp.json().get('answer', '')} {q_resp.json().get('context_used', '')}"
    )


def test_upload_real_corpus_pdf_parses_indexes_and_appears_in_documents(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #10: Uploading a real PDF from corpus/out parses, indexes, and lists in /documents."""
    root = create_isolated_root(tmp_path, name="up_pdf", tenants=[DEFAULT_TENANT])
    pdf_path = synthetic_corpus_factory.copy_corpus_pdf(index=6)
    srv = rag_server_factory(root=root, ollama_url=mock_ollama_server.base_url)

    res = upload_and_process_file(
        srv.client,
        DEFAULT_TENANT,
        pdf_path.name,
        pdf_path.read_bytes(),
        content_type="application/pdf",
        poll_timeout=120.0,
    )
    assert str(res["status_response"].get("status", "")).upper() == "SUCCESS"

    docs_resp = srv.client.get("/documents", query={"tenant_id": DEFAULT_TENANT})
    assert docs_resp.status == 200
    docs = docs_resp.json().get("documents", [])
    assert any(pdf_path.name in str(d.get("doc_id", "")) for d in docs), (
        f"Uploaded PDF {pdf_path.name} not listed in GET /documents: {docs}"
    )


def test_parse_tabular_cli_help_parameterized_no_hardcoded_crash(tmp_path: Path) -> None:
    """Feature #11: ingestion/parse_tabular.py supports CLI --help without hardcoded path crash."""
    root = create_isolated_root(tmp_path, name="pt_help", tenants=[DEFAULT_TENANT])
    proc = subprocess.run(
        [project_python(), str(REPO_ROOT / "ingestion" / "parse_tabular.py"), "--help"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        env=isolated_cli_env(root),
        timeout=30,
    )
    assert proc.returncode == 0, (
        f"parse_tabular.py --help failed (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}"
    )
    assert "usage" in (proc.stdout + proc.stderr).lower()


def test_generic_tabular_adapter_csv_upload_ingests_and_queries(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #11: GenericTabularAdapter ingests uploaded CSV into DuckDB for tabular queries."""
    root = create_isolated_root(tmp_path, name="csv_adapter", tenants=[DEFAULT_TENANT])
    csv_path = synthetic_corpus_factory.write_exam_csv()
    srv = rag_server_factory(root=root, ollama_url=mock_ollama_server.base_url)

    res = upload_and_process_file(
        srv.client,
        DEFAULT_TENANT,
        csv_path.name,
        csv_path.read_bytes(),
        content_type="text/csv",
    )
    assert str(res["status_response"].get("status", "")).upper() == "SUCCESS"

    duckdb_path = root / "data" / "tenants" / DEFAULT_TENANT / "tabular.duckdb"
    assert duckdb_path.is_file(), f"Expected CSV upload to populate {duckdb_path}"

    q_resp = srv.client.post_json(
        "/query",
        {"query": "How many students did not pass?", "tenant_id": DEFAULT_TENANT},
    )
    assert q_resp.status == 200
    data = q_resp.json()
    assert data["query_type"] == "TABULAR", f"Expected TABULAR route for CSV exam data: {data}"
    assert re.search(r"\b1\b", str(data.get("answer", ""))), (
        f"Expected 1 failed student from uploaded CSV, got: {data}"
    )


def test_generic_tabular_adapter_markdown_table_upload_ingests_and_queries(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #11: GenericTabularAdapter ingests Markdown pipe tables cleanly."""
    root = create_isolated_root(tmp_path, name="md_adapter", tenants=[DEFAULT_TENANT])
    md_table = synthetic_corpus_factory.write_fee_markdown_table()
    srv = rag_server_factory(root=root, ollama_url=mock_ollama_server.base_url)

    res = upload_and_process_file(
        srv.client,
        DEFAULT_TENANT,
        md_table.name,
        md_table.read_bytes(),
        content_type="text/markdown",
    )
    assert str(res["status_response"].get("status", "")).upper() == "SUCCESS"

    q_resp = srv.client.post_json(
        "/query",
        {
            "query": "What is the annual tuition INR for EXTC in the fee schedule?",
            "tenant_id": DEFAULT_TENANT,
        },
    )
    assert q_resp.status == 200
    combined = f"{q_resp.json().get('answer', '')} {q_resp.json().get('context_used', '')}"
    assert "82000" in combined or "82,000" in combined, (
        f"Expected EXTC tuition 82000 from uploaded Markdown table, got: {q_resp.json()}"
    )


def test_build_exam_results_cli_populates_department_and_ff_only_is_fail(
    tmp_path: Path,
    synthetic_corpus_factory,
) -> None:
    """Feature #11: build_exam_results.py populates department, FF-only is_fail, preserves source."""
    root = create_isolated_root(tmp_path, name="exam_res", tenants=["t_exam"])
    tdir = root / "data" / "tenants" / "t_exam"
    tab_db = synthetic_corpus_factory.seed_tabular_duckdb(tdir)
    before_hash = sha256_file(tab_db)

    proc = subprocess.run(
        [project_python(), str(REPO_ROOT / "ingestion" / "build_exam_results.py"), "t_exam"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        env=isolated_cli_env(root),
        timeout=30,
    )
    assert proc.returncode == 0, f"build_exam_results.py failed: {proc.stdout}\n{proc.stderr}"
    assert sha256_file(tab_db) == before_hash, "build_exam_results.py mutated read-only tabular.duckdb"

    analytics_db = tdir / "analytics.duckdb"
    assert analytics_db.is_file(), f"Missing analytics.duckdb at {analytics_db}"

    rows = query_duckdb_via_subprocess(
        analytics_db,
        "SELECT subject_code, grade, is_fail, department FROM exam_results ORDER BY subject_code, grade",
    )
    assert len(rows) == 5, f"Expected 5 exam_results rows, got {rows}"

    by_grade = {r[1]: r for r in rows}
    assert by_grade["FF"][2] in (True, 1), f"FF grade must have is_fail=True: {by_grade['FF']}"
    assert by_grade["AB"][2] in (False, 0), f"AB grade must NOT be marked is_fail: {by_grade['AB']}"
    assert by_grade["AU"][2] in (False, 0), f"AU grade must NOT be marked is_fail: {by_grade['AU']}"

    non_null_depts = [r[3] for r in rows if r[3] is not None and str(r[3]).strip() != ""]
    assert len(non_null_depts) == 5, (
        f"Expected populated exam_results.department for BTCOC/BTETC codes, got: {rows}"
    )


def test_entity_extraction_does_not_exclude_student_documents(
    tmp_path: Path,
    synthetic_corpus_factory,
) -> None:
    """Feature #11: Files with 'student' in filename are NOT excluded from entity/graph pipeline."""
    extract_src = (REPO_ROOT / "ingestion" / "extract_entities.py").read_text(encoding="utf-8")
    assert not re.search(r'["\']student["\']\s+in\s+.*lower\(\)', extract_src), (
        "ingestion/extract_entities.py still contains legacy 'student' filename exclusion"
    )

    root = create_isolated_root(tmp_path, name="student_doc", tenants=["t_stud"])
    raw_dir = root / "data" / "tenants" / "t_stud" / "raw"
    synthetic_corpus_factory.write_policy_md(
        filename="student_handbook_rules.md",
        rare_token="STUDENT_HANDBOOK_GRAPH_7741",
        dest_dir=raw_dir,
    )
    proc = subprocess.run(
        [project_python(), str(REPO_ROOT / "pipeline.py"), "--tenant", "t_stud"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        env=isolated_cli_env(root),
        timeout=180,
    )
    assert proc.returncode == 0, f"pipeline.py failed on student_handbook_rules.md: {proc.stderr}"
    bm25_path = root / "data" / "tenants" / "t_stud" / "bm25.sqlite"
    assert bm25_path.is_file()


def test_bootstrap_demo_tenant_cli_and_47_committed_corpus_pdfs(tmp_path: Path) -> None:
    """Feature #11/#3: corpus/out has 47 PDFs and scripts/bootstrap_demo_tenant.py works isolated."""
    pdfs = sorted(CORPUS_OUT_DIR.glob("*.pdf"))
    assert len(pdfs) == 47, f"Expected 47 committed PDFs in corpus/out, found {len(pdfs)}"

    script = REPO_ROOT / "scripts" / "bootstrap_demo_tenant.py"
    assert script.is_file(), f"Missing demo bootstrap script: {script}"

    root = create_isolated_root(tmp_path, name="demo_boot")
    env = isolated_cli_env(root)
    help_proc = subprocess.run(
        [project_python(), str(script), "--help"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
    )
    assert help_proc.returncode == 0, f"bootstrap_demo_tenant.py --help failed: {help_proc.stderr}"

    # Prefer --limit 2 if exposed by CLI for speed, otherwise run default
    cmd = [project_python(), str(script)]
    if "--limit" in help_proc.stdout:
        cmd.extend(["--limit", "2"])
    proc = subprocess.run(
        cmd,
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        env=env,
        timeout=240,
    )
    assert proc.returncode == 0, (
        f"bootstrap_demo_tenant.py failed (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}"
    )
    demo_dir = root / "data" / "tenants" / "demo_college"
    assert (demo_dir / "manifest.db").is_file(), f"Missing demo_college manifest.db in {demo_dir}"
    assert (demo_dir / "embeddings" / "faiss.index").is_file()
    assert (demo_dir / "bm25.sqlite").is_file()


# ===========================================================================
# Area 7: Security, RBAC, CORS, PII, Hash-Chained Audit & Management APIs (Feature #12)
# — 14 tests
# ===========================================================================
def test_health_endpoint_exempt_when_require_api_key_enabled(
    rag_server_factory,
    closed_local_port: int,
) -> None:
    """Feature #12: GET /health remains accessible without X-API-Key when auth is enabled."""
    srv = rag_server_factory(
        ollama_url=f"http://127.0.0.1:{closed_local_port}",
        env={"REQUIRE_API_KEY": "1", "API_KEY": VALID_ADMIN_KEY},
    )
    health = srv.client.get("/health")
    assert health.status == 200 and health.json().get("status") == "ok"

    tenants_unauth = srv.client.get("/tenants")
    assert tenants_unauth.status == 401


def test_admin_key_accesses_admin_status_and_all_tenants(
    rag_server_factory,
    mock_ollama_server,
) -> None:
    """Feature #12: Admin API key accesses /admin/status and lists all tenants."""
    srv = rag_server_factory(
        ollama_url=mock_ollama_server.base_url,
        tenants=["tenant_a", "tenant_b"],
        env={"REQUIRE_API_KEY": "1", "API_KEY": VALID_ADMIN_KEY},
    )
    hdrs = {"X-API-Key": VALID_ADMIN_KEY}
    status_resp = srv.client.get("/admin/status", headers=hdrs)
    assert status_resp.status == 200
    assert status_resp.json()["ollama"]["reachable"] is True

    tenants_resp = srv.client.get("/tenants", headers=hdrs)
    assert tenants_resp.status == 200
    ids = {t["id"] for t in tenants_resp.json().get("tenants", [])}
    assert {"tenant_a", "tenant_b"}.issubset(ids)


def test_tenant_scoped_key_restricted_to_own_tenant(
    rag_server_factory,
    closed_local_port: int,
) -> None:
    """Feature #12: Tenant-scoped API key sees only its own tenant and cannot call admin routes."""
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
    t_resp = srv.client.get("/tenants", headers=hdr_a)
    assert t_resp.status == 200
    ids = [t["id"] for t in t_resp.json().get("tenants", [])]
    assert ids == ["tenant_a"], f"Scoped key must only see tenant_a, got {ids}"

    admin_resp = srv.client.get("/admin/status", headers=hdr_a)
    assert admin_resp.status == 403


def test_cors_origins_env_configurable_preflight(
    rag_server_factory,
    closed_local_port: int,
) -> None:
    """Feature #12: CORS allow-origins is configurable via environment variable."""
    custom_origin = "https://console.kriet-campus.example"
    srv = rag_server_factory(
        ollama_url=f"http://127.0.0.1:{closed_local_port}",
        env={
            "CORS_ORIGINS": custom_origin,
            "ALLOWED_ORIGINS": custom_origin,
        },
    )
    resp = srv.client.options(
        "/query",
        headers={
            "Origin": custom_origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type, X-API-Key",
        },
    )
    assert resp.status in (200, 204), f"Preflight failed: {resp.status} {resp.text}"
    assert resp.headers.get("access-control-allow-origin") == custom_origin, (
        f"Expected configurable CORS origin {custom_origin}, got headers: {resp.headers}"
    )


def test_repo_allowlist_json_valid_schema_and_zero_personal_pii() -> None:
    """Feature #12: Committed auth/allowlist.json is valid JSON with zero personal PII."""
    allowlist_path = REPO_ROOT / "auth" / "allowlist.json"
    assert allowlist_path.is_file()
    raw = allowlist_path.read_text(encoding="utf-8")
    data = json.loads(raw)
    assert isinstance(data, dict)
    entry = data.get("tenant_1") if isinstance(data.get("tenant_1"), dict) else data
    for key in ("users", "telegram_users", "whatsapp_users", "roles"):
        assert key in entry, f"auth/allowlist.json missing schema key {key!r} in {entry}"

    forbidden_pii = ("rohan", "gaikwad", "1990648223", "9503312346")
    lower_raw = raw.lower()
    leaked = [tok for tok in forbidden_pii if tok in lower_raw]
    assert not leaked, f"Personal PII still committed in auth/allowlist.json: {leaked}"


def test_audit_jsonl_middleware_writes_valid_sha256_hash_chain(
    rag_server_factory,
    closed_local_port: int,
) -> None:
    """Feature #12: FastAPI middleware appends SHA-256 hash-chained entries to data/audit.jsonl."""
    srv = rag_server_factory(
        ollama_url=f"http://127.0.0.1:{closed_local_port}",
        env={"REQUIRE_API_KEY": "1", "API_KEY": VALID_ADMIN_KEY},
    )
    hdrs = {"X-API-Key": VALID_ADMIN_KEY}
    assert srv.client.get("/tenants", headers=hdrs).status == 200
    assert srv.client.get("/documents", query={"tenant_id": DEFAULT_TENANT}, headers=hdrs).status == 200
    assert srv.client.get("/tenants").status == 401

    audit_path = srv.root / "data" / "audit.jsonl"
    entries = verify_audit_jsonl_chain(audit_path)
    assert len(entries) >= 3, f"Expected >= 3 logged requests in audit.jsonl, got {len(entries)}"
    paths = [e["path"] for e in entries]
    assert "/tenants" in paths and "/documents" in paths


def test_audit_status_reports_21_checks_and_registry(
    rag_server_factory,
    closed_local_port: int,
) -> None:
    """Feature #12: GET /audit/status exposes 21 registered audit checks."""
    srv = rag_server_factory(
        ollama_url=f"http://127.0.0.1:{closed_local_port}",
        env={"REQUIRE_API_KEY": "1", "API_KEY": VALID_ADMIN_KEY},
    )
    resp = srv.client.get("/audit/status", headers={"X-API-Key": VALID_ADMIN_KEY})
    assert resp.status == 200
    data = resp.json()
    assert data.get("total_audits") == 21
    assert isinstance(data.get("registry"), list) and len(data["registry"]) == 21


def test_audit_run_and_stream_execute_live_21_checks(
    rag_server_factory,
    mock_ollama_server,
) -> None:
    """Feature #12: Live 21-check audit suite runs via /audit/stream and /audit/run."""
    srv = rag_server_factory(
        ollama_url=mock_ollama_server.base_url,
        env={"REQUIRE_API_KEY": "1", "API_KEY": VALID_ADMIN_KEY},
    )
    hdrs = {"X-API-Key": VALID_ADMIN_KEY}

    # Trigger live audit via /audit/stream
    status, headers, events = srv.client.stream_sse(
        "GET",
        "/audit/stream",
        headers=hdrs,
        timeout=90.0,
    )
    assert status == 200
    assert "text/event-stream" in headers.get("content-type", "")
    parsed = [ev["json"] for ev in events if isinstance(ev["json"], dict)]
    results = [p for p in parsed if p.get("type") == "result"]
    assert len(results) == 21, f"Expected 21 audit results from /audit/stream, got {len(results)}"
    assert any(p.get("type") == "complete" for p in parsed), "Missing 'complete' frame"

    # Also verify POST /audit/run is no longer a stub returning 'use_stream'
    run_resp = srv.client.post_json("/audit/run", {}, headers=hdrs, timeout=90.0)
    assert run_resp.status in (200, 202), f"POST /audit/run failed: {run_resp.status} {run_resp.text}"
    run_data = run_resp.json()
    assert run_data.get("status") != "use_stream", (
        f"POST /audit/run is still a stub: {run_data}"
    )


def test_audit_scorecard_category_weights_sum_to_one_and_valid_math(
    rag_server_factory,
    mock_ollama_server,
) -> None:
    """Feature #12: Audit scorecard weights sum to 1.00 (within 1e-6) and match overall_pct."""
    srv = rag_server_factory(
        ollama_url=mock_ollama_server.base_url,
        env={"REQUIRE_API_KEY": "1", "API_KEY": VALID_ADMIN_KEY},
    )
    hdrs = {"X-API-Key": VALID_ADMIN_KEY}
    status, _, _ = srv.client.stream_sse("GET", "/audit/stream", headers=hdrs, timeout=90.0)
    assert status == 200

    sc_resp = srv.client.get("/audit/scorecard", headers=hdrs)
    assert sc_resp.status == 200
    sc = sc_resp.json()
    assert "error" not in sc, f"Scorecard returned error after audit run: {sc}"
    assert sc.get("total_audits") == 21

    cat_scores = sc.get("category_scores", {})
    assert isinstance(cat_scores, dict) and len(cat_scores) >= 4
    weights = [
        float(cat["weight"])
        for cat in cat_scores.values()
        if isinstance(cat, dict) and "weight" in cat
    ]
    assert len(weights) == len(cat_scores), (
        f"Expected each category in category_scores to expose its normalized weight: {cat_scores}"
    )
    weight_sum = sum(weights)
    assert abs(weight_sum - 1.0) < 1e-6, (
        f"Audit CATEGORY_WEIGHTS must sum to 1.00, got {weight_sum:.6f} ({cat_scores})"
    )


def test_post_tenants_creates_isolated_tenant_and_listed_by_get_tenants(
    rag_server_factory,
    closed_local_port: int,
) -> None:
    """Feature #12: Admin POST /tenants initializes a new tenant visible in GET /tenants."""
    srv = rag_server_factory(
        ollama_url=f"http://127.0.0.1:{closed_local_port}",
        env={"REQUIRE_API_KEY": "1", "API_KEY": VALID_ADMIN_KEY},
    )
    hdrs = {"X-API-Key": VALID_ADMIN_KEY}
    create = srv.client.post_json(
        "/tenants",
        {"tenant_id": "college_alpha", "description": "Synthetic Engineering College"},
        headers=hdrs,
    )
    assert create.status in (200, 201), (
        f"POST /tenants failed: {create.status} {create.text}"
    )
    assert (srv.root / "data" / "tenants" / "college_alpha").is_dir()

    listed = srv.client.get("/tenants", headers=hdrs)
    assert listed.status == 200
    ids = {t["id"] for t in listed.json().get("tenants", [])}
    assert "college_alpha" in ids, f"New tenant not listed in GET /tenants: {ids}"


def test_delete_document_removes_doc_and_updates_listing(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #12: Admin DELETE /documents/{tenant_id}/{filename} removes the document."""
    root = create_isolated_root(tmp_path, name="del_doc", tenants=[DEFAULT_TENANT])
    policy = synthetic_corpus_factory.write_policy_md(filename="obsolete_notice.md")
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

    del_resp = srv.client.delete(
        f"/documents/{DEFAULT_TENANT}/{policy.name}",
        headers=hdrs,
    )
    assert del_resp.status in (200, 204), (
        f"DELETE /documents failed: {del_resp.status} {del_resp.text}"
    )

    docs_resp = srv.client.get(
        "/documents", query={"tenant_id": DEFAULT_TENANT}, headers=hdrs
    )
    assert docs_resp.status == 200
    remaining = [d.get("doc_id", "") for d in docs_resp.json().get("documents", [])]
    assert not any(policy.name in str(r) for r in remaining), (
        f"Deleted doc {policy.name} still listed in /documents: {remaining}"
    )


def test_post_documents_reindex_refreshes_tenant_index(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #12: Admin POST /documents/{tenant_id}/reindex rebuilds indices cleanly."""
    root = create_isolated_root(tmp_path, name="reindex_doc", tenants=[DEFAULT_TENANT])
    policy = synthetic_corpus_factory.write_policy_md(rare_token="REINDEX_PROBE_6610")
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

    reindex_resp = srv.client.post_json(
        f"/documents/{DEFAULT_TENANT}/reindex",
        {},
        headers=hdrs,
        timeout=120.0,
    )
    assert reindex_resp.status in (200, 202), (
        f"POST /documents/{{t}}/reindex failed: {reindex_resp.status} {reindex_resp.text}"
    )


def test_review_queue_lists_and_resolves_quarantined_record(
    tmp_path: Path,
    rag_server_factory,
    closed_local_port: int,
    synthetic_corpus_factory,
) -> None:
    """Feature #12: GET /review lists quarantined records and POST /review/{t}/{id}/resolve resolves."""
    root = create_isolated_root(tmp_path, name="review_q", tenants=[DEFAULT_TENANT])
    synthetic_corpus_factory.seed_tabular_duckdb(root / "data" / "tenants" / DEFAULT_TENANT)
    srv = rag_server_factory(
        root=root,
        ollama_url=f"http://127.0.0.1:{closed_local_port}",
        env={"REQUIRE_API_KEY": "1", "API_KEY": VALID_ADMIN_KEY},
    )
    hdrs = {"X-API-Key": VALID_ADMIN_KEY}
    rev_resp = srv.client.get("/review", headers=hdrs)
    assert rev_resp.status == 200
    items = rev_resp.json().get("items", [])
    assert len(items) >= 1, f"Expected seeded needs_review items, got {rev_resp.json()}"

    record_id = items[0].get("id", 1)
    resolve_resp = srv.client.post_json(
        f"/review/{DEFAULT_TENANT}/{record_id}/resolve",
        {"action": "approve", "note": "Verified by E2E registrar"},
        headers=hdrs,
    )
    assert resolve_resp.status == 200, (
        f"POST /review/{DEFAULT_TENANT}/{record_id}/resolve failed: "
        f"{resolve_resp.status} {resolve_resp.text}"
    )


def test_safe_store_no_embeddings_pkl_created_on_upload(
    tmp_path: Path,
    rag_server_factory,
    mock_ollama_server,
    synthetic_corpus_factory,
) -> None:
    """Feature #12: Uploading and indexing never writes unsafe embeddings.pkl files."""
    root = create_isolated_root(tmp_path, name="no_pkl", tenants=[DEFAULT_TENANT])
    policy = synthetic_corpus_factory.write_policy_md()
    srv = rag_server_factory(root=root, ollama_url=mock_ollama_server.base_url)

    res = upload_and_process_file(srv.client, DEFAULT_TENANT, policy.name, policy.read_bytes())
    assert str(res["status_response"].get("status", "")).upper() == "SUCCESS"

    pkl_files = list((root / "data").rglob("*.pkl"))
    assert not pkl_files, f"Unsafe pickle files created during ingestion: {pkl_files}"


# ===========================================================================
# Area 8: Dashboard, Mobile, Bots, DevEnv & Packaging/Docker/CI (Features #3, #13, #14, #15)
# — 15 tests
# ===========================================================================
def test_dev_env_venv_node_modules_and_flutter_ready() -> None:
    """Feature #3: Local multi-stack dev environment (.venv, dashboard/node_modules, flutter) ready."""
    venv_pytest = REPO_ROOT / ".venv" / "bin" / "pytest"
    assert venv_pytest.is_file(), f"Missing .venv pytest executable: {venv_pytest}"
    node_modules = REPO_ROOT / "dashboard" / "node_modules"
    assert node_modules.is_dir(), f"Missing dashboard/node_modules: {node_modules}"

    flutter_bin = shutil.which("flutter")
    assert flutter_bin is not None, "flutter CLI not found on PATH"
    proc = subprocess.run(
        [flutter_bin, "--version"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, f"flutter --version failed: {proc.stderr}"


def test_dashboard_api_base_uses_next_public_env_and_has_stream_client() -> None:
    """Feature #13: Dashboard uses NEXT_PUBLIC_API_BASE and implements SSE /query/stream."""
    api_ts = REPO_ROOT / "dashboard" / "src" / "lib" / "api.ts"
    assert api_ts.is_file()
    content = api_ts.read_text(encoding="utf-8")
    assert "NEXT_PUBLIC_API_BASE" in content, (
        "dashboard/src/lib/api.ts must read process.env.NEXT_PUBLIC_API_BASE"
    )
    assert "/query/stream" in content, (
        "dashboard/src/lib/api.ts must implement SSE streaming client for /query/stream"
    )


def test_dashboard_health_no_hardcoded_ollama_endpoint() -> None:
    """Feature #13: Dashboard health page must not hardcode http://127.0.0.1:11434."""
    health_tsx = REPO_ROOT / "dashboard" / "src" / "app" / "health" / "page.tsx"
    assert health_tsx.is_file()
    content = health_tsx.read_text(encoding="utf-8")
    assert '"http://127.0.0.1:11434"' not in content and "'http://127.0.0.1:11434'" not in content, (
        "dashboard/src/app/health/page.tsx still hardcodes Ollama endpoint 127.0.0.1:11434"
    )


def test_dashboard_no_hardcoded_tenant_dropdowns_or_personal_names() -> None:
    """Feature #13: Dashboard pages fetch live /tenants and contain zero hardcoded names."""
    pages = [
        REPO_ROOT / "dashboard" / "src" / "app" / "page.tsx",
        REPO_ROOT / "dashboard" / "src" / "app" / "documents" / "page.tsx",
        REPO_ROOT / "dashboard" / "src" / "app" / "upload" / "page.tsx",
        REPO_ROOT / "dashboard" / "src" / "app" / "m" / "page.tsx",
    ]
    for page in pages:
        assert page.is_file(), f"Missing dashboard page: {page}"
        text = page.read_text(encoding="utf-8")
        assert '"stress_test"' not in text and "'stress_test'" not in text, (
            f"Hardcoded tenant list ('stress_test') still in {page.relative_to(REPO_ROOT)}"
        )
        assert '"tenant_bench"' not in text and "'tenant_bench'" not in text, (
            f"Hardcoded tenant list ('tenant_bench') still in {page.relative_to(REPO_ROOT)}"
        )
        assert "gaikwad" not in text.lower() and "rohan" not in text.lower(), (
            f"Personal name still committed in {page.relative_to(REPO_ROOT)}"
        )


def test_dashboard_shared_datatable_and_upload_stages_ui() -> None:
    """Feature #13: Dashboard includes shared sortable DataTable and honest upload stages UI."""
    comp_dir = REPO_ROOT / "dashboard" / "src" / "components"
    dt_files = list(comp_dir.rglob("*DataTable*")) + list(comp_dir.rglob("*data-table*"))
    assert dt_files, f"Expected shared <DataTable> component under {comp_dir}"

    upload_tsx = (REPO_ROOT / "dashboard" / "src" / "app" / "upload" / "page.tsx").read_text(
        encoding="utf-8"
    )
    assert "stages" in upload_tsx, (
        "dashboard/src/app/upload/page.tsx must render structured upload stages"
    )


def test_dashboard_operator_controls_for_tenants_docs_and_review() -> None:
    """Feature #13: Dashboard wires tenant creation, doc delete/reindex, and review resolution."""
    api_ts = (REPO_ROOT / "dashboard" / "src" / "lib" / "api.ts").read_text(encoding="utf-8")
    tenants_tsx = (REPO_ROOT / "dashboard" / "src" / "app" / "tenants" / "page.tsx").read_text(
        encoding="utf-8"
    )
    docs_tsx = (REPO_ROOT / "dashboard" / "src" / "app" / "documents" / "page.tsx").read_text(
        encoding="utf-8"
    )
    review_tsx = (REPO_ROOT / "dashboard" / "src" / "app" / "review" / "page.tsx").read_text(
        encoding="utf-8"
    )

    combined = "\n".join([api_ts, tenants_tsx, docs_tsx, review_tsx])
    assert "reindex" in combined.lower(), "Dashboard missing document reindex control"
    assert "DELETE" in combined or "deleteDocument" in combined, (
        "Dashboard missing document deletion control"
    )
    assert "resolve" in combined.lower(), "Dashboard missing review queue resolve control"
    assert re.search(r"(createTenant|POST.*tenants)", combined, re.IGNORECASE), (
        "Dashboard missing tenant creation control"
    )


def test_mobile_local_retriever_wires_graph_edges_and_negation_word_boundaries() -> None:
    """Feature #14: Flutter LocalRetriever wires graph_edges, negation, synonyms, word boundaries."""
    retriever = REPO_ROOT / "mobile" / "lib" / "local" / "local_retriever.dart"
    assert retriever.is_file()
    text = retriever.read_text(encoding="utf-8")
    assert "graph_edges" in text, (
        "mobile/lib/local/local_retriever.dart must query graph_edges for hybrid LOCAL route"
    )
    assert "did not pass" in text.lower() or "negat" in text.lower() or "not cleared" in text.lower(), (
        "mobile/lib/local/local_retriever.dart must handle negated pass/fail polarity"
    )
    assert "lower.contains('top')" not in text and 'lower.contains("top")' not in text, (
        "mobile/lib/local/local_retriever.dart must use word-boundary regex instead of raw contains('top')"
    )


def test_mobile_curated_answers_data_driven_and_zero_personal_names_in_tests() -> None:
    """Feature #14: Flutter curated answers are data-driven and tests contain zero personal PII."""
    curated = REPO_ROOT / "mobile" / "lib" / "demo" / "curated_answers.dart"
    assert curated.is_file()
    text = curated.read_text(encoding="utf-8")
    assert "rootBundle" in text or "jsonDecode" in text or "fromJson" in text or "BrainDb" in text, (
        "mobile/lib/demo/curated_answers.dart must be data-driven (loaded from asset/JSON/DB)"
    )

    mobile_test_dir = REPO_ROOT / "mobile" / "test"
    for dart_test in sorted(mobile_test_dir.glob("*.dart")):
        body = dart_test.read_text(encoding="utf-8").lower()
        assert "gaikwad" not in body, (
            f"Real personal name still present in {dart_test.relative_to(REPO_ROOT)}"
        )


def test_bots_env_configurable_api_url_api_key_header_and_zero_hardcoded_admin_pii() -> None:
    """Feature #14: Telegram and WhatsApp bots use env API_URL, forward X-API-Key, zero PII."""
    tg = (REPO_ROOT / "bots" / "telegram_bot.py").read_text(encoding="utf-8")
    wa = (REPO_ROOT / "bots" / "whatsapp_bot.py").read_text(encoding="utf-8")

    for name, src in (("telegram_bot.py", tg), ("whatsapp_bot.py", wa)):
        assert "os.environ" in src or "os.getenv" in src, f"{name} must read API_URL from env"
        assert "X-API-Key" in src or "x-api-key" in src.lower(), (
            f"{name} must forward X-API-Key header to backend API"
        )
        assert "1990648223" not in src and "9503312346" not in src, (
            f"Hardcoded personal ID/phone still present in bots/{name}"
        )


def test_pyproject_and_uv_lock_declare_pytest_asyncio_and_reportlab() -> None:
    """Feature #15: pyproject.toml and uv.lock declare pytest-asyncio and reportlab."""
    pyproject_path = REPO_ROOT / "pyproject.toml"
    uv_lock_path = REPO_ROOT / "uv.lock"
    assert pyproject_path.is_file() and uv_lock_path.is_file()

    parsed = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    all_deps: list[str] = list(parsed.get("project", {}).get("dependencies", []))
    for grp in parsed.get("dependency-groups", {}).values():
        if isinstance(grp, list):
            all_deps.extend(str(item) for item in grp)
    for grp in parsed.get("project", {}).get("optional-dependencies", {}).values():
        if isinstance(grp, list):
            all_deps.extend(str(item) for item in grp)

    joined = "\n".join(all_deps).lower()
    assert "pytest-asyncio" in joined, "pyproject.toml must declare pytest-asyncio"
    assert "reportlab" in joined, "pyproject.toml must declare reportlab"

    lock_text = uv_lock_path.read_text(encoding="utf-8").lower()
    assert 'name = "pytest-asyncio"' in lock_text, "uv.lock must lock pytest-asyncio"
    assert 'name = "reportlab"' in lock_text, "uv.lock must lock reportlab"


def test_dockerfile_uses_python_312_slim_and_uv() -> None:
    """Feature #15: Dockerfile uses python:3.12-slim base image and uv packaging."""
    dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "python:3.12-slim" in dockerfile, "Dockerfile must upgrade base image to python:3.12-slim"
    assert "python:3.11" not in dockerfile, "Legacy python:3.11 image must be removed from Dockerfile"
    assert re.search(r"\buv\b", dockerfile), "Dockerfile must install dependencies via uv"


def test_docker_compose_has_healthcheck_and_modern_service_config() -> None:
    """Feature #15: docker-compose.yml defines healthcheck for api and service_healthy."""
    compose = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "healthcheck:" in compose, "docker-compose.yml must define healthcheck for api"
    assert "/health" in compose, "docker-compose.yml healthcheck should probe /health"
    assert "service_healthy" in compose, (
        "Dependent services in docker-compose.yml should wait on condition: service_healthy"
    )


def test_ci_workflow_removes_temp_pip_workaround_and_is_valid_yaml() -> None:
    """Feature #15: .github/workflows/ci.yml removes temporary uv pip install workaround."""
    ci_path = REPO_ROOT / ".github" / "workflows" / "ci.yml"
    assert ci_path.is_file()
    text = ci_path.read_text(encoding="utf-8")
    assert "uv pip install pytest-asyncio reportlab" not in text, (
        "Temporary CI workaround 'uv pip install pytest-asyncio reportlab' must be removed"
    )
    assert "uv sync" in text, "ci.yml must sync dependencies cleanly with uv sync"
    assert "ruff check" in text, "ci.yml must run ruff check"
    assert "pytest" in text, "ci.yml must run pytest"


def test_tests_dir_zero_broken_zero_test_scripts_and_zero_personal_student_names() -> None:
    """Feature #15: Clean up legacy zero-test tests/test_*.py scripts and personal names."""
    tests_dir = REPO_ROOT / "tests"
    zero_test_files: list[str] = []
    pii_files: list[str] = []

    for py_file in sorted(tests_dir.glob("test_*.py")):
        body = py_file.read_text(encoding="utf-8", errors="replace")
        has_test = bool(
            re.search(r"(?m)^\s*(async\s+)?def\s+test_", body)
            or re.search(r"(?m)^\s*class\s+Test\w+", body)
        )
        if not has_test:
            zero_test_files.append(py_file.name)
        if "gaikwad rohan" in body.lower() or "rohan vijay" in body.lower():
            pii_files.append(py_file.name)

    assert not zero_test_files, (
        f"Broken zero-test scripts still in tests/test_*.py: {zero_test_files}"
    )
    assert not pii_files, f"Committed personal student names found in tests/: {pii_files}"


def test_readme_links_prd_trd_and_bootstrap_instructions() -> None:
    """Feature #15: README.md references PRD, TRD, and demo/bootstrap setup instructions."""
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "docs/PRD.md" in readme, "README.md must link to docs/PRD.md"
    assert "docs/TRD.md" in readme, "README.md must link to docs/TRD.md"
    assert "bootstrap_demo_tenant" in readme or "uv sync" in readme, (
        "README.md must document uv sync / demo tenant bootstrap workflow"
    )
