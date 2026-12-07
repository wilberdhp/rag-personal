"""Extractor PDF con Docling (opcional, Fase 2).

Se usa automáticamente cuando Docling está instalado (extra ``[docling]``):
es el procesador principal según la especificación, con mejor manejo de tablas
y estructura. Limitación documentada: la ruta Markdown de Docling no conserva
el número de página por bloque, así que las citas de página exactas dependen
del extractor PyMuPDF cuando el documento la requiere.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

from app.ingestion.extractors.base import PdfExtractionError
from app.ingestion.structures import ParsedDocument


def docling_available() -> bool:
    """True si Docling está instalado en el entorno actual."""
    return importlib.util.find_spec("docling") is not None


class DoclingExtractor:
    """Adaptador del DocumentConverter de Docling al contrato del pipeline."""

    name = "docling"

    def parse(self, path: str | Path) -> ParsedDocument:
        try:
            from docling.document_converter import DocumentConverter
        except ImportError as exc:  # pragma: no cover - solo sin el extra
            raise PdfExtractionError(
                "Docling no está instalado; instala el extra [docling] o usa el respaldo PyMuPDF."
            ) from exc

        try:
            result = DocumentConverter().convert(str(path))
            markdown = result.document.export_to_markdown()
        except Exception as exc:
            raise PdfExtractionError(
                f"Docling no pudo procesar el documento ({type(exc).__name__})."
            ) from exc

        # El markdown de Docling conserva encabezados y tablas; se reutiliza el parser
        from app.ingestion.parsers.markdown_parser import MarkdownParser

        parsed = MarkdownParser().parse(markdown)
        parsed.extractor = self.name
        parsed.page_count = None  # Docling no expone páginas por bloque en esta ruta
        return parsed
