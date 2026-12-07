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
    """Petición de chat; ``mode`` distingue Biblioteca de Aprendizaje (§10).

    En modo «aprendizaje» (tutor personal, §13.B) se pueden indicar la
    modalidad de tutoría y el nivel de conocimiento del usuario.
    """

    message: str = Field(min_length=1, max_length=8000)
    conversation_id: str | None = None
    mode: Literal["biblioteca", "aprendizaje"] = "biblioteca"
    subject: str | None = None
    document_ids: list[str] = Field(default_factory=list, max_length=20)
    top_k: int | None = Field(default=None, ge=1, le=50)
    # Fase 7 (§13.B): modalidad de tutoría y nivel declarado por el usuario
    tutor_mode: Literal[
        "simple", "technical", "step_by_step", "socratic", "problem_solving", "exam_prep", "review"
    ] = "simple"
    knowledge_level: Literal["beginner", "intermediate", "advanced"] = "beginner"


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
