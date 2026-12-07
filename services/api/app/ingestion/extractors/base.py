"""Protocolo común de extractores PDF (Fase 2).

Docling es el procesador principal según la especificación (sección 8) cuando
está instalado; PyMuPDF es el respaldo ligero incluido por defecto. Ambos
devuelven la estructura común del pipeline y lanzan ``PdfExtractionError`` con
mensajes comprensibles.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

from app.ingestion.structures import ParsedDocument


class PdfExtractionError(Exception):
    """No se pudo extraer el contenido del PDF (mensaje comprensible)."""


@runtime_checkable
class PdfExtractor(Protocol):
    """Contrato que cumple cualquier extractor de PDF."""

    name: str

    def parse(self, path: str | Path) -> ParsedDocument:
        ...
