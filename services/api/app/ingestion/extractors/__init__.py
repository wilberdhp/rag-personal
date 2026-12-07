"""Fábrica de extractores PDF (Fase 2).

Prioridad según especificación (sección 8): Docling cuando su soporte para el
formato sea adecuado y esté instalado; PyMuPDF como respaldo verificado.
"""

from __future__ import annotations

from app.ingestion.extractors.base import PdfExtractionError, PdfExtractor
from app.ingestion.extractors.pdf_docling import DoclingExtractor, docling_available
from app.ingestion.extractors.pdf_pymupdf import PyMuPdfExtractor

__all__ = [
    "DoclingExtractor",
    "PdfExtractionError",
    "PdfExtractor",
    "PyMuPdfExtractor",
    "docling_available",
    "get_pdf_extractor",
]


def get_pdf_extractor() -> PdfExtractor:
    """Devuelve el extractor activo según el entorno instalado."""
    if docling_available():
        return DoclingExtractor()
    return PyMuPdfExtractor()
