"""Modelos ORM SQLAlchemy.

Fase 1: sin tablas de dominio.
Fase 2: Document, Chunk e IngestionJob (migración Alembic 0001).
Fases siguientes: Conversation, Message, Subject, StudyPlan, StudyTopic,
Flashcard, ReviewEvent, Quiz, QuizQuestion, QuizAttempt, UserSettings,
ObsidianVault y KnowledgeConcept según especificación (sección 17).
"""

from app.models.base import Base
from app.models.document import Chunk, Document, utcnow
from app.models.ingestion import IngestionJob

__all__ = ["Base", "Chunk", "Document", "IngestionJob", "utcnow"]
