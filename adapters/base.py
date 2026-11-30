"""Pluggable SourceAdapter protocol for structured institutional ingestion (Feature #11)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class SourceAdapter(Protocol):
    name: str

    def can_handle(self, file_path: Path) -> bool: ...

    def extract_records(
        self, file_path: Path
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Return (valid_records, review_records) extracted from file_path."""
        ...
