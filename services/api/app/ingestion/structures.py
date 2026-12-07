"""Estructuras de datos compartidas del pipeline de ingesta (Fase 2).

Contrato interno entre parsers, extractores y el chunker: cualquier formato
nuevo (EPUB, DOCX, HTML...) produce estas mismas estructuras, así que el resto
del pipeline no cambia.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

BlockType = Literal["heading", "paragraph", "table", "code"]
ChunkType = Literal["text", "table", "code"]


@dataclass
class Block:
    """Bloque de contenido con nivel de encabezado y página de origen si existen."""

    type: BlockType
    text: str
    level: int | None = None  # solo headings (1..6)
    page: int | None = None   # 1-based; None cuando el formato no lo permite (Markdown)


@dataclass
class ParsedDocument:
    """Resultado de la extracción de un documento."""

    title: str | None = None
    author: str | None = None
    language: str | None = None
    page_count: int | None = None
    blocks: list[Block] = field(default_factory=list)
    extractor: str = ""  # trazabilidad: parser/extractor usado


@dataclass
class ChunkDraft:
    """Fragmento calculado antes de persistirse en SQLite."""

    content: str
    token_count: int
    content_type: ChunkType = "text"
    page_start: int | None = None
    page_end: int | None = None
    chapter: str | None = None
    section: str | None = None
    heading_path: str | None = None
