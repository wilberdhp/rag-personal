"""Esquemas de la biblioteca documental (Fase 2)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.schemas.ingestion import JobOut


class DocumentOut(BaseModel):
    """Documento de la biblioteca (sección 7 de la especificación)."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    original_name: str
    format: str
    author: str | None = None
    language: str | None = None
    subject: str | None = None
    original_path: str
    sha256: str
    size_bytes: int
    page_count: int | None = None
    status: str
    error_message: str | None = None
    imported_at: datetime
    file_modified_at: datetime | None = None
    processed_at: datetime | None = None
    chunks_count: int = 0
    # Identidad de indexación (Fase 3): modelo usado y config de la colección
    embedding_model: str | None = None
    indexing_config: str | None = None


class DocumentDetail(DocumentOut):
    """Detalle con estadísticas de fragmentos."""

    total_tokens: int = 0


class ChunkOut(BaseModel):
    """Fragmento con su ubicación estructural (citas verificables)."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    seq: int
    content: str
    content_type: str
    token_count: int
    page_start: int | None = None
    page_end: int | None = None
    chapter: str | None = None
    section: str | None = None
    heading_path: str | None = None
    qdrant_point_id: str | None = None
    indexed_at: datetime | None = None


class PaginatedDocuments(BaseModel):
    items: list[DocumentOut]
    total: int
    limit: int
    offset: int


class PaginatedChunks(BaseModel):
    items: list[ChunkOut]
    total: int
    limit: int
    offset: int


class DeleteResult(BaseModel):
    document_id: str
    chunks_deleted: int
    file_deleted: bool
    index_cleared: bool = True
    index_note: str | None = None
    message: str


class ImportResult(BaseModel):
    """Resultado por archivo de una importación."""

    status: Literal["created", "duplicate", "error"]
    message: str
    document: DocumentOut | None = None
    job: JobOut | None = None
    existing_document_id: str | None = None


class ImportResponse(BaseModel):
    results: list[ImportResult]
