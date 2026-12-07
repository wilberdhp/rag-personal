"""Esquemas de chat y conversaciones (Fase 3)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class CitationOut(BaseModel):
    """Cita verificable: metadatos reales del fragmento recuperado (§9)."""

    number: int
    chunk_id: str
    document_id: str
    document_title: str
    chapter: str | None = None
    section: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    content_type: str = "text"
    subject: str | None = None
    format: str | None = None
    score: float | None = None


class ChatRequest(BaseModel):
    """Petición de chat; ``mode`` distingue Biblioteca de Aprendizaje (§10)."""

    message: str = Field(min_length=1, max_length=8000)
    conversation_id: str | None = None
    mode: Literal["biblioteca", "aprendizaje"] = "biblioteca"
    subject: str | None = None
    document_ids: list[str] = Field(default_factory=list, max_length=20)
    top_k: int | None = Field(default=None, ge=1, le=50)


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    role: Literal["user", "assistant"]
    content: str
    mode: str | None = None
    citations: list[CitationOut] = []
    model: str | None = None
    created_at: datetime


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    mode: str
    created_at: datetime
    updated_at: datetime
    message_count: int = 0


class ConversationDetail(BaseModel):
    conversation: ConversationOut
    messages: list[MessageOut]
