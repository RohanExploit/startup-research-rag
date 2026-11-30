from fastapi import FastAPI, HTTPException, Depends, Header, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))

import asyncio
from collections import OrderedDict
import contextlib
import hashlib
import logging
import os
import threading
import time
import httpx
import sqlite3
import subprocess
from datetime import datetime, timezone

from retrieval.router import QueryRouter, aclose_http_client as aclose_router_http_client
from generation.answer import (
    generate_answer,
    generate_answer as _default_generate_answer,
    generate_answer_with_meta,
    stream_answer,
    aclose_http_client,
)
from api.audit_router import router as audit_router
import config
from config import DATA_ROOT, validate_tenant_id, validate_upload_id, safe_filename, MAX_FILE_SIZE
from utils.logging_config import setup_logging
from auth import api_keys as api_keys_module
from auth.api_keys import Principal, resolve_principal


async def authenticate(request: Request, x_api_key: str | None = Header(default=None)):
    """Global auth gate. When REQUIRE_API_KEY is set, every request except
    /health must carry an X-API-Key header resolving to a Principal (an admin
    key, i.e. env API_KEY, or a scoped tenant key from auth/api_keys.json).
    OFF by default so localhost dev stays frictionless; turn ON before binding
    0.0.0.0.
    """
    if not config.require_api_key_enabled():
        request.state.principal = Principal("admin")  # dev mode = full access
        return
    if request.url.path == "/health":
        return  # unauthenticated liveness probe for load balancers

    presented = x_api_key or request.query_params.get("api_key")

    if not config.get_api_key() and not api_keys_module._load_keys():
        raise HTTPException(
            status_code=500,
            detail="REQUIRE_API_KEY is set but no keys configured (server misconfig)",
        )

    principal = resolve_principal(presented)
    if principal is None:
        raise HTTPException(status_code=401, detail="Missing or invalid X-API-Key")
    request.state.principal = principal


setup_logging()
OLLAMA_MODEL = config.OLLAMA_MODEL

routers: OrderedDict[str, QueryRouter] = OrderedDict()
_AUDIT_LOCK = threading.Lock()


