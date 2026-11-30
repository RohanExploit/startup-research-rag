"""Unified, idempotent ingestion pipeline for Company Brain (M4 Feature #10).

Uses the canonical 8-column SQLite `manifest.db` from `ingestion/parse.py`,
supports CLI `--tenant` / `--skip-graph` / `--force`, writes `embeddings.npy`
+ `faiss.index` + `bm25.sqlite` (zero `.pkl`), runs `GenericTabularAdapter`
on CSV/XLSX/Markdown tables, and never overwrites repo-root `validation_log.md`.
"""

from __future__ import annotations

import argparse
import hashlib
import logging
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))

import config
from config import DEFAULT_TENANT_ID, tenant_dir
from ingestion.build_communities import detect_communities
from ingestion.build_graph import build_graph
from ingestion.chunk import process_markdown_files
from ingestion.embed import process_chunk_embeddings
from ingestion.extract_entities import process_extractions
from ingestion.parse import _get_manifest_conn, _manifest_get, main as parse_main
from ingestion.summarize_communities import process_community_summaries
from ingestion.vector_store import build_faiss_index
from utils.logging_config import setup_logging

setup_logging()


def get_file_hash(filepath: Path) -> str:
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(8192):
            h.update(chunk)
    return h.hexdigest()


def check_for_changes(raw_dir: str, tenant_id: str) -> bool:
    """Returns True if there are new, changed, or unindexed files in raw_dir."""
    raw_path = Path(raw_dir)
    if not raw_path.exists():
        logging.warning("Raw directory %s does not exist.", raw_dir)
        return False

    tdir = raw_path.parent
    conn = _get_manifest_conn(tdir)
    try:
        current_files = [f for f in raw_path.iterdir() if f.is_file()]
        if not current_files:
            return False

        # If core indices are missing, force a build.
        if not (tdir / "embeddings" / "faiss.index").is_file() or not (tdir / "bm25.sqlite").is_file():
            return True

        for f in current_files:
            f_hash = get_file_hash(f)
            existing = _manifest_get(conn, f.name)
            if existing is None or existing.get("file_hash") != f_hash or existing.get("parse_status") != "SUCCESS":
                return True
        return False
    finally:
        conn.close()


def _ollama_reachable() -> bool:
    try:
        import httpx

        r = httpx.get(f"{config.OLLAMA_BASE_URL}/", timeout=2.0)
        return r.status_code < 400
    except Exception:
        return False


def run_pipeline(
    tenant_id: str = DEFAULT_TENANT_ID,
    *,
    skip_graph: bool = False,
    force: bool = False,
) -> dict:
    _td = tenant_dir(tenant_id)
    _td.mkdir(parents=True, exist_ok=True)
    raw_dir = str(_td / "raw")
    parsed_dir = str(_td / "parsed")
    chunked_dir = str(_td / "chunked")
    embed_dir = str(_td / "embeddings")
    graph_dir = str(_td / "graph")

    if not force and not check_for_changes(raw_dir, tenant_id):
        logging.info("No changes detected in %s. Skipping ingestion pipeline for %s.", raw_dir, tenant_id)
        return {"tenant_id": tenant_id, "skipped": True}

    logging.info("=== 1. Parsing Documents (Docling) ===")
    try:
        from utils.encryption import decrypt_file

        encryption_available = True
    except ImportError:
        encryption_available = False

    with tempfile.TemporaryDirectory() as temp_raw_dir:
        raw_path = Path(raw_dir)
        if raw_path.exists():
            for f in raw_path.iterdir():
                if f.is_file():
                    temp_f = Path(temp_raw_dir) / f.name
                    if encryption_available:
                        if not decrypt_file(f, temp_f):
                            shutil.copy2(f, temp_f)
                    else:
                        shutil.copy2(f, temp_f)

        parse_main(temp_raw_dir, parsed_dir, manifest_dir=_td)

    logging.info("=== 2. Tabular Adapters (CSV/XLSX/MD) ===")
    try:
        from adapters.generic_tabular_adapter import GenericTabularAdapter

        adapter = GenericTabularAdapter()
        raw_path = Path(raw_dir)
        if raw_path.exists():
            for f in sorted(raw_path.iterdir()):
                if f.is_file() and adapter.can_handle(f):
                    adapter.ingest_to_tenant(f, _td)
    except Exception as exc:
        logging.warning("Tabular adapter stage warning: %s", exc)

    logging.info("=== 3. Semantic Chunking ===")
    process_markdown_files(parsed_dir, chunked_dir)

    logging.info("=== 4. Embedding Generation (safe .npy/.json) ===")
    process_chunk_embeddings(chunked_dir, embed_dir)

    logging.info("=== 5. FAISS + BM25 Hybrid Indexing ===")
    build_faiss_index(embed_dir)

    if not skip_graph and _ollama_reachable():
        logging.info("=== 6. Entity Extraction (Ollama) ===")
        process_extractions(chunked_dir, graph_dir)

        logging.info("=== 7. Graph Construction (NetworkX) ===")
        build_graph(graph_dir)

        logging.info("=== 8. Community Detection (Louvain) ===")
        detect_communities(graph_dir)

        logging.info("=== 9. Community Summarization ===")
        process_community_summaries(graph_dir)
    else:
        logging.info("Skipping Ollama graph/community stages (skip_graph=%s).", skip_graph)

    logging.info("Pipeline Complete for tenant '%s'!", tenant_id)
    return {"tenant_id": tenant_id, "skipped": False}


def _cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the unified Company Brain ingestion pipeline.")
    parser.add_argument("--tenant", default=DEFAULT_TENANT_ID, help="Tenant ID to ingest (default: tenant_1)")
    parser.add_argument("--skip-graph", action="store_true", help="Skip Ollama entity/graph/community steps.")
    parser.add_argument("--force", action="store_true", help="Force full re-index even if manifest hashes match.")
    args = parser.parse_args(argv)
    run_pipeline(tenant_id=args.tenant, skip_graph=args.skip_graph, force=args.force)
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())
