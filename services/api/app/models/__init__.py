"""Modelos ORM SQLAlchemy.

Fase 1: sin tablas de dominio.
Fase 2: Document, Chunk e IngestionJob (migración Alembic 0001).
Fase 3: Conversation, Message, SearchHistory + índice FTS5 chunks_fts (0002).
Fase 4: UserSettings (sobrescrituras de configuración persistidas, 0003).
Fase 5: ObsidianVault y ObsidianNote (integración con la bóveda, 0004).
Fase 6: ImageAsset (activos visuales con OCR y descripción de visión, 0005).
Fases siguientes: Subject, StudyPlan, StudyTopic, Flashcard, ReviewEvent,
Quiz, QuizQuestion, QuizAttempt y KnowledgeConcept según especificación
(sección 17).
"""

from app.models.base import Base
from app.models.conversation import Conversation, Message
from app.models.document import Chunk, Document, utcnow
from app.models.images import ImageAsset
from app.models.ingestion import IngestionJob
from app.models.obsidian import ObsidianNote, ObsidianVault
from app.models.search import SearchHistory
from app.models.settings import UserSettings

__all__ = [
    "Base",
    "Chunk",
    "Conversation",
    "Document",
    "ImageAsset",
    "IngestionJob",
    "Message",
    "ObsidianNote",
    "ObsidianVault",
    "SearchHistory",
    "UserSettings",
    "utcnow",
]
