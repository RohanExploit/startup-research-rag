"""Hybrid Dense (FAISS) + Sparse (SQLite FTS5/BM25) retrieval with Reciprocal Rank Fusion.

Interface Contract #3 (`PROJECT.md`):
  - Per-tenant lexical index at `data/tenants/<tenant_id>/bm25.sqlite`
    with FTS5 virtual table `chunks_fts(chunk_id UNINDEXED, source_file, text)`.
  - `build_bm25_index(tenant_dir: Path, chunks: list[dict]) -> Path`
  - `hybrid_search(tenant_dir: Path, query: str, dense_results: list[dict],
                   top_k: int = 10, rrf_k: int = 60, enabled: bool = True) -> list[dict]`
"""

from __future__ import annotations

import logging
from pathlib import Path
import re
import sqlite3
from typing import Any

import config

logger = logging.getLogger(__name__)

_FTS_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")
_RERANKER_CACHE: dict[str, Any] = {}


def _sanitize_fts_query(query: str) -> str:
    """Convert arbitrary user text into a safe FTS5 MATCH expression."""
    tokens = _FTS_TOKEN_RE.findall(query or "")
    if not tokens:
        return ""
    # Deduplicate preserving order; quote each token so FTS5 operators (AND/OR/NOT)
    # or punctuation never trigger sqlite3.OperationalError.
    seen: set[str] = set()
    quoted: list[str] = []
    for tok in tokens:
        low = tok.lower()
        if low in seen or len(tok) < 2:
            continue
        seen.add(low)
        quoted.append(f'"{tok}"')
        if len(quoted) >= 24:
            break
    if not quoted:
        quoted = [f'"{tokens[0]}"']
    return " OR ".join(quoted)


def build_bm25_index(tenant_dir: Path, chunks: list[dict[str, Any]]) -> Path:
    """Build or atomically rebuild `<tenant_dir>/bm25.sqlite` with `chunks_fts`."""
    tenant_dir = Path(tenant_dir)
    tenant_dir.mkdir(parents=True, exist_ok=True)
    db_path = tenant_dir / "bm25.sqlite"
    tmp_path = tenant_dir / "bm25.sqlite.tmp"
    if tmp_path.exists():
        tmp_path.unlink()

    con = sqlite3.connect(str(tmp_path))
    try:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute(
            "CREATE VIRTUAL TABLE chunks_fts USING fts5("
            "chunk_id UNINDEXED, source_file, text, tokenize='unicode61')"
        )
        rows = []
        for idx, chunk in enumerate(chunks):
            if not isinstance(chunk, dict):
                continue
            text = chunk.get("page_content") or chunk.get("text") or chunk.get("content") or ""
            meta = chunk.get("metadata") or {}
            source_file = (
                chunk.get("source_file")
                or meta.get("source")
                or meta.get("source_file")
                or ""
            )
            chunk_id = str(chunk.get("chunk_id") if chunk.get("chunk_id") is not None else idx)
            rows.append((chunk_id, str(source_file), str(text)))
        if rows:
            con.executemany(
                "INSERT INTO chunks_fts(chunk_id, source_file, text) VALUES (?, ?, ?)",
                rows,
            )
        con.commit()
    finally:
        con.close()

    tmp_path.replace(db_path)
    logger.info("Built BM25 FTS5 index with %d chunks -> %s", len(chunks), db_path)
    return db_path


def bm25_search(tenant_dir: Path, query: str, top_k: int = 20) -> list[dict[str, Any]]:
    """Query `<tenant_dir>/bm25.sqlite` via SQLite FTS5 BM25 ranking."""
    db_path = Path(tenant_dir) / "bm25.sqlite"
    if not db_path.is_file():
        return []
    fts_q = _sanitize_fts_query(query)
    if not fts_q:
        return []

    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        rows = con.execute(
            "SELECT chunk_id, source_file, text, bm25(chunks_fts) AS rank "
            "FROM chunks_fts WHERE chunks_fts MATCH ? "
            "ORDER BY rank ASC LIMIT ?",
            (fts_q, int(top_k)),
        ).fetchall()
    except sqlite3.Error as exc:
        logger.warning("BM25 FTS5 query failed (%s): %s", type(exc).__name__, exc)
        return []
    finally:
        con.close()

    results: list[dict[str, Any]] = []
    for chunk_id, source_file, text, rank in rows:
        results.append(
            {
                "chunk_id": str(chunk_id),
                "source_file": source_file,
                "text": text,
                "content": text,
                "metadata": {"source": source_file, "chunk_id": str(chunk_id)},
                "bm25_score": float(-rank) if rank is not None else 0.0,
            }
        )
    return results


