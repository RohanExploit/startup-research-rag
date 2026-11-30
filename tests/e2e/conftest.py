"""Shared hermetic opaque-box fixtures and helpers for tests/e2e.

Strictly uses Python 3.12 stdlib + pytest at module import time.
Never imports internal application modules (api.*, retrieval.*, ingestion.*,
generation.*, auth.*, audit.*, or config).
"""

from __future__ import annotations

import csv
import dataclasses
import hashlib
import http.client
import http.server
import io
import json
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
import threading
import time
import urllib.parse
import uuid
from pathlib import Path
from typing import Any

import pytest

# ---------------------------------------------------------------------------
# Public path constants (opaque-box: workspace paths & user runtime paths)
# ---------------------------------------------------------------------------
REPO_ROOT = Path(__file__).resolve().parents[2]
CORPUS_OUT_DIR = REPO_ROOT / "corpus" / "out"
AGY_FAST_DIR = Path.home() / ".gemini" / "config" / "plugins" / "agy-fast"
GEMINI_CONFIG_JSON = Path.home() / ".gemini" / "config" / "config.json"
GEMINI_MCP_CONFIG_JSON = Path.home() / ".gemini" / "config" / "mcp_config.json"
DEVBOX_ENV_JSON = REPO_ROOT / ".agents" / "environment.json"

DEFAULT_TENANT = "tenant_e2e"
VALID_ADMIN_KEY = "e2e-admin-key-9f8e7d6c5b4a"
VALID_TENANT_A_KEY = "e2e-tenant-a-key-1a2b3c4d"
VALID_TENANT_B_KEY = "e2e-tenant-b-key-5e6f7a8b"

_GDRIVE_FOLDER_CACHE: dict[str, Any] = {"queried": False, "folder": None, "error": None}


# ---------------------------------------------------------------------------
# Pytest marker registration (zero modifications to pytest.ini/pyproject.toml)
# ---------------------------------------------------------------------------
def pytest_configure(config: pytest.Config) -> None:
    """Register E2E tier markers so --strict-markers produces zero warnings."""
    config.addinivalue_line(
        "markers",
        "tier1: Tier 1 per-feature functional opaque-box E2E acceptance tests",
    )
    config.addinivalue_line(
        "markers",
        "tier2: Tier 2 boundary, corner, negative, and security E2E tests",
    )
    config.addinivalue_line(
        "markers",
        "tier3: Tier 3 pairwise cross-feature interaction E2E tests",
    )
    config.addinivalue_line(
        "markers",
        "tier4: Tier 4 realistic multi-step end-user startup scenario E2E tests",
    )


# ---------------------------------------------------------------------------
# Environment & subprocess helpers
# ---------------------------------------------------------------------------
def project_python() -> str:
    """Return the project .venv Python executable if present, else sys.executable."""
    venv_py = REPO_ROOT / ".venv" / "bin" / "python"
    if venv_py.is_file() and os.access(venv_py, os.X_OK):
        return str(venv_py)
    return sys.executable


