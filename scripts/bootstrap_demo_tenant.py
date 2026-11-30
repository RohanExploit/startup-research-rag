#!/usr/bin/env python3
"""Bootstrap the reproducible `demo_college` tenant from committed `corpus/out/` PDFs.

Copies committed institutional PDFs into `data/tenants/<tenant>/raw/` and runs
the unified ingestion pipeline (`pipeline.py`) to build canonical `manifest.db`,
FAISS vector index, and SQLite FTS5 `bm25.sqlite`.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import config
from pipeline import run_pipeline


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Bootstrap demo_college tenant from committed corpus/out/ PDFs."
    )
    parser.add_argument(
        "--tenant",
        default="demo_college",
        help="Target tenant ID (default: demo_college)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional max number of PDFs to copy from corpus/out/ (for fast smoke runs).",
    )
    parser.add_argument(
        "--skip-graph",
        action="store_true",
        default=True,
        help="Skip Ollama-dependent entity/community steps during offline bootstrap (default: True).",
    )
    args = parser.parse_args(argv)

    corpus_dir = PROJECT_ROOT / "corpus" / "out"
    if not corpus_dir.is_dir():
        print(f"Error: corpus directory not found: {corpus_dir}", file=sys.stderr)
        return 1

    pdfs = sorted(corpus_dir.glob("*.pdf"))
    if args.limit is not None and args.limit > 0:
        pdfs = pdfs[: args.limit]
    if not pdfs:
        print(f"Error: no PDFs found in {corpus_dir}", file=sys.stderr)
        return 1

    tdir = config.tenant_dir(args.tenant)
    raw_dir = tdir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    copied = 0
    for pdf in pdfs:
        dst = raw_dir / pdf.name
        if not dst.exists() or dst.stat().st_size != pdf.stat().st_size:
            shutil.copy2(pdf, dst)
            copied += 1

    print(f"Prepared {len(pdfs)} PDFs ({copied} copied) in {raw_dir}")
    run_pipeline(tenant_id=args.tenant, skip_graph=args.skip_graph)
    print(f"Bootstrapped tenant '{args.tenant}' at {tdir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