def _maybe_rerank(query: str, items: list[dict[str, Any]], top_k: int) -> list[dict[str, Any]]:
    """Optionally apply cross-encoder reranking when config.RERANK_ENABLED is true."""
    if not getattr(config, "RERANK_ENABLED", False) or not items:
        return items[:top_k]
    try:
        from sentence_transformers import CrossEncoder

        model_name = getattr(config, "RERANK_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2")
        if model_name not in _RERANKER_CACHE:
            _RERANKER_CACHE[model_name] = CrossEncoder(model_name)
        reranker = _RERANKER_CACHE[model_name]
        pairs = [(query, it.get("text") or it.get("content") or "") for it in items]
        scores = reranker.predict(pairs)
        for it, sc in zip(items, scores):
            it["rerank_score"] = float(sc)
        items.sort(key=lambda x: x.get("rerank_score", 0.0), reverse=True)
    except Exception as exc:
        logger.warning("Cross-encoder rerank unavailable (%s); keeping RRF order.", exc)
    return items[:top_k]


def hybrid_search(
    tenant_dir: Path,
    query: str,
    dense_results: list[dict[str, Any]],
    top_k: int = 10,
    rrf_k: int = 60,
    enabled: bool = True,
) -> list[dict[str, Any]]:
    """Fuse dense FAISS results with sparse FTS5/BM25 results using Reciprocal Rank Fusion."""
    # Normalize dense results shape so both `content` and `text`/`source_file`/`chunk_id` exist.
    normalized_dense: list[dict[str, Any]] = []
    for idx, r in enumerate(dense_results or []):
        text = r.get("text") or r.get("content") or ""
        meta = dict(r.get("metadata") or {})
        src = r.get("source_file") or meta.get("source") or ""
        cid = str(r.get("chunk_id") if r.get("chunk_id") is not None else meta.get("chunk_id", idx))
        normalized_dense.append(
            {
                "chunk_id": cid,
                "source_file": src,
                "text": text,
                "content": text,
                "metadata": {**meta, "source": src} if src else meta,
                "score": float(r.get("score", 0.0)),
            }
        )

    if not enabled:
        return _maybe_rerank(query, normalized_dense, top_k)

    sparse_results = bm25_search(tenant_dir, query, top_k=max(top_k * 2, 20))
    if not sparse_results:
        return _maybe_rerank(query, normalized_dense, top_k)

    k = max(1, int(rrf_k))
    fused: dict[str, dict[str, Any]] = {}
    scores: dict[str, float] = {}

    def _key(item: dict[str, Any]) -> str:
        # Match across dense & sparse by exact text hash/content so chunks deduplicate cleanly.
        return f"{item.get('source_file', '')}::{item.get('text', '')}"

    for rank, item in enumerate(normalized_dense, start=1):
        key = _key(item)
        if key not in fused:
            fused[key] = dict(item)
        scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank)

    for rank, item in enumerate(sparse_results, start=1):
        key = _key(item)
        if key not in fused:
            fused[key] = dict(item)
        else:
            # Preserve richer metadata from dense hit while keeping lexical signal
            if not fused[key].get("source_file") and item.get("source_file"):
                fused[key]["source_file"] = item["source_file"]
        scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank)

    # Boost exact rare-token lexical hits that appear verbatim in text
    rare_tokens = [t for t in _FTS_TOKEN_RE.findall(query or "") if len(t) >= 8 and ("_" in t or any(c.isdigit() for c in t))]
    if rare_tokens:
        for key, item in fused.items():
            txt = item.get("text", "")
            if any(rt in txt for rt in rare_tokens):
                scores[key] += 0.5

    ranked: list[dict[str, Any]] = []
    for key, rrf_score in sorted(scores.items(), key=lambda kv: kv[1], reverse=True):
        entry = fused[key]
        entry["score"] = float(rrf_score)
        ranked.append(entry)

    return _maybe_rerank(query, ranked, top_k)