def find_free_port() -> int:
    """Allocate and immediately release a free ephemeral port on 127.0.0.1."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def sha256_file(path: Path) -> str | None:
    """Return hex SHA-256 of a file if it exists, otherwise None."""
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def agy_fast_env(tmp_path: Path) -> dict[str, str]:
    """Return a hermetic env for agy-fast preventing auto-updates or ~/.gemini cache writes."""
    env = os.environ.copy()
    cache_dir = tmp_path / "agy_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    env["AGY_FAST_AUTO_UPDATE"] = "off"
    env["AGY_FAST_CACHE_DIR"] = str(cache_dir)
    env["AGY_FAST_SPILL"] = "off"
    return env


def isolated_cli_env(
    root: Path,
    *,
    ollama_url: str | None = None,
    extra: dict[str, str] | None = None,
) -> dict[str, str]:
    """Build a hermetic subprocess environment isolated to `root`."""
    env = os.environ.copy()
    for leaky_var in (
        "API_KEY",
        "REQUIRE_API_KEY",
        "NVIDIA_API_KEY",
        "OPENAI_API_KEY",
        "GROQ_API_KEY",
        "LLM_PROVIDER",
        "CORS_ORIGINS",
        "ALLOWED_ORIGINS",
    ):
        env.pop(leaky_var, None)

    env.update(
        {
            "PYTHONPATH": str(REPO_ROOT),
            "PROJECT_ROOT": str(root),
            "ENCRYPTION_KEY_PATH": str(root / ".encryption_key"),
            "ALLOW_EXTERNAL_LLM": "0",
            "OLLAMA_BASE_URL": ollama_url or f"http://127.0.0.1:{find_free_port()}",
            "API_TIMEOUT": "5",
            "PYTHONUNBUFFERED": "1",
        }
    )
    if extra:
        env.update(extra)
    return env


def create_isolated_root(
    tmp_path: Path,
    *,
    name: str = "isolated_root",
    api_keys: list[dict[str, Any]] | None = None,
    tenants: list[str] | None = None,
) -> Path:
    """Create an isolated PROJECT_ROOT directory with synthetic PII-free auth files."""
    root = tmp_path / name
    (root / "data" / "tenants").mkdir(parents=True, exist_ok=True)
    (root / "data" / "staging").mkdir(parents=True, exist_ok=True)
    (root / "auth").mkdir(parents=True, exist_ok=True)

    synthetic_allowlist = {
        "users": {"999000001": {"role": "admin", "note": "Synthetic E2E admin"}},
        "telegram_users": ["999000001"],
        "whatsapp_users": ["9000000001"],
        "roles": {"999000001": "admin"},
    }
    (root / "auth" / "allowlist.json").write_text(
        json.dumps(synthetic_allowlist, indent=2),
        encoding="utf-8",
    )

    if api_keys is not None:
        (root / "auth" / "api_keys.json").write_text(
            json.dumps(api_keys, indent=2),
            encoding="utf-8",
        )

    for tenant_id in tenants or []:
        tdir = root / "data" / "tenants" / tenant_id
        for sub in ("raw", "parsed", "chunked", "embeddings", "graph"):
            (tdir / sub).mkdir(parents=True, exist_ok=True)

    return root


# ---------------------------------------------------------------------------
# Stdlib HTTP + SSE client (zero third-party HTTP dependencies)
# ---------------------------------------------------------------------------
@dataclasses.dataclass
class HttpResponse:
    """Structured HTTP response from stdlib http.client."""

    status: int
    headers: dict[str, str]
    body_bytes: bytes

    @property
    def text(self) -> str:
        return self.body_bytes.decode("utf-8", errors="replace")

    def json(self) -> Any:
        return json.loads(self.text)


class E2EHttpClient:
    """Opaque-box stdlib HTTP & SSE client targeting a local 127.0.0.1 server."""

    def __init__(self, host: str, port: int, default_timeout: float = 30.0) -> None:
        self.host = host
        self.port = port
        self.default_timeout = default_timeout

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def _build_target(self, path: str, query: dict[str, Any] | None = None) -> str:
        if not query:
            return path
        encoded = urllib.parse.urlencode(query)
        sep = "&" if "?" in path else "?"
        return f"{path}{sep}{encoded}"

    def request(
        self,
        method: str,
        path: str,
        *,
        headers: dict[str, str] | None = None,
        body: bytes | None = None,
        query: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> HttpResponse:
        target = self._build_target(path, query)
        req_headers = dict(headers or {})
        conn = http.client.HTTPConnection(
            self.host,
            self.port,
            timeout=timeout if timeout is not None else self.default_timeout,
        )
        try:
            conn.request(method.upper(), target, body=body, headers=req_headers)
            resp = conn.getresponse()
            raw = resp.read()
            norm_headers = {k.lower(): v for k, v in resp.getheaders()}
            return HttpResponse(status=resp.status, headers=norm_headers, body_bytes=raw)
        finally:
            conn.close()

    def get(
        self,
        path: str,
        *,
        headers: dict[str, str] | None = None,
        query: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> HttpResponse:
        return self.request("GET", path, headers=headers, query=query, timeout=timeout)

    def post_json(
        self,
        path: str,
        payload: Any,
        *,
        headers: dict[str, str] | None = None,
        query: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> HttpResponse:
        body = json.dumps(payload).encode("utf-8")
        req_headers = {"Content-Type": "application/json"}
        if headers:
            req_headers.update(headers)
        return self.request(
            "POST",
            path,
            headers=req_headers,
            body=body,
            query=query,
            timeout=timeout,
        )

    def post_multipart(
        self,
        path: str,
        *,
        fields: dict[str, str] | None = None,
        files: dict[str, tuple[str, bytes, str]] | None = None,
        headers: dict[str, str] | None = None,
        query: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> HttpResponse:
        boundary = f"----E2EBoundary{uuid.uuid4().hex}"
        buf = io.BytesIO()
        for name, val in (fields or {}).items():
            buf.write(f"--{boundary}\r\n".encode("utf-8"))
            buf.write(
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode("utf-8")
            )
            buf.write(str(val).encode("utf-8"))
            buf.write(b"\r\n")
        for field_name, (filename, data, content_type) in (files or {}).items():
            buf.write(f"--{boundary}\r\n".encode("utf-8"))
            buf.write(
                (
                    f'Content-Disposition: form-data; name="{field_name}"; '
                    f'filename="{filename}"\r\n'
                ).encode("utf-8")
            )
            buf.write(f"Content-Type: {content_type}\r\n\r\n".encode("utf-8"))
            buf.write(data)
            buf.write(b"\r\n")
        buf.write(f"--{boundary}--\r\n".encode("utf-8"))

        req_headers = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
        if headers:
            req_headers.update(headers)
        return self.request(
            "POST",
            path,
            headers=req_headers,
            body=buf.getvalue(),
            query=query,
            timeout=timeout,
        )

    def delete(
        self,
        path: str,
        *,
        headers: dict[str, str] | None = None,
        query: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> HttpResponse:
        return self.request("DELETE", path, headers=headers, query=query, timeout=timeout)

    def options(
        self,
        path: str,
        *,
        headers: dict[str, str] | None = None,
        query: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> HttpResponse:
        return self.request("OPTIONS", path, headers=headers, query=query, timeout=timeout)

    def stream_sse(
        self,
        method: str,
        path: str,
        *,
        payload: Any = None,
        headers: dict[str, str] | None = None,
        query: dict[str, Any] | None = None,
        timeout: float = 45.0,
    ) -> tuple[int, dict[str, str], list[dict[str, Any]]]:
        """Execute an HTTP request and parse Server-Sent Events (event + data frames)."""
        target = self._build_target(path, query)
        req_headers = {"Accept": "text/event-stream"}
        body: bytes | None = None
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
            req_headers["Content-Type"] = "application/json"
        if headers:
            req_headers.update(headers)

        conn = http.client.HTTPConnection(self.host, self.port, timeout=timeout)
        try:
            conn.request(method.upper(), target, body=body, headers=req_headers)
            resp = conn.getresponse()
            norm_headers = {k.lower(): v for k, v in resp.getheaders()}
            raw_text = resp.read().decode("utf-8", errors="replace")
        finally:
            conn.close()

        events: list[dict[str, Any]] = []
        current_event = "message"
        data_lines: list[str] = []

        for raw_line in raw_text.splitlines():
            line = raw_line.rstrip("\r")
            if line == "":
                if data_lines:
                    raw_data = "\n".join(data_lines)
                    parsed: Any = None
                    try:
                        parsed = json.loads(raw_data)
                    except json.JSONDecodeError:
                        parsed = None
                    events.append(
                        {"event": current_event, "data": raw_data, "json": parsed}
                    )
                current_event = "message"
                data_lines = []
                continue
            if line.startswith(":"):
                continue
            if line.startswith("event:"):
                current_event = line[len("event:") :].strip()
            elif line.startswith("data:"):
                data_lines.append(line[len("data:") :].lstrip(" "))

        if data_lines:
            raw_data = "\n".join(data_lines)
            try:
                parsed = json.loads(raw_data)
            except json.JSONDecodeError:
                parsed = None
            events.append({"event": current_event, "data": raw_data, "json": parsed})

        return resp.status, norm_headers, events


# ---------------------------------------------------------------------------
# Local deterministic Mock Ollama / External-Egress Trap server
# ---------------------------------------------------------------------------
def _synthesize_grounded_reply(prompt_text: str) -> str:
    """Build a deterministic answer grounded strictly in facts present in `prompt_text`."""
    if not prompt_text or not prompt_text.strip():
        return "No context provided."

    # Prefer extracting the retrieved context block if delimited by common markers
    context_body = prompt_text
    for marker in ("Context:", "CONTEXT:", "Retrieved context:", "Documents:"):
        idx = prompt_text.find(marker)
        if idx != -1:
            context_body = prompt_text[idx + len(marker) :]
            break

    # Stop before trailing Question/Answer instructions if present
    for stop in ("\nQuestion:", "\nUSER QUESTION:", "\nAnswer:", "\nINSTRUCTIONS:"):
        stop_idx = context_body.find(stop)
        if stop_idx != -1:
            context_body = context_body[:stop_idx]

    lines = [
        ln.strip()
        for ln in context_body.splitlines()
        if ln.strip() and not ln.strip().startswith(("You are ", "Rules:", "System:"))
    ]
    excerpt = " ".join(lines[:6])[:600].strip()
    if not excerpt:
        excerpt = " ".join(prompt_text.split()[:40])
    return f"Based on the institutional context: {excerpt}"


class MockOllamaServer:
    """Ephemeral localhost mock Ollama & OpenAI-compatible trap server."""

    def __init__(self, *, model_name: str = "qwen3:4b-instruct-2507-q4_K_M") -> None:
        self.model_name = model_name
        self._lock = threading.Lock()
        self.received_requests: list[dict[str, Any]] = []
        self._server: http.server.ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.port: int = 0
        self._start()

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def clear_requests(self) -> None:
        with self._lock:
            self.received_requests.clear()

    def _record(self, method: str, path: str, headers: dict[str, str], body: Any) -> None:
        with self._lock:
            self.received_requests.append(
                {
                    "method": method,
                    "path": path,
                    "headers": headers,
                    "body": body,
                }
            )

    def _start(self) -> None:
        parent = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _read_json(self) -> dict[str, Any]:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length) if length > 0 else b"{}"
                try:
                    data = json.loads(raw.decode("utf-8", errors="replace"))
                    return data if isinstance(data, dict) else {}
                except json.JSONDecodeError:
                    return {}

            def _send_json(self, status: int, payload: Any) -> None:
                encoded = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

            def do_GET(self) -> None:  # noqa: N802
                hdrs = {k.lower(): v for k, v in self.headers.items()}
                parent._record("GET", self.path, hdrs, None)
                if self.path.startswith("/api/tags"):
                    self._send_json(
                        200,
                        {
                            "models": [
                                {
                                    "name": parent.model_name,
                                    "model": parent.model_name,
                                    "size": 2500000000,
                                }
                            ]
                        },
                    )
                    return
                if self.path.startswith("/api/ps"):
                    self._send_json(200, {"models": []})
                    return
                self._send_json(200, {"status": "ok"})

            def do_POST(self) -> None:  # noqa: N802
                hdrs = {k.lower(): v for k, v in self.headers.items()}
                body = self._read_json()
                parent._record("POST", self.path, hdrs, body)

                if self.path.startswith("/api/generate"):
                    prompt = str(body.get("prompt", ""))
                    answer = _synthesize_grounded_reply(prompt)
                    if body.get("stream"):
                        self.send_response(200)
                        self.send_header("Content-Type", "application/x-ndjson")
                        self.end_headers()
                        words = answer.split(" ")
                        for idx, word in enumerate(words):
                            piece = word if idx == 0 else f" {word}"
                            frame = {
                                "model": body.get("model", parent.model_name),
                                "response": piece,
                                "done": False,
                            }
                            self.wfile.write((json.dumps(frame) + "\n").encode("utf-8"))
                        self.wfile.write(
                            (
                                json.dumps(
                                    {
                                        "model": body.get("model", parent.model_name),
                                        "response": "",
                                        "done": True,
                                    }
                                )
                                + "\n"
                            ).encode("utf-8")
                        )
                        self.wfile.flush()
                        return
                    self._send_json(
                        200,
                        {
                            "model": body.get("model", parent.model_name),
                            "response": answer,
                            "done": True,
                        },
                    )
                    return

                if self.path.startswith("/api/chat"):
                    messages = body.get("messages") or []
                    combined = "\n".join(
                        str(m.get("content", "")) for m in messages if isinstance(m, dict)
                    )
                    answer = _synthesize_grounded_reply(combined)
                    if body.get("stream"):
                        self.send_response(200)
                        self.send_header("Content-Type", "application/x-ndjson")
                        self.end_headers()
                        for idx, word in enumerate(answer.split(" ")):
                            piece = word if idx == 0 else f" {word}"
                            frame = {
                                "model": body.get("model", parent.model_name),
                                "message": {"role": "assistant", "content": piece},
                                "done": False,
                            }
                            self.wfile.write((json.dumps(frame) + "\n").encode("utf-8"))
                        self.wfile.write(
                            (
                                json.dumps(
                                    {
                                        "model": body.get("model", parent.model_name),
                                        "message": {"role": "assistant", "content": ""},
                                        "done": True,
                                    }
                                )
                                + "\n"
                            ).encode("utf-8")
                        )
                        self.wfile.flush()
                        return
                    self._send_json(
                        200,
                        {
                            "model": body.get("model", parent.model_name),
                            "message": {"role": "assistant", "content": answer},
                            "done": True,
                        },
                    )
                    return

                if self.path.startswith("/v1/chat/completions"):
                    messages = body.get("messages") or []
                    combined = "\n".join(
                        str(m.get("content", "")) for m in messages if isinstance(m, dict)
                    )
                    answer = _synthesize_grounded_reply(combined)
                    self._send_json(
                        200,
                        {
                            "id": "chatcmpl-e2e-mock",
                            "object": "chat.completion",
                            "choices": [
                                {
                                    "index": 0,
                                    "message": {"role": "assistant", "content": answer},
                                    "finish_reason": "stop",
                                }
                            ],
                        },
                    )
                    return

                self._send_json(404, {"error": f"unhandled path {self.path}"})

        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = int(self._server.server_address[1])
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def close(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=3)
            self._thread = None


# ---------------------------------------------------------------------------
# Subprocess RAG Server Manager
# ---------------------------------------------------------------------------
@dataclasses.dataclass
class RunningRagServer:
    """Handle to an isolated uvicorn subprocess running api.main:app."""

    base_url: str
    port: int
    root: Path
    client: E2EHttpClient
    process: subprocess.Popen[str]
    log_path: Path

    def read_logs(self) -> str:
        if not self.log_path.is_file():
            return ""
        return self.log_path.read_text(encoding="utf-8", errors="replace")


def _terminate_process(proc: subprocess.Popen[Any]) -> None:
    """Cleanly terminate a subprocess (SIGTERM -> wait 5s -> SIGKILL)."""
    if proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            pass


# ---------------------------------------------------------------------------
# Synthetic PII-Free Corpus & DuckDB Seeder
# ---------------------------------------------------------------------------
class SyntheticCorpusFactory:
    """Dynamically builds PII-free synthetic documents & tabular stores in tmp_path."""

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def write_policy_md(
        self,
        filename: str = "attendance_policy.md",
        *,
        rare_token: str = "XYLOPHONE_QUARTZ_98421",
        extra_body: str = "",
        dest_dir: Path | None = None,
    ) -> Path:
        target_dir = dest_dir or self.base_dir
        target_dir.mkdir(parents=True, exist_ok=True)
        path = target_dir / filename
        content = (
            "# KRIET Institutional Academic & Scholarship Policy (2026-27)\n\n"
            "## Attendance Requirement\n"
            "All undergraduate engineering students at Konkan Ratna Institute of Engineering "
            "and Technology (KRIET) must maintain a minimum attendance of 75 percent in "
            "each theory and laboratory course to appear for end-semester examinations.\n\n"
            "## Tuition Fees & Deadlines\n"
            "The annual undergraduate tuition fee for the 2026-27 academic year is "
            "INR 84,500 payable before August 20, 2026. The merit scholarship application "
            "deadline is November 15, 2026.\n\n"
            "## Laptop & Desktop Lab Rules\n"
            "Students may bring a personal laptop to the innovation hub, while desktop "
            "workstations in the central computing lab remain reserved for CAD coursework.\n\n"
            f"## Archive Control Identifier\n"
            f"Document reference token: {rare_token}.\n"
        )
        if extra_body:
            content += "\n" + extra_body.strip() + "\n"
        path.write_text(content, encoding="utf-8")
        return path

    def write_exam_csv(
        self,
        filename: str = "exam_scores.csv",
        *,
        dest_dir: Path | None = None,
    ) -> Path:
        target_dir = dest_dir or self.base_dir
        target_dir.mkdir(parents=True, exist_ok=True)
        path = target_dir / filename
        rows = [
            [
                "roll_no",
                "name",
                "department",
                "subject_code",
                "subject_name",
                "marks",
                "grade",
                "sgpa",
                "status",
            ],
            [
                "9990000000001",
                "SYNTH ALPHA",
                "CSE",
                "BTCOC501",
                "Operating Systems",
                "92",
                "AA",
                "9.4",
                "PASS",
            ],
            [
                "9990000000002",
                "SYNTH BETA",
                "CSE",
                "BTCOC501",
                "Operating Systems",
                "81",
                "BB",
                "8.3",
                "PASS",
            ],
            [
                "9990000000003",
                "SYNTH GAMMA",
                "EXTC",
                "BTETC302",
                "Digital Signals",
                "34",
                "FF",
                "4.2",
                "FAIL",
            ],
            [
                "9990000000004",
                "SYNTH DELTA",
                "EXTC",
                "BTETC302",
                "Digital Signals",
                "0",
                "AB",
                "5.1",
                "PASS",
            ],
            [
                "9990000000005",
                "SYNTH EPSILON",
                "CSE",
                "BTCOC501",
                "Operating Systems",
                "65",
                "AU",
                "7.6",
                "PASS",
            ],
        ]
        with path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerows(rows)
        return path

    def write_malformed_csv(
        self,
        filename: str = "malformed_exam_scores.csv",
        *,
        dest_dir: Path | None = None,
    ) -> Path:
        target_dir = dest_dir or self.base_dir
        target_dir.mkdir(parents=True, exist_ok=True)
        path = target_dir / filename
        rows = [
            ["roll_no", "name", "department", "subject_code", "marks", "grade", "sgpa", "status"],
            ["9990000000011", "SYNTH VALID", "CSE", "BTCOC501", "88", "AA", "8.9", "PASS"],
            ["", "MISSING ROLL ROW", "CSE", "BTCOC501", "999", "ZZ", "15.5", "UNKNOWN"],
            ["BAD_ROLL", "CORRUPT SGPA ROW", "EXTC", "BTETC302", "-50", "??", "99.9", "FAIL"],
        ]
        with path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerows(rows)
        return path

    def write_fee_markdown_table(
        self,
        filename: str = "fee_schedule.md",
        *,
        dest_dir: Path | None = None,
    ) -> Path:
        target_dir = dest_dir or self.base_dir
        target_dir.mkdir(parents=True, exist_ok=True)
        path = target_dir / filename
        content = (
            "# KRIET Departmental Fee Schedule 2026-27\n\n"
            "| Department | Program | Annual_Tuition_INR | Hostel_Fee_INR | Lab_Fee_INR |\n"
            "| --- | --- | --- | --- | --- |\n"
            "| CSE | B.Tech Computer Engineering | 84500 | 32000 | 6500 |\n"
            "| EXTC | B.Tech Electronics & Telecom | 82000 | 32000 | 7200 |\n"
            "| MECH | B.Tech Mechanical Engineering | 80000 | 32000 | 7500 |\n"
        )
        path.write_text(content, encoding="utf-8")
        return path

    def write_corrupt_pdf(
        self,
        filename: str = "corrupt_doc.pdf",
        *,
        empty: bool = False,
        dest_dir: Path | None = None,
    ) -> Path:
        target_dir = dest_dir or self.base_dir
        target_dir.mkdir(parents=True, exist_ok=True)
        path = target_dir / filename
        payload = b"" if empty else b"%PDF-1.7\nNOT_A_REAL_PDF_STREAM_\x00\xff\xfeGARBAGE"
        path.write_bytes(payload)
        return path

    def copy_corpus_pdf(self, index: int = 0, *, dest_dir: Path | None = None) -> Path:
        pdfs = sorted(CORPUS_OUT_DIR.glob("*.pdf"))
        assert pdfs, f"Expected committed PDFs in {CORPUS_OUT_DIR}"
        src = pdfs[index % len(pdfs)]
        target_dir = dest_dir or self.base_dir
        target_dir.mkdir(parents=True, exist_ok=True)
        dst = target_dir / src.name
        shutil.copy2(src, dst)
        return dst

    def seed_tabular_duckdb(self, tenant_dir: Path) -> Path:
        """Seed a synthetic PII-free tabular.duckdb via subprocess (no top-level duckdb import)."""
        tenant_dir.mkdir(parents=True, exist_ok=True)
        db_path = tenant_dir / "tabular.duckdb"
        script = r"""
