"""Esquemas de búsqueda (Fase 3)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class SearchRequest(BaseModel):
    """Petición de búsqueda (híbrida por defecto según configuración)."""

    query: str = Field(min_length=1, max_length=1000)
    subject: str | None = None
    document_id: str | None = None
    format: Literal["pdf", "markdown"] | None = None
    content_type: Literal["text", "table", "code"] | None = None
    top_k: int | None = Field(default=None, ge=1, le=50)


class SearchHitOut(BaseModel):
    """Fragmento recuperado con sus metadatos de cita."""

    chunk_id: str
    document_id: str
    document_title: str
    content: str
    chapter: str | None = None
    section: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    content_type: str = "text"
    subject: str | None = None
    format: str | None = None
    file_path: str | None = None
    score: float = 0.0
    score_semantic: float | None = None
    score_lexical: float | None = None
    sources: list[str] = []


class SearchResponse(BaseModel):
    query: str
    mode_used: Literal["hybrid", "semantic", "lexical", "none"]
    total: int
    took_ms: float
    warnings: list[str] = []
    items: list[SearchHitOut]


class SearchHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    query: str
    mode_used: str | None = None
    filters: str | None = None
    results_count: int
    created_at: datetime
