"""Extractor PDF con PyMuPDF: páginas, encabezados por tamaño de fuente y tablas.

Respaldo ligero incluido en las dependencias base (la especificación permite
PyMuPDF "cuando sea apropiado para extracción y operaciones PDF"). Conserva el
número de página por bloque, imprescindible para las citas verificables.
Cualquier fallo se convierte en ``PdfExtractionError`` con mensaje comprensible.
"""

from __future__ import annotations

import statistics
from pathlib import Path

import pymupdf

from app.ingestion.extractors.base import PdfExtractionError
from app.ingestion.structures import Block, ParsedDocument
from app.ingestion.parsers.language import detect_language

# Un bloque es encabezado si su fuente supera claramente la mediana del documento
_HEADING_RATIO = 1.18
_MAX_HEADING_CHARS = 300


class PyMuPdfExtractor:
    """Extractor determinista y rápido basado en PyMuPDF."""

    name = "pymupdf"

    def parse(self, path: str | Path) -> ParsedDocument:
        try:
            doc = pymupdf.open(path)
        except Exception as exc:
            raise PdfExtractionError(
                f"No se pudo abrir el PDF ({type(exc).__name__}); puede estar dañado."
            ) from exc
        try:
            return self._extract(doc)
        except PdfExtractionError:
            raise
        except Exception as exc:
            raise PdfExtractionError(
                f"No se pudo extraer el contenido del PDF: {type(exc).__name__}."
            ) from exc
        finally:
            doc.close()

    def _extract(self, doc: pymupdf.Document) -> ParsedDocument:
        if doc.needs_pass:
            raise PdfExtractionError("El PDF está protegido con contraseña; no se puede procesar.")

        sizes: list[float] = []
        for page in doc:
            for block in page.get_text("dict")["blocks"]:
                if block.get("type") != 0:
                    continue
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        if span.get("text", "").strip():
                            sizes.append(round(float(span["size"]), 1))

        median = statistics.median(sizes) if sizes else 10.0
        big_sizes = sorted({s for s in sizes if s >= median * _HEADING_RATIO}, reverse=True)
        level_of = {size: rank + 1 for rank, size in enumerate(big_sizes[:4])}

        blocks: list[Block] = []
        for page in doc:
            page_no = page.number + 1
            table_texts: list[str] = []
            table_rects: list[pymupdf.Rect] = []
            try:
                tables = page.find_tables()
            except Exception:
                tables = None
            if tables is not None:
                for table in tables.tables:
                    try:
                        txt = table.to_markdown()
                    except Exception:
                        txt = "\n".join(
                            "\t".join(str(cell) for cell in row) for row in table.extract()
                        )
                    if txt.strip():
                        table_texts.append(txt.strip())
                    table_rects.append(pymupdf.Rect(table.bbox))

            page_blocks: list[Block] = []
            for block in page.get_text("dict")["blocks"]:
                if block.get("type") != 0:
                    continue
                bbox = pymupdf.Rect(block["bbox"])
                lines = [
                    " ".join(
                        span["text"].strip()
                        for span in line.get("spans", [])
                        if span.get("text", "").strip()
                    )
                    for line in block.get("lines", [])
                ]
                text = "\n".join(line for line in lines if line).strip()
                if not text:
                    continue
                # el texto que cae dentro de una tabla se emite como bloque tabla
                if any(rect.intersects(bbox) for rect in table_rects):
                    continue
                span_sizes = [
                    round(float(span["size"]), 1)
                    for line in block.get("lines", [])
                    for span in line.get("spans", [])
                    if span.get("text", "").strip()
                ]
                max_size = max(span_sizes) if span_sizes else median
                if max_size in level_of and len(text) <= _MAX_HEADING_CHARS:
                    page_blocks.append(
                        Block("heading", text, level=level_of[max_size], page=page_no)
                    )
                else:
                    page_blocks.append(Block("paragraph", text, page=page_no))

            # orden de lectura: texto del bloque y después las tablas de la página
            blocks.extend(page_blocks)
            for txt in table_texts:
                blocks.append(Block("table", txt, page=page_no))

        full_text = "\n".join(b.text for b in blocks if b.type in ("paragraph", "heading"))
        metadata = doc.metadata or {}
        return ParsedDocument(
            title=(metadata.get("title") or None),
            author=(metadata.get("author") or None),
            language=detect_language(full_text),
            page_count=doc.page_count,
            blocks=blocks,
            extractor=self.name,
        )
