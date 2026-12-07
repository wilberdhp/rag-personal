"""Pruebas del extractor PDF con PyMuPDF (Fase 2)."""

from __future__ import annotations

import pytest

from app.ingestion.chunking.chunker import StructuralChunker
from app.ingestion.extractors.pdf_pymupdf import PdfExtractionError, PyMuPdfExtractor


def test_extract_pdf_metadata_headings_and_pages(make_pdf) -> None:
    path = make_pdf(name="libro.pdf", pages=2)
    parsed = PyMuPdfExtractor().parse(path)

    assert parsed.page_count == 2
    assert parsed.title == "Guía de física"
    assert parsed.author == "Prof. García"
    assert parsed.language == "es"
    assert parsed.extractor == "pymupdf"

    headings = [b for b in parsed.blocks if b.type == "heading"]
    assert any(b.text == "La energía y la materia" and b.page == 1 for b in headings)
    assert any(b.text == "Ejercicios" and b.page == 2 for b in headings)

    paragraphs = [b for b in parsed.blocks if b.type == "paragraph"]
    assert paragraphs and all(b.page in (1, 2) for b in paragraphs)


def test_pdf_chunks_preserve_pages(make_pdf) -> None:
    path = make_pdf(name="libro.pdf", pages=3)
    parsed = PyMuPdfExtractor().parse(path)
    drafts = StructuralChunker(512, 80).chunk(parsed)
    text_drafts = [d for d in drafts if d.content_type == "text"]
    assert text_drafts
    for draft in text_drafts:
        assert draft.page_start is not None
        assert draft.page_start <= draft.page_end
        assert 1 <= draft.page_start <= 3
    # el capítulo de la primera página quedó registrado
    assert any(d.chapter == "La energía y la materia" for d in text_drafts)


def test_corrupt_pdf_raises_comprehensible_error(make_corrupt_pdf) -> None:
    path = make_corrupt_pdf()
    with pytest.raises(PdfExtractionError) as excinfo:
        PyMuPdfExtractor().parse(path)
    assert "PDF" in str(excinfo.value)