import sys, duckdb
db_path = sys.argv[1]
con = duckdb.connect(db_path)
con.execute('''
    CREATE TABLE IF NOT EXISTS students (
        roll_no VARCHAR,
        name VARCHAR,
        semester INTEGER,
        sgpa DOUBLE,
        cgpa DOUBLE,
        status VARCHAR,
        source_file VARCHAR
    )
''')
con.execute('''
    CREATE TABLE IF NOT EXISTS student_subjects (
        roll_no VARCHAR,
        subject_code VARCHAR,
        subject_name VARCHAR,
        credits DOUBLE,
        grade VARCHAR,
        grade_points DOUBLE,
        marks INTEGER,
        source_file VARCHAR
    )
''')
con.execute('''
    CREATE TABLE IF NOT EXISTS needs_review (
        id INTEGER,
        roll_no VARCHAR,
        name VARCHAR,
        reason VARCHAR,
        raw_text VARCHAR,
        source_file VARCHAR,
        status VARCHAR
    )
''')
con.execute("DELETE FROM students")
con.execute("DELETE FROM student_subjects")
con.execute("DELETE FROM needs_review")
con.executemany(
    "INSERT INTO students VALUES (?, ?, ?, ?, ?, ?, ?)",
    [
        ("9990000000001", "SYNTH ALPHA", 5, 9.4, 9.2, "PASS", "synth_sem5.pdf"),
        ("9990000000002", "SYNTH BETA", 5, 8.3, 8.1, "PASS", "synth_sem5.pdf"),
        ("9990000000003", "SYNTH GAMMA", 3, 4.2, 4.5, "FAIL", "synth_sem3.pdf"),
        ("9990000000004", "SYNTH DELTA", 3, 5.1, 5.4, "PASS", "synth_sem3.pdf"),
        ("9990000000005", "SYNTH EPSILON", 5, 7.6, 7.5, "PASS", "synth_sem5.pdf"),
    ],
)
con.executemany(
    "INSERT INTO student_subjects VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
    [
        ("9990000000001", "BTCOC501", "Operating Systems", 4.0, "AA", 10.0, 92, "synth_sem5.pdf"),
        ("9990000000002", "BTCOC501", "Operating Systems", 4.0, "BB", 8.0, 81, "synth_sem5.pdf"),
        ("9990000000003", "BTETC302", "Digital Signals", 4.0, "FF", 0.0, 34, "synth_sem3.pdf"),
        ("9990000000004", "BTETC302", "Digital Signals", 4.0, "AB", 0.0, 0, "synth_sem3.pdf"),
        ("9990000000005", "BTCOC501", "Operating Systems", 0.0, "AU", 0.0, 65, "synth_sem5.pdf"),
    ],
)
con.executemany(
    "INSERT INTO needs_review VALUES (?, ?, ?, ?, ?, ?, ?)",
    [
        (1, "9990000000099", "SYNTH QUARANTINE ONE", "SGPA out of range", "SGPA=14.2", "synth_sem5.pdf", "PENDING"),
        (2, "9990000000098", "SYNTH QUARANTINE TWO", "Missing subject grade", "BTCOC501 --", "synth_sem5.pdf", "PENDING"),
    ],
)
con.close()
"""
        proc = subprocess.run(
            [project_python(), "-c", script, str(db_path)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert proc.returncode == 0, (
            f"Failed to seed synthetic tabular.duckdb via {project_python()}: "
            f"stdout={proc.stdout}\nstderr={proc.stderr}"
        )
        return db_path


def query_duckdb_via_subprocess(db_path: Path, sql: str) -> list[list[Any]]:
    """Run a read-only SQL query against a DuckDB file via project_python subprocess."""
    script = (
        "import json, sys, duckdb; "
        "con = duckdb.connect(sys.argv[1], read_only=True); "
        "rows = con.execute(sys.argv[2]).fetchall(); "
        "con.close(); "
        "print(json.dumps(rows, default=str))"
    )
    proc = subprocess.run(
        [project_python(), "-c", script, str(db_path), sql],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, (
        f"DuckDB subprocess query failed ({sql}): stdout={proc.stdout}\nstderr={proc.stderr}"
    )
    return json.loads(proc.stdout)


# ---------------------------------------------------------------------------
# Google Drive zero-mutation sentinel & read-only cached lookup
# ---------------------------------------------------------------------------
def build_fake_gdrive_guard(
    tmp_path: Path,
    *,
    mode: str = "stub_readonly",
) -> tuple[Path, Path]:
    """Create a PATH-prepended `gdrive` executable that exits 99 on any `mutate` arg."""
    fake_bin = tmp_path / f"fake_bin_{uuid.uuid4().hex[:8]}"
    fake_bin.mkdir(parents=True, exist_ok=True)
    log_path = tmp_path / f"gdrive_calls_{uuid.uuid4().hex[:8]}.log"
    gdrive_exe = fake_bin / "gdrive"

    if mode == "unauthenticated":
        body = (
            "#!/usr/bin/env python3\n"
            "import sys\n"
            f"log = open({str(log_path)!r}, 'a', encoding='utf-8')\n"
            "log.write(' '.join(sys.argv[1:]) + '\\n')\n"
            "log.close()\n"
            "if any(a == 'mutate' for a in sys.argv[1:]):\n"
            "    sys.stderr.write('MUTATION_BLOCKED_BY_E2E_GUARD\\n')\n"
            "    sys.exit(99)\n"
            "sys.stderr.write('Authentication Status: Not logged in\\n')\n"
            "sys.exit(1)\n"
        )
    else:
        body = (
            "#!/usr/bin/env python3\n"
            "import json, sys\n"
            f"log = open({str(log_path)!r}, 'a', encoding='utf-8')\n"
            "log.write(' '.join(sys.argv[1:]) + '\\n')\n"
            "log.close()\n"
            "if any(a == 'mutate' for a in sys.argv[1:]):\n"
            "    sys.stderr.write('MUTATION_BLOCKED_BY_E2E_GUARD\\n')\n"
            "    sys.exit(99)\n"
            "args = sys.argv[1:]\n"
            "if args[:2] == ['auth', 'status']:\n"
            "    print('Authentication Status: Logged in')\n"
            "    sys.exit(0)\n"
            "if 'count' in args:\n"
            "    print(json.dumps({'count': 0}))\n"
            "    sys.exit(0)\n"
            "print('[]')\n"
            "sys.exit(0)\n"
        )

    gdrive_exe.write_text(body, encoding="utf-8")
    gdrive_exe.chmod(gdrive_exe.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return fake_bin, log_path


def gdrive_readonly_find_backup_folder() -> dict[str, Any]:
    """Read-only cached lookup of My Drive/startup-research-rag folder."""
    if not _GDRIVE_FOLDER_CACHE["queried"]:
        _GDRIVE_FOLDER_CACHE["queried"] = True
        gdrive_bin = shutil.which("gdrive")
        if not gdrive_bin:
            _GDRIVE_FOLDER_CACHE["error"] = "gdrive CLI binary not found on PATH"
        else:
            proc = subprocess.run(
                [
                    gdrive_bin,
                    "readonly",
                    "search",
                    "--name-contains",
                    "startup-research-rag",
                    "--json",
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if proc.returncode != 0:
                _GDRIVE_FOLDER_CACHE["error"] = (
                    f"gdrive readonly search exited {proc.returncode}: {proc.stderr.strip()}"
                )
            else:
                try:
                    items = json.loads(proc.stdout)
                except json.JSONDecodeError as exc:
                    _GDRIVE_FOLDER_CACHE["error"] = f"Invalid JSON from gdrive: {exc}"
                    items = []
                if isinstance(items, dict):
                    items = items.get("files") or items.get("items") or []
                folders = [
                    it
                    for it in items
                    if isinstance(it, dict)
                    and it.get("name") == "startup-research-rag"
                    and it.get("mimeType") == "application/vnd.google-apps.folder"
                ]
                _GDRIVE_FOLDER_CACHE["folder"] = folders[0] if folders else None

    assert _GDRIVE_FOLDER_CACHE["error"] is None, _GDRIVE_FOLDER_CACHE["error"]
    folder = _GDRIVE_FOLDER_CACHE["folder"]
    assert folder is not None, (
        "Google Drive folder 'startup-research-rag' not found via `gdrive readonly search`"
    )
    return folder


# ---------------------------------------------------------------------------
# Audit log hash-chain & MCP stdio helpers
# ---------------------------------------------------------------------------
REQUIRED_AUDIT_FIELDS = {
    "timestamp",
    "request_id",
    "method",
    "path",
    "status_code",
    "tenant_id",
    "role",
    "latency_ms",
    "prev_hash",
    "entry_hash",
}
_HEX64_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def verify_audit_jsonl_chain(audit_path: Path) -> list[dict[str, Any]]:
    """Validate audit.jsonl existence, schema fields, and SHA-256 hash chain continuity."""
    assert audit_path.is_file(), f"Expected hash-chained audit log at {audit_path}"
    raw_lines = [
        ln for ln in audit_path.read_text(encoding="utf-8").splitlines() if ln.strip()
    ]
    assert len(raw_lines) >= 1, f"Expected >= 1 audit entries in {audit_path}"

    entries: list[dict[str, Any]] = []
    prev_entry_hash: str | None = None
    for idx, line in enumerate(raw_lines):
        entry = json.loads(line)
        assert isinstance(entry, dict), f"Audit line {idx} is not a JSON object"
        missing = REQUIRED_AUDIT_FIELDS - set(entry.keys())
        assert not missing, f"Audit entry {idx} missing required fields: {sorted(missing)}"

        entry_hash = str(entry["entry_hash"])
        prev_hash = str(entry["prev_hash"])
        assert _HEX64_RE.match(entry_hash), (
            f"Audit entry {idx} entry_hash is not 64-char SHA-256 hex: {entry_hash!r}"
        )
        assert isinstance(entry["status_code"], int), f"Audit entry {idx} status_code must be int"
        assert isinstance(entry["latency_ms"], (int, float)) and entry["latency_ms"] >= 0

        if idx == 0:
            assert prev_hash == "" or prev_hash == "0" * 64 or _HEX64_RE.match(prev_hash), (
                f"Audit entry 0 has unexpected genesis prev_hash: {prev_hash!r}"
            )
        else:
            assert prev_hash == prev_entry_hash, (
                f"Hash chain broken at entry {idx}: prev_hash={prev_hash!r} "
                f"!= prior entry_hash={prev_entry_hash!r}"
            )
        prev_entry_hash = entry_hash
        entries.append(entry)

    return entries


def upload_and_process_file(
    client: E2EHttpClient,
    tenant_id: str,
    filename: str,
    content: bytes,
    *,
    content_type: str = "application/octet-stream",
    headers: dict[str, str] | None = None,
    poll_timeout: float = 90.0,
) -> dict[str, Any]:
    """Upload a file, trigger processing, and poll until terminal status."""
    up_resp = client.post_multipart(
        "/upload",
        fields={"tenant_id": tenant_id},
        files={"file": (filename, content, content_type)},
        headers=headers,
        timeout=30.0,
    )
    assert up_resp.status == 200, f"POST /upload failed: {up_resp.status} {up_resp.text}"
    up_data = up_resp.json()
    upload_id = up_data["upload_id"]
    stored_filename = up_data["filename"]

    proc_resp = client.post_json(
        f"/upload/{upload_id}/process",
        {},
        query={"tenant_id": tenant_id, "filename": stored_filename},
        headers=headers,
        timeout=30.0,
    )
    assert proc_resp.status == 200, (
        f"POST /upload/{upload_id}/process failed: {proc_resp.status} {proc_resp.text}"
    )

    deadline = time.monotonic() + poll_timeout
    last_status: dict[str, Any] = {}
    while time.monotonic() < deadline:
        st_resp = client.get(
            f"/upload/{upload_id}/status",
            query={"tenant_id": tenant_id, "filename": stored_filename},
            headers=headers,
            timeout=15.0,
        )
        assert st_resp.status == 200, (
            f"GET /upload/{upload_id}/status failed: {st_resp.status} {st_resp.text}"
        )
        last_status = st_resp.json()
        state = str(last_status.get("status", "")).upper()
        if state not in ("PENDING", "PROCESSING", "RUNNING", "QUEUED", "IN_PROGRESS"):
            return {
                "upload_id": upload_id,
                "filename": stored_filename,
                "upload_response": up_data,
                "process_response": proc_resp.json(),
                "status_response": last_status,
            }
        time.sleep(0.35)

    pytest.fail(
        f"Upload {upload_id} ({stored_filename}) did not finish within {poll_timeout}s; "
        f"last_status={last_status}"
    )


def mcp_send_ndjson(
    messages: list[dict[str, Any] | str],
    *,
    env: dict[str, str],
    timeout: float = 20.0,
) -> tuple[int, list[dict[str, Any]], str]:
    """Send NDJSON JSON-RPC messages to agy-fast MCP server and parse responses."""
    server_js = AGY_FAST_DIR / "dist" / "mcp-server.mjs"
    assert server_js.is_file(), f"agy-fast MCP server missing at {server_js}"

    lines = [
        msg if isinstance(msg, str) else json.dumps(msg, separators=(",", ":"))
        for msg in messages
    ]
    payload = "\n".join(lines) + "\n"
    proc = subprocess.run(
        ["node", str(server_js)],
        input=payload,
        capture_output=True,
        text=True,
        env=env,
        timeout=timeout,
    )
    parsed: list[dict[str, Any]] = []
    for raw_line in proc.stdout.splitlines():
        raw_line = raw_line.strip()
        if not raw_line:
            continue
        parsed.append(json.loads(raw_line))
    return proc.returncode, parsed, proc.stderr


def mcp_send_content_length(
    messages: list[dict[str, Any]],
    *,
    env: dict[str, str],
    timeout: float = 20.0,
) -> tuple[int, list[dict[str, Any]], bytes, str]:
    """Send LSP Content-Length framed JSON-RPC messages to agy-fast MCP server."""
    server_js = AGY_FAST_DIR / "dist" / "mcp-server.mjs"
    assert server_js.is_file(), f"agy-fast MCP server missing at {server_js}"

    buf = bytearray()
    for msg in messages:
        body = json.dumps(msg, separators=(",", ":")).encode("utf-8")
        header = f"Content-Length: {len(body)}\r\n\r\n".encode("ascii")
        buf.extend(header)
        buf.extend(body)

    proc = subprocess.run(
        ["node", str(server_js)],
        input=bytes(buf),
        capture_output=True,
        env=env,
        timeout=timeout,
    )
    raw_out = proc.stdout
    parsed: list[dict[str, Any]] = []
    idx = 0
    while idx < len(raw_out):
        sep = raw_out.find(b"\r\n\r\n", idx)
        if sep == -1:
            break
        header_block = raw_out[idx:sep].decode("ascii", errors="replace")
        match = re.search(r"Content-Length:\s*(\d+)", header_block, re.IGNORECASE)
        if not match:
            break
        length = int(match.group(1))
        body_start = sep + 4
        body_end = body_start + length
        frame_bytes = raw_out[body_start:body_end]
        parsed.append(json.loads(frame_bytes.decode("utf-8")))
        idx = body_end

    return proc.returncode, parsed, raw_out, proc.stderr.decode("utf-8", errors="replace")


# ---------------------------------------------------------------------------
# Pytest fixtures
# ---------------------------------------------------------------------------
@pytest.fixture
def mock_ollama_server() -> MockOllamaServer:
    """Ephemeral localhost mock Ollama server recording all outbound prompts."""
    server = MockOllamaServer()
    try:
        yield server
    finally:
        server.close()


@pytest.fixture
def closed_local_port() -> int:
    """Guaranteed closed ephemeral localhost port for fast offline-fallback tests."""
    return find_free_port()


@pytest.fixture
def isolated_project_root(tmp_path: Path) -> Path:
    """Fresh isolated PROJECT_ROOT with clean synthetic PII-free auth/allowlist.json."""
    return create_isolated_root(tmp_path, name="project_root", tenants=[DEFAULT_TENANT])


@pytest.fixture
def synthetic_corpus_factory(tmp_path: Path) -> SyntheticCorpusFactory:
    """Factory for synthetic PII-free Markdown, CSV, PDF, and DuckDB test artifacts."""
    return SyntheticCorpusFactory(tmp_path / "synthetic_corpus")


@pytest.fixture
def fake_gdrive_guard(tmp_path: Path):
    """Factory creating a mutation-trapping fake `gdrive` binary on PATH."""

    def _create(*, mode: str = "stub_readonly") -> tuple[Path, Path]:
        return build_fake_gdrive_guard(tmp_path, mode=mode)

    return _create


@pytest.fixture
def rag_server_factory(tmp_path: Path):
    """Spawn isolated uvicorn api.main:app subprocesses with guaranteed cleanup."""
    started: list[tuple[subprocess.Popen[str], Any]] = []
    counter = 0

    def _start(
        root: Path | None = None,
        *,
        env: dict[str, str] | None = None,
        ollama_url: str | None = None,
        api_keys: list[dict[str, Any]] | None = None,
        tenants: list[str] | None = None,
        startup_timeout: float = float(os.environ.get("E2E_SERVER_STARTUP_TIMEOUT", "90")),
    ) -> RunningRagServer:
        nonlocal counter
        counter += 1
        actual_root = root or create_isolated_root(
            tmp_path,
            name=f"srv_root_{counter}",
            api_keys=api_keys,
            tenants=tenants if tenants is not None else [DEFAULT_TENANT],
        )
        if api_keys is not None and root is not None:
            (actual_root / "auth" / "api_keys.json").write_text(
                json.dumps(api_keys, indent=2),
                encoding="utf-8",
            )

        port = find_free_port()
        log_path = tmp_path / f"rag_server_{counter}_{port}.log"
        proc_env = isolated_cli_env(actual_root, ollama_url=ollama_url, extra=env)
        log_fh = log_path.open("w+", encoding="utf-8")

        proc = subprocess.Popen(
            [
                project_python(),
                "-m",
                "uvicorn",
                "api.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--log-level",
                "info",
            ],
            cwd=str(REPO_ROOT),
            env=proc_env,
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            text=True,
        )
        started.append((proc, log_fh))

        client = E2EHttpClient("127.0.0.1", port, default_timeout=45.0)
        deadline = time.monotonic() + startup_timeout
        last_err = ""
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                log_fh.flush()
                logs = log_path.read_text(encoding="utf-8", errors="replace")[-3000:]
                pytest.fail(
                    f"RAG server exited prematurely (rc={proc.returncode}) on port {port}.\n"
                    f"Logs:\n{logs}"
                )
            try:
                resp = client.get("/health", timeout=2.0)
                if resp.status == 200 and resp.json().get("status") == "ok":
                    return RunningRagServer(
                        base_url=client.base_url,
                        port=port,
                        root=actual_root,
                        client=client,
                        process=proc,
                        log_path=log_path,
                    )
                last_err = f"status={resp.status} body={resp.text[:200]}"
            except (OSError, http.client.HTTPException, ValueError) as exc:
                last_err = str(exc)
            time.sleep(0.25)

        log_fh.flush()
        logs = log_path.read_text(encoding="utf-8", errors="replace")[-3000:]
        pytest.fail(
            f"RAG server failed to become healthy within {startup_timeout}s "
            f"(last_err={last_err}).\nLogs:\n{logs}"
        )

    try:
        yield _start
    finally:
        for proc, log_fh in reversed(started):
            _terminate_process(proc)
            try:
                log_fh.close()
            except OSError:
                pass
