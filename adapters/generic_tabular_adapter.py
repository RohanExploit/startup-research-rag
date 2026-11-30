"""Generic tabular adapter for CSV, XLSX, and Markdown pipe tables (Feature #11).

Supports:
  - Student exam CSV/XLSX rosters (maps roll_no, name, sgpa, result/status, subject_code, grade)
    directly into canonical DuckDB `students`, `student_subjects`, and `needs_review` tables
    and rebuilds `analytics.duckdb` (`exam_results`).
  - General Markdown pipe tables (e.g. fee schedules) into DuckDB `generic_tables` plus
    clean Markdown preservation for hybrid BM25/FAISS retrieval.
"""

from __future__ import annotations

import csv
import io
import json
import logging
from pathlib import Path
import re
from typing import Any

import duckdb

from models.grades import GRADE_POINTS

logger = logging.getLogger(__name__)


def _norm_col(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (name or "").strip().lower()).strip("_")


def _parse_markdown_tables(text: str) -> list[list[dict[str, str]]]:
    """Extract all GFM pipe tables from Markdown text as lists of row dicts."""
    lines = text.splitlines()
    tables: list[list[dict[str, str]]] = []
    i = 0
    while i < len(lines) - 1:
        line = lines[i].strip()
        nxt = lines[i + 1].strip()
        if line.startswith("|") and nxt.startswith("|") and re.match(r"^\|[\s:\-\|]+\|$", nxt):
            headers = [c.strip() for c in line.strip("|").split("|")]
            i += 2
            rows: list[dict[str, str]] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                vals = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if len(vals) == len(headers):
                    rows.append(dict(zip(headers, vals)))
                i += 1
            if rows:
                tables.append(rows)
        else:
            i += 1
    return tables


def _read_rows(file_path: Path) -> list[dict[str, Any]]:
    suffix = file_path.suffix.lower()
    if suffix == ".csv":
        text = file_path.read_text(encoding="utf-8", errors="replace")
        reader = csv.DictReader(io.StringIO(text))
        return [dict(r) for r in reader if any((v or "").strip() for v in r.values())]
    if suffix == ".xlsx":
        try:
            import openpyxl

            wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
            ws = wb.active
            rows_iter = ws.iter_rows(values_only=True)
            headers = [str(h or "").strip() for h in next(rows_iter, ())]
            out = []
            for row in rows_iter:
                if any(v is not None and str(v).strip() for v in row):
                    out.append({headers[i]: ("" if row[i] is None else str(row[i]).strip()) for i in range(min(len(headers), len(row)))})
            wb.close()
            return out
        except Exception as exc:
            logger.warning("Failed to read XLSX %s: %s", file_path, exc)
            return []
    if suffix == ".md":
        text = file_path.read_text(encoding="utf-8", errors="replace")
        tables = _parse_markdown_tables(text)
        return [row for tbl in tables for row in tbl]
    return []


