"""Pluggable source adapters for Company Brain ingestion."""

from adapters.base import SourceAdapter
from adapters.generic_tabular_adapter import GenericTabularAdapter
from adapters.result_pdf_adapter import DBATUResultPDFAdapter

__all__ = ["SourceAdapter", "GenericTabularAdapter", "DBATUResultPDFAdapter"]