def _require_tenant(tenant_id: str) -> str:
    """Validate a client-supplied tenant_id or raise HTTP 400 (blocks path traversal)."""
    try:
        return validate_tenant_id(tenant_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


def _require_upload_id(upload_id: str) -> str:
    """Validate a client-supplied upload_id or raise HTTP 400 (blocks path traversal)."""
    try:
        return validate_upload_id(upload_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


def get_router(tenant_id: str) -> QueryRouter:
    tenant_id = validate_tenant_id(tenant_id)
    if tenant_id in routers:
        routers.move_to_end(tenant_id)
        return routers[tenant_id]
    logging.info(f"Initializing router for {tenant_id}")
    routers[tenant_id] = QueryRouter(tenant_id)
    max_size = max(1, int(getattr(config, "ROUTER_CACHE_MAX_SIZE", 16)))
    while len(routers) > max_size:
        evicted_tid, _ = routers.popitem(last=False)
        logging.info("Evicted LRU router for %s (cache cap=%d)", evicted_tid, max_size)
    return routers[tenant_id]


def invalidate_router(tenant_id: str) -> None:
    """Drop cached QueryRouter and SQL/tabular caches for tenant_id after index mutation."""
    routers.pop(tenant_id, None)
    try:
        from retrieval.sql_templates import clear_sql_cache
        from retrieval.tabular_queries import clear_tabular_cache

        clear_sql_cache()
        clear_tabular_cache()
    except Exception:
        pass


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    logging.info("FastAPI starting up: warming up models...")

    try:
        default_router = get_router("tenant_1")
        if default_router.vs.model is None:
            logging.info("Loading SentenceTransformer model...")
            default_router.vs.load_index()
    except Exception as e:
        logging.error(f"Failed to eager load VectorSearch index: {e}")

    logging.info(f"Sending warmup query to Ollama ({config.OLLAMA_MODEL})...")
    payload = {
        "model": config.OLLAMA_MODEL,
        "prompt": "Hello",
        "stream": False,
        "keep_alive": "10m",
        "options": {"num_predict": 2, "num_ctx": 2048}
    }
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            await client.post(f"{config.OLLAMA_BASE_URL}/api/generate", json=payload)
            logging.info("Ollama model warmed up successfully.")
    except Exception as e:
        logging.warning(f"Ollama warmup failed (is the server running?): {e}")

    yield

    await aclose_http_client()
    await aclose_router_http_client()


app = FastAPI(title="Company Brain API", lifespan=lifespan,
              dependencies=[Depends(authenticate)])
app.include_router(audit_router)


def _resolve_cors_origins() -> list[str]:
    raw = os.environ.get("CORS_ORIGINS") or os.environ.get("ALLOWED_ORIGINS")
    if raw:
        origins = [o.strip() for o in raw.split(",") if o.strip()]
        if origins:
            return origins
    return list(getattr(config, "CORS_ORIGINS", ["http://localhost:3000", "http://127.0.0.1:3000"]))


app.add_middleware(
    CORSMiddleware,
    allow_origins=_resolve_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _append_audit_entry(entry_base: dict) -> None:
    """Append a SHA-256 hash-chained JSONL entry to data/audit.jsonl."""
    audit_path = DATA_ROOT.parent / "audit.jsonl"
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    with _AUDIT_LOCK:
        prev_hash = "0" * 64
        if audit_path.is_file():
            try:
                lines = [ln for ln in audit_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
                if lines:
                    last = json.loads(lines[-1])
                    if isinstance(last, dict) and last.get("entry_hash"):
                        prev_hash = str(last["entry_hash"])
            except Exception:
                prev_hash = "0" * 64
        payload = {**entry_base, "prev_hash": prev_hash}
        digest = hashlib.sha256(
            (prev_hash + "|" + json.dumps(payload, sort_keys=True, separators=(",", ":"))).encode("utf-8")
        ).hexdigest()
        payload["entry_hash"] = digest
        with open(audit_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(payload, separators=(",", ":")) + "\n")


@app.middleware("http")
async def audit_log_middleware(request: Request, call_next):
    t0 = time.perf_counter()
    req_id = str(uuid.uuid4())
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        principal = getattr(request.state, "principal", None)
        role = "admin" if (principal and principal.is_admin) else ("tenant" if principal else "anonymous")
        tenant_id = (
            (principal.tenant_id if principal and not principal.is_admin else None)
            or request.query_params.get("tenant_id")
            or None
        )
        try:
            _append_audit_entry({
                "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "request_id": req_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": int(status_code),
                "tenant_id": tenant_id,
                "role": role,
                "latency_ms": latency_ms,
            })
        except Exception as exc:
            logging.warning("Audit log write failed: %s", exc)


def _principal(request: Request) -> Principal:
    p = getattr(request.state, "principal", None)
    if p is None:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return p


def _authorize_tenant(request: Request, tenant_id: str) -> None:
    p = _principal(request)
    if not p.is_admin and p.tenant_id != tenant_id:
        raise HTTPException(status_code=403, detail="API key is not authorized for this tenant")


def _get_ollama_status() -> dict:
    """Check if Ollama is reachable and return model + VRAM info."""
    try:
        import httpx as _httpx
        r = _httpx.get(f"{config.OLLAMA_BASE_URL}/", timeout=2.0)
        ollama_ok = r.status_code < 400
    except Exception:
        ollama_ok = False

    vram_used, vram_total = None, None
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used,memory.total",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5
        )
        if result.returncode == 0:
            parts = result.stdout.strip().split(", ")
            if len(parts) == 2:
                vram_used = round(int(parts[0]) / 1024, 1)
                vram_total = round(int(parts[1]) / 1024, 1)
    except Exception:
        pass

    return {
        "reachable": ollama_ok,
        "model": config.OLLAMA_MODEL,
        "base_url": config.OLLAMA_BASE_URL,
        "vram_used_gb": vram_used,
        "vram_total_gb": vram_total,
    }


def _get_tenant_info() -> list:
    """Scan DATA_ROOT for tenants: doc count + last manifest ingestion."""
    from auth.allowlist import AllowlistManager
    mgr = AllowlistManager()
    allowlist = mgr.allowlist

    tenants = []
    if DATA_ROOT.exists():
        for tenant_dir in sorted(DATA_ROOT.iterdir()):
            if not tenant_dir.is_dir() or tenant_dir.name.startswith("{"):
                continue
            tid = tenant_dir.name
            raw_dir = tenant_dir / "raw"
            doc_count = len(list(raw_dir.iterdir())) if raw_dir.exists() else 0

            last_indexed = None
            manifest_db = tenant_dir / "manifest.db"
            if manifest_db.exists():
                try:
                    conn = sqlite3.connect(manifest_db)
                    row = conn.execute(
                        "SELECT COUNT(*), MAX(last_indexed_at) FROM manifest"
                    ).fetchone()
                    conn.close()
                    if row:
                        doc_count = row[0]
                        if row[1]:
                            last_indexed = row[1]
                except Exception:
                    pass

            tenants.append({
                "tenant_id": tid,
                "registered": tid in allowlist,
                "description": allowlist.get(tid, {}).get("description", ""),
                "doc_count": doc_count,
                "last_indexed_at": last_indexed,
                "has_pipeline_output": (tenant_dir / "embeddings").exists(),
                "has_bm25": (tenant_dir / "bm25.sqlite").is_file(),
            })
    return tenants


@app.get("/admin/status")
async def admin_status(request: Request):
    """Live system status for the admin dashboard status strip. Admin only."""
    if not _principal(request).is_admin:
        raise HTTPException(status_code=403, detail="admin only")
    ollama = await asyncio.to_thread(_get_ollama_status)
    tenants = await asyncio.to_thread(_get_tenant_info)
    registered = [t for t in tenants if t["registered"]]
    return {
        "ollama": ollama,
        "provider": getattr(config, "LLM_PROVIDER", "ollama"),
        "tenants": tenants,
        "registered_tenant_count": len(registered),
        "total_docs": sum(t["doc_count"] for t in registered),
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }


class QueryRequest(BaseModel):
    query: str
    tenant_id: str
    user_id: str | None = None
    channel: str | None = None


class QueryResponse(BaseModel):
    query_type: str
    answer: str
    context_used: str
    debug_sql: str | None = None
    original_qtype: str | None = None
    provider: str | None = None
    metadata: dict = {}


@app.post("/query", response_model=QueryResponse)
async def query_documents(req: QueryRequest, request: Request):
    if not req.query or not req.query.strip():
        raise HTTPException(status_code=400, detail="Query must not be empty.")

    tenant_id = _require_tenant(req.tenant_id)
    _authorize_tenant(request, tenant_id)
    try:
        tenant_router = get_router(tenant_id)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to load tenant data: {e}")

    role = None
    if config.PII_ROLE_GATE and req.user_id:
        try:
            from auth.allowlist import AllowlistManager
            role = AllowlistManager().get_role(tenant_id, req.user_id)
        except Exception as e:
            logging.warning("role lookup failed (%s); treating as unprivileged", type(e).__name__)

    route_kwargs = {"role": role} if role else {}
    qtype, context, metadata = await tenant_router.route_query(req.query, **route_kwargs)
    context_text = str(context).strip()
    orig_qtype = metadata.get("original_qtype", qtype)

    if not context_text:
        return QueryResponse(
            query_type=qtype,
            answer="I don't have enough information to answer that.",
            context_used="",
            debug_sql=metadata.get("debug_sql"),
            original_qtype=orig_qtype,
            provider="none",
            metadata=metadata,
        )

    if qtype == "TABULAR":
        return QueryResponse(
            query_type=qtype,
            answer=context_text,
            context_used=context_text,
            debug_sql=metadata.get("debug_sql"),
            original_qtype=orig_qtype,
            provider="tabular_deterministic",
            metadata=metadata,
        )

    if generate_answer is not _default_generate_answer:
        answer = await generate_answer(req.query, context, qtype)
        provider_name = "mock"
    else:
        answer, provider_name = await generate_answer_with_meta(req.query, context, qtype)

    return QueryResponse(
        query_type=qtype,
        answer=answer,
        context_used=context[:500] + "..." if len(context) > 500 else context,
        debug_sql=metadata.get("debug_sql"),
        original_qtype=orig_qtype,
        provider=provider_name,
        metadata=metadata,
    )


@app.post("/query/stream")
async def query_documents_stream(req: QueryRequest, request: Request):
    """SSE streaming query endpoint emitting metadata, token, done, and error events."""
    if not req.query or not req.query.strip():
        raise HTTPException(status_code=400, detail="Query must not be empty.")

    tenant_id = _require_tenant(req.tenant_id)
    _authorize_tenant(request, tenant_id)
    try:
        tenant_router = get_router(tenant_id)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to load tenant data: {e}")

    role = None
    if config.PII_ROLE_GATE and req.user_id:
        try:
            from auth.allowlist import AllowlistManager
            role = AllowlistManager().get_role(tenant_id, req.user_id)
        except Exception:
            pass

    route_kwargs = {"role": role} if role else {}
    qtype, context, metadata = await tenant_router.route_query(req.query, **route_kwargs)
    context_text = str(context).strip()
    orig_qtype = metadata.get("original_qtype", qtype)

    async def _event_stream():
        try:
            meta_payload = {
                "query_type": qtype,
                "original_qtype": orig_qtype,
                "debug_sql": metadata.get("debug_sql"),
                "sources": metadata.get("sources", []),
                "metadata": metadata,
            }
            yield f"event: metadata\ndata: {json.dumps(meta_payload)}\n\n"

            if not context_text:
                msg = "I don't have enough information to answer that."
                yield f"event: token\ndata: {json.dumps({'token': msg})}\n\n"
                yield f"event: done\ndata: {json.dumps({'provider': 'none', 'query_type': qtype})}\n\n"
                return

            if qtype == "TABULAR":
                yield f"event: token\ndata: {json.dumps({'token': context_text})}\n\n"
                yield f"event: done\ndata: {json.dumps({'provider': 'tabular_deterministic', 'query_type': qtype})}\n\n"
                return

            provider_name, tok_iter = await stream_answer(req.query, context, qtype)
            async for tok in tok_iter:
                yield f"event: token\ndata: {json.dumps({'token': tok})}\n\n"
            yield f"event: done\ndata: {json.dumps({'provider': provider_name, 'query_type': qtype})}\n\n"
        except Exception as exc:
            yield f"event: error\ndata: {json.dumps({'error': str(exc)})}\n\n"

    return StreamingResponse(
        _event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/tenants")
def tenants_overview(request: Request):
    """Return all tenant directories with doc count, student count, manifest, duckdb, and bm25 status.
    Non-admin (tenant-scoped) keys only see their own tenant."""
    p = _principal(request)
    result = []
    if DATA_ROOT.exists():
        if p.is_admin:
            scan_dirs = sorted(DATA_ROOT.iterdir())
        else:
            own = DATA_ROOT / p.tenant_id if p.tenant_id else None
            scan_dirs = [own] if own and own.is_dir() else []
        for tenant_dir in scan_dirs:
            if not tenant_dir.is_dir() or tenant_dir.name.startswith("{"):
                continue
            raw_dir = tenant_dir / "raw"
            doc_count = len([f for f in raw_dir.iterdir() if f.is_file()]) if raw_dir.exists() else 0
            has_manifest = (tenant_dir / "manifest.db").exists()
            has_duckdb = (tenant_dir / "tabular.duckdb").exists()
            has_bm25 = (tenant_dir / "bm25.sqlite").is_file()
            student_count = 0
            last_indexed = None
            if has_manifest:
                try:
                    conn = sqlite3.connect(tenant_dir / "manifest.db")
                    row = conn.execute("SELECT COUNT(*), MAX(last_indexed_at) FROM manifest").fetchone()
                    conn.close()
                    if row:
                        doc_count = row[0]
                        last_indexed = row[1]
                except Exception:
                    pass
            if has_duckdb:
                try:
                    import duckdb
                    con = duckdb.connect(str(tenant_dir / "tabular.duckdb"), read_only=True)
                    student_count = con.execute("SELECT COUNT(*) FROM students").fetchone()[0]
                    con.close()
                except Exception:
                    pass
            result.append({
                "id": tenant_dir.name,
                "doc_count": doc_count,
                "student_count": student_count,
                "has_manifest": has_manifest,
                "has_duckdb": has_duckdb,
                "has_bm25": has_bm25,
                "last_indexed": last_indexed,
            })
    if not p.is_admin:
        result = [t for t in result if t["id"] == p.tenant_id]
    return {"tenants": result}


class CreateTenantRequest(BaseModel):
    tenant_id: str
    description: str = ""


@app.post("/tenants", status_code=201)
def create_tenant(req: CreateTenantRequest, request: Request):
    """Initialize a new isolated tenant directory and register it. Admin only."""
    if not _principal(request).is_admin:
        raise HTTPException(status_code=403, detail="admin only")
    tid = _require_tenant(req.tenant_id)
    tdir = DATA_ROOT / tid
    if tdir.exists():
        raise HTTPException(status_code=409, detail=f"Tenant '{tid}' already exists")
    for sub in ("raw", "parsed", "chunked", "embeddings", "graph"):
        (tdir / sub).mkdir(parents=True, exist_ok=True)
    # Initialize canonical manifest.db
    conn = _get_manifest_conn(tdir)
    conn.close()
    # Register in allowlist if available
    try:
        from auth.allowlist import AllowlistManager
        mgr = AllowlistManager()
        if tid not in mgr.allowlist:
            mgr.allowlist[tid] = {
                "users": [],
                "telegram_users": [],
                "whatsapp_users": [],
                "description": req.description or f"Tenant {tid}",
                "roles": {"admin": [], "registrar": [], "faculty": [], "student": []},
            }
            mgr._save(mgr.allowlist)
    except Exception as exc:
        logging.warning("Could not register tenant %s in allowlist: %s", tid, exc)
    return {"tenant_id": tid, "created": True, "path": str(tdir)}


@app.get("/review")
def review_queue(request: Request, tenant_id: str | None = None):
    """Return records in the needs_review table across tenants (or filtered by tenant_id)."""
    p = _principal(request)
    if tenant_id is not None:
        tenant_id = _require_tenant(tenant_id)
        _authorize_tenant(request, tenant_id)
    items = []
    if DATA_ROOT.exists():
        if tenant_id is not None:
            own = DATA_ROOT / tenant_id
            scan_dirs = [own] if own.is_dir() else []
        elif p.is_admin:
            scan_dirs = sorted(DATA_ROOT.iterdir())
        else:
            own = DATA_ROOT / p.tenant_id if p.tenant_id else None
            scan_dirs = [own] if own and own.is_dir() else []
        for tdir in scan_dirs:
            if not tdir.is_dir() or tdir.name.startswith("{"):
                continue
            db_path = tdir / "tabular.duckdb"
            if not db_path.exists():
                continue
            try:
                import duckdb
                con = duckdb.connect(str(db_path), read_only=True)
                rows = con.execute("SELECT * FROM needs_review LIMIT 200").fetchall()
                cols = [d[0] for d in con.description]
                con.close()
                for idx, row in enumerate(rows, start=1):
                    item = dict(zip(cols, row))
                    item["tenant_id"] = tdir.name
                    item.setdefault("id", item.get("roll_no") or idx)
                    items.append(item)
            except Exception:
                pass
    if not p.is_admin:
        items = [i for i in items if i["tenant_id"] == p.tenant_id]
    return {"items": items, "total": len(items)}


class ResolveReviewRequest(BaseModel):
    action: str  # "approve" | "reject"
    notes: str | None = None
    note: str | None = None


@app.post("/review/{tenant_id}/{record_id}/resolve")
def resolve_review_item(tenant_id: str, record_id: str, req: ResolveReviewRequest, request: Request):
    """Approve or reject a quarantined record in needs_review. Admin only."""
    if not _principal(request).is_admin:
        raise HTTPException(status_code=403, detail="admin only")
    tid = _require_tenant(tenant_id)
    action = req.action.strip().lower()
    if action not in ("approve", "reject"):
        raise HTTPException(status_code=400, detail="action must be 'approve' or 'reject'")
    db_path = DATA_ROOT / tid / "tabular.duckdb"
    if not db_path.exists():
        raise HTTPException(status_code=404, detail=f"No tabular.duckdb found for tenant '{tid}'")

    import duckdb
    con = duckdb.connect(str(db_path))
    try:
        rows = con.execute("SELECT roll_no FROM needs_review").fetchall()
        target_roll = None
        for idx, (rno,) in enumerate(rows, start=1):
            if str(rno) == str(record_id) or str(idx) == str(record_id):
                target_roll = rno
                break
        if target_roll is None:
            raise HTTPException(status_code=404, detail=f"Review record '{record_id}' not found")
        con.execute("DELETE FROM needs_review WHERE roll_no = ?", (target_roll,))
    finally:
        con.close()
    invalidate_router(tid)
    return {"tenant_id": tid, "record_id": str(target_roll), "action": action, "resolved": True}


@app.get("/documents")
def documents_list(request: Request, tenant_id: str = "tenant_1"):
    """Return manifest entries for a tenant — all documents with parse status."""
    tenant_id = _require_tenant(tenant_id)
    _authorize_tenant(request, tenant_id)
    tenant_dir = DATA_ROOT / tenant_id
    manifest_db = tenant_dir / "manifest.db"
    if not manifest_db.exists():
        return {"documents": [], "total": 0, "error": "manifest.db not found"}
    try:
        conn = _get_manifest_conn(tenant_dir)
        rows = conn.execute(
            "SELECT doc_id, file_hash, parse_status, last_indexed_at, "
            "error_message, page_count, file_size_bytes, flags "
            "FROM manifest ORDER BY last_indexed_at DESC"
        ).fetchall()
        conn.close()
        docs = []
        for r in rows:
            docs.append({
                "doc_id": r[0],
                "file_hash": r[1][:12] + "..." if r[1] else None,
                "parse_status": r[2],
                "last_indexed_at": r[3],
                "error_message": r[4],
                "page_count": r[5],
                "file_size_bytes": r[6],
                "flags": r[7],
            })
        return {"documents": docs, "total": len(docs)}
    except Exception as e:
        return {"documents": [], "total": 0, "error": str(e)}


@app.delete("/documents/{tenant_id}/{filename}")
def delete_document(tenant_id: str, filename: str, request: Request):
    """Delete a document from a tenant, remove its manifest entry, and refresh indices. Admin only."""
    if not _principal(request).is_admin:
        raise HTTPException(status_code=403, detail="admin only")
    tid = _require_tenant(tenant_id)
    fname = safe_filename(filename)
    tdir = DATA_ROOT / tid
    if not tdir.is_dir():
        raise HTTPException(status_code=404, detail=f"Tenant '{tid}' not found")

    stem = Path(fname).stem
    removed_any = False
    for p in (
        tdir / "raw" / fname,
        tdir / "parsed" / f"{stem}.md",
        tdir / "chunked" / f"{stem}_chunks.json",
    ):
        if p.is_file():
            p.unlink()
            removed_any = True

    manifest_db = tdir / "manifest.db"
    if manifest_db.is_file():
        conn = _get_manifest_conn(tdir)
        try:
            cur = conn.execute("DELETE FROM manifest WHERE doc_id = ?", (fname,))
            if cur.rowcount > 0:
                removed_any = True
            conn.commit()
        finally:
            conn.close()

    if not removed_any:
        raise HTTPException(status_code=404, detail=f"Document '{fname}' not found in tenant '{tid}'")

    # Rebuild indices if remaining chunked files exist, else clear stale indices
    reindexed = False
    chunked_dir = tdir / "chunked"
    embed_dir = tdir / "embeddings"
    remaining_chunks = list(chunked_dir.glob("*_chunks.json")) if chunked_dir.is_dir() else []
    if remaining_chunks:
        try:
            from ingestion.embed import process_chunk_embeddings
            from ingestion.vector_store import build_faiss_index

            process_chunk_embeddings(str(chunked_dir), str(embed_dir))
            build_faiss_index(str(embed_dir))
            reindexed = True
        except Exception as exc:
            logging.warning("Reindex after delete failed for %s: %s", tid, exc)
    else:
        for stale in (embed_dir / "faiss.index", embed_dir / "embeddings.npy", tdir / "bm25.sqlite"):
            if stale.is_file():
                stale.unlink()

    invalidate_router(tid)
    return {"tenant_id": tid, "filename": fname, "deleted": True, "reindexed": reindexed}


@app.post("/documents/{tenant_id}/reindex")
async def reindex_tenant_documents(tenant_id: str, request: Request):
    """Trigger a full re-index of a tenant's raw documents and invalidate router cache. Admin only."""
    if not _principal(request).is_admin:
        raise HTTPException(status_code=403, detail="admin only")
    tid = _require_tenant(tenant_id)
    tdir = DATA_ROOT / tid
    if not tdir.is_dir():
        raise HTTPException(status_code=404, detail=f"Tenant '{tid}' not found")

    from pipeline import run_pipeline

    result = await asyncio.to_thread(run_pipeline, tid, skip_graph=True, force=True)
    invalidate_router(tid)
    return {"tenant_id": tid, "status": "reindexed", "details": result}


import uuid
import shutil
import json
from fastapi import UploadFile, File, Form, BackgroundTasks
from ingestion.parse import main as parse_main, _get_manifest_conn, _manifest_update


def _check_upload_ownership(upload_id: str, tenant_id: str, filename: str) -> None:
    """Verify upload_id was actually issued for this tenant_id/filename."""
    owner_file = DATA_ROOT.parent / "staging" / upload_id / "_owner.json"
    if not owner_file.exists():
        raise HTTPException(
            status_code=403,
            detail="upload_id does not belong to the given tenant_id/filename",
        )
    try:
        owner = json.loads(owner_file.read_text())
    except (OSError, ValueError):
        raise HTTPException(
            status_code=403,
            detail="upload_id does not belong to the given tenant_id/filename",
        )
    if owner.get("tenant_id") != tenant_id or owner.get("filename") != filename:
        raise HTTPException(
            status_code=403,
            detail="upload_id does not belong to the given tenant_id/filename",
        )


def _write_stages(staging_dir: Path, stages: dict) -> None:
    try:
        (staging_dir / "_stages.json").write_text(json.dumps(stages), encoding="utf-8")
    except OSError:
        pass


def _read_stages(staging_dir: Path) -> dict:
    p = staging_dir / "_stages.json"
    if p.is_file():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "parse": "pending",
        "chunk": "pending",
        "embed": "pending",
        "index": "pending",
        "tabular": "pending",
        "graph": "pending",
    }


@app.post("/upload")
async def upload_file(request: Request, tenant_id: str = Form(...), file: UploadFile = File(...)):
    tenant_id = _require_tenant(tenant_id)
    _authorize_tenant(request, tenant_id)
    filename = safe_filename(file.filename)
    upload_id = str(uuid.uuid4())
    staging_dir = DATA_ROOT.parent / "staging" / upload_id
    staging_dir.mkdir(parents=True, exist_ok=True)

    data = await file.read()
    if len(data) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail=f"File too large ({len(data)} bytes > MAX_FILE_SIZE {MAX_FILE_SIZE}).",
        )
    file_path = staging_dir / filename
    with open(file_path, "wb") as f:
        f.write(data)

    owner_file = staging_dir / "_owner.json"
    owner_file.write_text(json.dumps({"tenant_id": tenant_id, "filename": filename}))
    _write_stages(staging_dir, {
        "parse": "pending",
        "chunk": "pending",
        "embed": "pending",
        "index": "pending",
        "tabular": "pending",
        "graph": "pending",
    })

    tenant_dir = DATA_ROOT / tenant_id
    tenant_dir.mkdir(parents=True, exist_ok=True)
    manifest_conn = _get_manifest_conn(tenant_dir)
    try:
        _manifest_update(manifest_conn, filename, "staging", "PENDING")
    finally:
        manifest_conn.close()

    return {"upload_id": upload_id, "filename": filename, "tenant_id": tenant_id}


def _process_upload(upload_id: str, tenant_id: str, filename: str):
    staging_dir = DATA_ROOT.parent / "staging" / upload_id
    raw_dir = staging_dir / "raw"
    parsed_dir = staging_dir / "parsed"
    raw_dir.mkdir(exist_ok=True)
    parsed_dir.mkdir(exist_ok=True)

    stages = {
        "parse": "running",
        "chunk": "pending",
        "embed": "pending",
        "index": "pending",
        "tabular": "pending",
        "graph": "pending",
    }
    _write_stages(staging_dir, stages)

    file_path = staging_dir / filename
    raw_file_path = raw_dir / filename
    if file_path.exists():
        shutil.move(str(file_path), str(raw_file_path))

    tenant_dir = DATA_ROOT / tenant_id
    manifest_conn = _get_manifest_conn(tenant_dir)

    try:
        live_raw_dir = tenant_dir / "raw"
        live_parsed_dir = tenant_dir / "parsed"
        live_chunked_dir = tenant_dir / "chunked"
        live_embed_dir = tenant_dir / "embeddings"
        for d in (live_raw_dir, live_parsed_dir, live_chunked_dir, live_embed_dir):
            d.mkdir(parents=True, exist_ok=True)

        # Stage 1: Parse
        if raw_file_path.suffix.lower() in (".md", ".txt", ".csv"):
            md_text = raw_file_path.read_text(encoding="utf-8", errors="replace")
            md_file = parsed_dir / f"{raw_file_path.stem}.md"
            md_file.write_text(md_text, encoding="utf-8")
            file_hash = hashlib.sha256(raw_file_path.read_bytes()).hexdigest()
            file_size = raw_file_path.stat().st_size
            flags = []
        else:
            parse_main(input_dir=str(raw_dir), output_dir=str(parsed_dir), manifest_dir=staging_dir)
            md_file = parsed_dir / f"{raw_file_path.stem}.md"
            staging_conn = _get_manifest_conn(staging_dir)
            try:
                staging_row = staging_conn.execute(
                    "SELECT file_hash, flags, file_size_bytes FROM manifest WHERE doc_id = ?", (filename,)
                ).fetchone()
            finally:
                staging_conn.close()
            file_hash = staging_row[0] if staging_row else hashlib.sha256(raw_file_path.read_bytes()).hexdigest()
            flags = json.loads(staging_row[1]) if (staging_row and staging_row[1]) else []
            file_size = staging_row[2] if staging_row else raw_file_path.stat().st_size

        if not md_file.exists():
            stages["parse"] = "failed"
            _write_stages(staging_dir, stages)
            _manifest_update(manifest_conn, filename, "staging", "FAILED", error_message="Parsing produced no output")
            return

        shutil.copy2(str(raw_file_path), str(live_raw_dir / filename))
        shutil.copy2(str(md_file), str(live_parsed_dir / f"{raw_file_path.stem}.md"))
        stages["parse"] = "done"
        _write_stages(staging_dir, stages)

        # Stage 2: Tabular adapter (CSV / XLSX / Markdown tables)
        stages["tabular"] = "running"
        _write_stages(staging_dir, stages)
        try:
            from adapters.generic_tabular_adapter import GenericTabularAdapter

            adapter = GenericTabularAdapter()
            live_raw_file = live_raw_dir / filename
            if adapter.can_handle(live_raw_file):
                adapter.ingest_to_tenant(live_raw_file, tenant_dir)
                stages["tabular"] = "done"
            else:
                stages["tabular"] = "skipped"
        except Exception as tab_exc:
            logging.warning("Upload tabular stage warning: %s", tab_exc)
            stages["tabular"] = "skipped"
        _write_stages(staging_dir, stages)

        # Stage 3: Chunk
        stages["chunk"] = "running"
        _write_stages(staging_dir, stages)
        from ingestion.chunk import process_markdown_files
        process_markdown_files(str(live_parsed_dir), str(live_chunked_dir))
        stages["chunk"] = "done"
        _write_stages(staging_dir, stages)

        # Stage 4: Embed (safe .npy/.json, keep_pickle=False)
        stages["embed"] = "running"
        _write_stages(staging_dir, stages)
        from ingestion.embed import process_chunk_embeddings
        process_chunk_embeddings(str(live_chunked_dir), str(live_embed_dir))
        stages["embed"] = "done"
        _write_stages(staging_dir, stages)

        # Stage 5: Index (FAISS + BM25 FTS5)
        stages["index"] = "running"
        _write_stages(staging_dir, stages)
        from ingestion.vector_store import build_faiss_index
        build_faiss_index(str(live_embed_dir))
        stages["index"] = "done"

        # Stage 6: Graph (skipped in fast upload path; built via full pipeline)
        stages["graph"] = "skipped"
        _write_stages(staging_dir, stages)

        # Hot-invalidate router & SQL caches BEFORE reporting SUCCESS
        invalidate_router(tenant_id)
        _manifest_update(
            manifest_conn,
            filename,
            file_hash,
            "SUCCESS",
            flags=flags,
            file_size_bytes=file_size,
        )
    except Exception as e:
        for k, v in stages.items():
            if v == "running":
                stages[k] = "failed"
        _write_stages(staging_dir, stages)
        _manifest_update(manifest_conn, filename, "staging", "FAILED", error_message=str(e))
    finally:
        manifest_conn.close()


@app.post("/upload/{upload_id}/process")
def process_upload(upload_id: str, tenant_id: str, filename: str, background_tasks: BackgroundTasks, request: Request):
    upload_id = _require_upload_id(upload_id)
    tenant_id = _require_tenant(tenant_id)
    _authorize_tenant(request, tenant_id)
    filename = safe_filename(filename)
    _check_upload_ownership(upload_id, tenant_id, filename)
    background_tasks.add_task(_process_upload, upload_id, tenant_id, filename)
    return {"status": "processing_started"}


@app.get("/upload/{upload_id}/status")
def upload_status(upload_id: str, tenant_id: str, filename: str, request: Request):
    upload_id = _require_upload_id(upload_id)
    tenant_id = _require_tenant(tenant_id)
    _authorize_tenant(request, tenant_id)
    filename = safe_filename(filename)
    _check_upload_ownership(upload_id, tenant_id, filename)
    tenant_dir = DATA_ROOT / tenant_id
    staging_dir = DATA_ROOT.parent / "staging" / upload_id
    stages = _read_stages(staging_dir)
    try:
        manifest_conn = _get_manifest_conn(tenant_dir)
        row = manifest_conn.execute(
            "SELECT parse_status, error_message FROM manifest WHERE doc_id = ?", (filename,)
        ).fetchone()
        manifest_conn.close()

        if row:
            return {"status": row[0], "error": row[1], "stages": stages}
        return {"status": "UNKNOWN", "error": "Not found in manifest", "stages": stages}
    except Exception as e:
        return {"status": "ERROR", "error": str(e), "stages": stages}


