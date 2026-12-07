"""Pruebas del parser de Markdown y de la detección de idioma (Fase 2)."""

from __future__ import annotations

from app.ingestion.chunking.chunker import estimate_tokens
from app.ingestion.parsers.language import detect_language
from app.ingestion.parsers.markdown_parser import MarkdownParser

SPANISH = (
    "La física estudia la materia y la energía. Este tema es muy importante "
    "para el examen y para la práctica con los conceptos de la clase. "
    "Donde la materia se organiza aparecen las propiedades de los sistemas. "
    "Por ejemplo, la energía cinética depende de la masa y de la velocidad. "
)
ENGLISH = (
    "The study of physics covers matter and energy. This is the most important "
    "chapter of the book and it is part of the course for the final exam. "
    "The examples in this section are part of the practice set for students. "
)


def test_markdown_headings_title_and_blocks() -> None:
    parsed = MarkdownParser().parse(
        "# Título principal\n\nPárrafo inicial del documento.\n\n## Sección dos\n\nOtro párrafo.\n"
    )
    assert parsed.title == "Título principal"
    types = [(b.type, b.level) for b in parsed.blocks]
    assert ("heading", 1) in types and ("heading", 2) in types
    assert parsed.blocks[0].type == "heading"
    assert parsed.blocks[1].type == "paragraph"


def test_markdown_tables_and_code() -> None:
    parsed = MarkdownParser().parse(
        "# Nota\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n```python\nx = 1\n```\n"
    )
    table = [b for b in parsed.blocks if b.type == "table"]
    code = [b for b in parsed.blocks if b.type == "code"]
    assert len(table) == 1
    assert "a | b" in table[0].text and "|---|" not in table[0].text  # separador fuera
    assert code[0].text == "x = 1"


def test_markdown_unclosed_code_fence_is_kept() -> None:
    parsed = MarkdownParser().parse("# Nota\n\n```\ncódigo sin cerrar\n")
    code = [b for b in parsed.blocks if b.type == "code"]
    assert len(code) == 1 and "sin cerrar" in code[0].text


def test_language_detection() -> None:
    assert detect_language(SPANISH * 3) == "es"
    assert detect_language(ENGLISH * 3) == "en"
    assert detect_language("pocos datos") is None


def test_estimate_tokens() -> None:
    assert estimate_tokens("") == 1
    assert estimate_tokens("a" * 400) == 100  # ~4 caracteres por token