class GenericTabularAdapter:
    name: str = "generic_tabular"

    def can_handle(self, file_path: Path) -> bool:
        p = Path(file_path)
        if p.suffix.lower() in (".csv", ".xlsx"):
            return True
        if p.suffix.lower() == ".md":
            try:
                return bool(_parse_markdown_tables(p.read_text(encoding="utf-8", errors="replace")))
            except OSError:
                return False
        return False

    def extract_records(
        self, file_path: Path
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        raw_rows = _read_rows(Path(file_path))
        valid: list[dict[str, Any]] = []
        review: list[dict[str, Any]] = []

        for row in raw_rows:
            norm = {_norm_col(k): ("" if v is None else str(v).strip()) for k, v in row.items()}
            roll = norm.get("roll_no") or norm.get("roll") or norm.get("roll_number") or norm.get("prn")
            name = norm.get("name") or norm.get("student_name")
            if roll:
                sgpa_raw = norm.get("sgpa") or norm.get("gpa") or norm.get("cgpa") or ""
                try:
                    sgpa = float(sgpa_raw) if sgpa_raw else None
                except ValueError:
                    sgpa = None
                result_raw = (norm.get("result") or norm.get("status") or "").upper()
                grade = (norm.get("grade") or "").upper()
                if not result_raw:
                    result_raw = "FAIL" if grade == "FF" else "PASS"
                elif "FAIL" in result_raw:
                    result_raw = "FAIL"
                elif "PASS" in result_raw:
                    result_raw = "PASS"

                rec = {
                    "kind": "student",
                    "roll_no": roll,
                    "name": name or f"Student {roll}",
                    "sgpa": sgpa,
                    "result": result_raw,
                    "subject_code": (norm.get("subject_code") or norm.get("subject") or norm.get("paper") or "GEN101").upper(),
                    "credit": int(float(norm.get("credit") or norm.get("credits") or 4)),
                    "grade": grade or ("FF" if result_raw == "FAIL" else "AA"),
                }
                if sgpa is not None and (sgpa < 0 or sgpa > 10.0):
                    review.append({
                        "roll_no": roll,
                        "name": rec["name"],
                        "flags": ["SGPA_OUT_OF_RANGE"],
                        "gap": abs(sgpa - 10.0),
                        "derived_max": 10.0,
                        "raw_block": json.dumps(row),
                    })
                else:
                    valid.append(rec)
            else:
                valid.append({"kind": "generic", "source_file": Path(file_path).name, "row": row})

        return valid, review

    def ingest_to_tenant(self, file_path: Path, tenant_dir: Path) -> dict[str, int]:
        """Extract records from file_path and upsert into tenant's tabular.duckdb."""
        valid, review = self.extract_records(file_path)
        student_rows = [r for r in valid if r.get("kind") == "student"]
        generic_rows = [r for r in valid if r.get("kind") == "generic"]

        if not student_rows and not review and not generic_rows:
            return {"students": 0, "review": 0, "generic": 0}

        tenant_dir = Path(tenant_dir)
        tenant_dir.mkdir(parents=True, exist_ok=True)
        db_path = tenant_dir / "tabular.duckdb"
        con = duckdb.connect(str(db_path))
        try:
            con.execute("""
                CREATE TABLE IF NOT EXISTS students (
                    roll_no VARCHAR PRIMARY KEY,
                    name VARCHAR,
                    sgpa DOUBLE,
                    estimated_sgpa DOUBLE,
                    total_marks INTEGER,
                    result VARCHAR,
                    is_supply BOOLEAN,
                    seat_cancelled BOOLEAN
                )
            """)
            con.execute("""
                CREATE TABLE IF NOT EXISTS student_subjects (
                    roll_no VARCHAR,
                    subject_code VARCHAR,
                    credit INTEGER,
                    grade VARCHAR,
                    grade_point DOUBLE,
                    raw_grade_string VARCHAR
                )
            """)
            con.execute("""
                CREATE TABLE IF NOT EXISTS needs_review (
                    roll_no VARCHAR,
                    name VARCHAR,
                    flags VARCHAR,
                    gap DOUBLE,
                    derived_max DOUBLE,
                    raw_block VARCHAR
                )
            """)
            con.execute("""
                CREATE TABLE IF NOT EXISTS generic_tables (
                    source_file VARCHAR,
                    row_json VARCHAR
                )
            """)

            seen_students: dict[str, dict[str, Any]] = {}
            for r in student_rows:
                seen_students[r["roll_no"]] = r
                gp = float(GRADE_POINTS.get(r["grade"], 0.0)) * int(r["credit"])
                con.execute(
                    "DELETE FROM student_subjects WHERE roll_no = ? AND subject_code = ?",
                    (r["roll_no"], r["subject_code"]),
                )
                con.execute(
                    "INSERT INTO student_subjects VALUES (?, ?, ?, ?, ?, ?)",
                    (r["roll_no"], r["subject_code"], r["credit"], r["grade"], gp, f"{r['credit']} {r['grade']}"),
                )

            for roll, r in seen_students.items():
                con.execute("DELETE FROM students WHERE roll_no = ?", (roll,))
                con.execute(
                    "INSERT INTO students VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (roll, r["name"], r["sgpa"], r["sgpa"], None, r["result"], False, False),
                )

            for rev in review:
                con.execute(
                    "INSERT INTO needs_review VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        rev["roll_no"],
                        rev["name"],
                        json.dumps(rev["flags"]),
                        rev["gap"],
                        rev["derived_max"],
                        rev["raw_block"],
                    ),
                )

            for g in generic_rows:
                con.execute(
                    "INSERT INTO generic_tables VALUES (?, ?)",
                    (g["source_file"], json.dumps(g["row"])),
                )
        finally:
            con.close()

        # Rebuild analytics.duckdb whenever student rows were ingested
        if student_rows:
            try:
                from ingestion.build_exam_results import build_exam_results

                build_exam_results(tenant_dir.name)
            except Exception as exc:
                logger.warning("Failed to rebuild analytics.duckdb for %s: %s", tenant_dir.name, exc)

        return {"students": len(seen_students), "review": len(review), "generic": len(generic_rows)}
