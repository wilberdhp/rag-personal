"""Modelos ORM SQLAlchemy.

Fase 1: sin tablas de dominio.
Fase 2: Document, Chunk e IngestionJob (migración Alembic 0001).
Fase 3: Conversation, Message, SearchHistory + índice FTS5 chunks_fts (0002).
Fase 4: UserSettings (sobrescrituras de configuración persistidas, 0003).
Fase 5: ObsidianVault y ObsidianNote (integración con la bóveda, 0004).
Fase 6: ImageAsset (activos visuales con OCR y descripción de visión, 0005).
Fase 7: Subject, StudyPlan, StudyTopic, StudySummary, Flashcard, ReviewEvent,
Quiz, QuizQuestion y QuizAttempt (plataforma de estudio, 0006 — §13/§17).
Fase 8: KnowledgeConcept y KnowledgeRelation (mapa de conocimientos, 0007 —
§14/§17: relaciones con origen declarado y aprobación de las sugeridas por IA).
Fase 9: RagEvalCase, RagEvalRun y BenchmarkResult (optimización y estabilidad,
0008 — §21/§22: evaluación del RAG con hit@k/MRR y mediciones reales).
"""

from app.models.base import Base
from app.models.conversation import Conversation, Message
from app.models.document import Chunk, Document, utcnow
from app.models.images import ImageAsset
from app.models.ingestion import IngestionJob
from app.models.maintenance import BenchmarkResult, RagEvalCase, RagEvalRun
from app.models.knowledge_graph import KnowledgeConcept, KnowledgeRelation
from app.models.obsidian import ObsidianNote, ObsidianVault
from app.models.search import SearchHistory
from app.models.settings import UserSettings
from app.models.study import (
    Flashcard,
    Quiz,
    QuizAttempt,
    QuizQuestion,
    ReviewEvent,
    StudyPlan,
    StudySummary,
    StudyTopic,
    Subject,
)

__all__ = [
    "Base",
    "Chunk",
    "Conversation",
    "Document",
    "Flashcard",
    "ImageAsset",
    "IngestionJob",
    "KnowledgeConcept",
    "KnowledgeRelation",
    "BenchmarkResult",
    "Message",
    "ObsidianNote",
    "RagEvalCase",
    "RagEvalRun",
    "ObsidianVault",
    "Quiz",
    "QuizAttempt",
    "QuizQuestion",
    "ReviewEvent",
    "SearchHistory",
    "StudyPlan",
    "StudySummary",
    "StudyTopic",
    "Subject",
    "UserSettings",
    "utcnow",
]
