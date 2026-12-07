"""Pruebas del chunking estructural (Fase 2, sección 8 de la especificación)."""

from __future__ import annotations

from app.ingestion.chunking.chunker import StructuralChunker, estimate_tokens
from app.ingestion.parsers.markdown_parser import MarkdownParser

SPANISH = (
    "La física estudia la materia y la energía con detalle. Este tema es muy "
    "importante para el examen y para la práctica de los conceptos. "
    "Donde la materia se organiza aparecen las propiedades de los sistemas. "
)
PARAGRAPH = SPANISH * 4  # ~350 tokens por párrafo con la estimación 4 chars/token


def _chunks(content: str, size: int = 512, overlap: int = 80):
    return StructuralChunker(size, overlap).chunk(MarkdownParser().parse(content))


def test_structure_chapter_section_and_heading_path() -> None:
    drafts = _chunks(
        "# Capítulo uno\n\nPárrafo de introducción del capítulo.\n\n"
        "## Sección primera\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n"
        "```python\nx = 1\n```"
    )
    texts = [d for d in drafts if d.content_type == "text"]
    tables = [d for d in drafts if d.content_type == "table"]
    codes = [d for d in drafts if d.content_type == "code"]

    assert texts[0].chapter == "Capítulo uno"
    assert texts[0].section is None
    assert texts[0].content.startswith("Capítulo uno")  # el encabezado abre el fragmento

    assert len(tables) == 1 and len(codes) == 1
    assert tables[0].chapter == "Capítulo uno"
    assert tables[0].section == "Sección primera"
    assert tables[0].heading_path == "Capítulo uno > Sección primera"
    assert codes[0].content == "x = 1"


def test_token_limit_respected_with_overlap() -> None:
    content = "# Tema\n\n" + "\n\n".join(PARAGRAPH for _ in range(6))
    size, overlap = 512, 80
    drafts = _chunks(content, size=size, overlap=overlap)
    text_drafts = [d for d in drafts if d.content_type == "text"]
    assert len(text_drafts) >= 3
    for draft in text_drafts:
        assert draft.token_count <= size, "ningún fragmento de texto supera el límite"

    # solapamiento: el siguiente fragmento arranca con la cola del anterior
    tail = StructuralChunker(size, overlap)._tail(text_drafts[0].content)
    assert tail and text_drafts[1].content.startswith(tail)

    # sin solapamiento los fragmentos no comparten texto
    no_overlap = _chunks(content, size=size, overlap=0)
    texts_no_overlap = [d for d in no_overlap if d.content_type == "text"]
    assert not texts_no_overlap[1].content.startswith(texts_no_overlap[0].content[-60:])


def test_tables_are_atomic_even_if_oversized() -> None:
    big_table = "| col |\n|---|\n" + "\n".join(f"| fila {i} {'x' * 50} |" for i in range(60))
    drafts = _chunks(f"# Tablas\n\n{big_table}", size=256)
    tables = [d for d in drafts if d.content_type == "table"]
    assert len(tables) == 1  # nunca se parte
    assert tables[0].token_count > 256  # aunque exceda el límite


def test_oversized_paragraph_split_by_sentences() -> None:
    giant = " ".join(
        "La física estudia los sistemas y sus propiedades con rigor conceptual."
        for _ in range(120)
    )
    drafts = _chunks(f"# Tema\n\n{giant}", size=256, overlap=0)
    texts = [d for d in drafts if d.content_type == "text"]
    assert len(texts) > 1
    for draft in texts:
        assert draft.token_count <= 256  # la división por frases respeta el límite


def test_empty_document_yields_no_chunks() -> None:
    assert _chunks("\n\n   \n") == []
