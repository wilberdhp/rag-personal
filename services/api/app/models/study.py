"""Dominio de la plataforma de estudio (Fase 7, §13).

Modelos (sección 17): Subject, StudyPlan, StudyTopic, Flashcard, ReviewEvent,
Quiz, QuizQuestion y QuizAttempt. Se añaden StudySummary (resúmenes del
generador, §13.C, con referencias a documento/páginas) y las notas personales
viven en ``StudyTopic.notes`` (§13.A).

Regla de oro (§13.G): las estadísticas se calculan SOLO de la actividad real
registrada aquí; nada se inventa.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base
from app.models.document import utcnow


def _id() -> str:
    return uuid.uuid4().hex


class Subject(Base):
    """Asignatura o área de estudio que agrupa temas, tarjetas y evaluaciones."""

    __tablename__ = "subjects"
    __table_args__ = (UniqueConstraint("name", name="uq_subject_name"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    color: Mapped[str | None] = mapped_column(String(16), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    topics: Mapped[list["StudyTopic"]] = relationship(back_populates="subject")
    flashcards: Mapped[list["Flashcard"]] = relationship(back_populates="subject")


class StudyTopic(Base):
    """Tema de estudio: pendiente → en curso → completado (§13.A/F).

    ``document_id`` lo vincula a la biblioteca cuando procede; ``notes``
    guarda las notas personales; ``position`` ordena la ruta a la que pertenece.
    """

    __tablename__ = "study_topics"
    __table_args__ = (
        UniqueConstraint("plan_id", "position", name="uq_topic_plan_position"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    subject_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("subjects.id", ondelete="SET NULL"), nullable=True, index=True
    )
    plan_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("study_plans.id", ondelete="CASCADE"), nullable=True, index=True
    )
    document_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(512))
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|in_progress|completed
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)  # notas personales (§13.A)
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    subject: Mapped[Subject | None] = relationship(back_populates="topics")
    plan: Mapped["StudyPlan | None"] = relationship(back_populates="topics")


class StudySummary(Base):
    """Resumen generado (§13.C) con referencias reales al documento y páginas."""

    __tablename__ = "study_summaries"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    document_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(32))  # general|chapter|section|scheme|key_concepts|glossary|comparison|study_guide
    scope: Mapped[str | None] = mapped_column(String(512), nullable=True)  # capítulo/sección pedido
    content: Mapped[str] = mapped_column(Text)
    source_refs: Mapped[list] = mapped_column(JSON, default=list)  # [{document_id, pages:[..], chunk_id}]
    model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class StudyPlan(Base):
    """Ruta de aprendizaje (§13.F): objetivo, previos, recursos y progreso."""

    __tablename__ = "study_plans"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    subject_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("subjects.id", ondelete="SET NULL"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(512))
    goal: Mapped[str | None] = mapped_column(Text, nullable=True)
    prerequisites: Mapped[str | None] = mapped_column(Text, nullable=True)
    resources: Mapped[list] = mapped_column(JSON, default=list)  # [{document_id, note}]
    status: Mapped[str] = mapped_column(String(20), default="active")  # active|completed
    model: Mapped[str | None] = mapped_column(String(128), nullable=True)  # si la generó IA
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    topics: Mapped[list[StudyTopic]] = relationship(
        back_populates="plan", order_by="StudyTopic.position", cascade="all, delete-orphan"
    )


class Flashcard(Base):
    """Tarjeta de memoria (§13.D) con fuente real y estado SM-2."""

    __tablename__ = "flashcards"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    subject_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("subjects.id", ondelete="SET NULL"), nullable=True, index=True
    )
    document_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    chunk_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    topic_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("study_topics.id", ondelete="SET NULL"), nullable=True
    )
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)
    source_refs: Mapped[list] = mapped_column(JSON, default=list)  # [{document_id, pages, chunk_id}]
    difficulty: Mapped[str] = mapped_column(String(20), default="medium")  # easy|medium|hard
    source: Mapped[str] = mapped_column(String(20), default="manual")  # manual|ai
    model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # estado SM-2 (algoritmo de repetición espaciada validado, §13.D)
    ease_factor: Mapped[float] = mapped_column(Float, default=2.5)
    interval_days: Mapped[int] = mapped_column(Integer, default=0)
    repetitions: Mapped[int] = mapped_column(Integer, default=0)
    next_review_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    subject: Mapped[Subject | None] = relationship(back_populates="flashcards")
    reviews: Mapped[list["ReviewEvent"]] = relationship(
        back_populates="flashcard", cascade="all, delete-orphan"
    )


class ReviewEvent(Base):
    """Repaso de una tarjeta (§13.D/G): nota SM-2 y momento real."""

    __tablename__ = "review_events"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    flashcard_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("flashcards.id", ondelete="CASCADE"), index=True
    )
    grade: Mapped[int] = mapped_column(Integer)  # 0-5 (SM-2)
    interval_days: Mapped[int] = mapped_column(Integer)
    ease_factor: Mapped[float] = mapped_column(Float)
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    flashcard: Mapped[Flashcard] = relationship(back_populates="reviews")


class Quiz(Base):
    """Evaluación (§13.E): preguntas variadas y resultados reales."""

    __tablename__ = "quizzes"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    subject_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("subjects.id", ondelete="SET NULL"), nullable=True, index=True
    )
    document_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(512))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(String(20), default="manual")  # manual|ai
    model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    questions: Mapped[list["QuizQuestion"]] = relationship(
        back_populates="quiz", order_by="QuizQuestion.position", cascade="all, delete-orphan"
    )
    attempts: Mapped[list["QuizAttempt"]] = relationship(
        back_populates="quiz", cascade="all, delete-orphan"
    )


class QuizQuestion(Base):
    """Pregunta de evaluación; tipos §13.E con respuesta y explicación."""

    __tablename__ = "quiz_questions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    quiz_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("quizzes.id", ondelete="CASCADE"), index=True
    )
    type: Mapped[str] = mapped_column(String(24))
    # multiple_choice | true_false | short_answer | essay | fill_blank
    prompt: Mapped[str] = mapped_column(Text)
    options: Mapped[list | None] = mapped_column(JSON, nullable=True)  # MC/TF
    answer: Mapped[str] = mapped_column(Text)  # correcta o palabras clave (separadas por ;)
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_refs: Mapped[list] = mapped_column(JSON, default=list)  # [{document_id, pages, chunk_id}]
    position: Mapped[int] = mapped_column(Integer, default=0)
    topic: Mapped[str | None] = mapped_column(String(512), nullable=True)  # para "temas a reforzar"

    quiz: Mapped[Quiz] = relationship(back_populates="questions")


class QuizAttempt(Base):
    """Intento real de una evaluación: respuestas y calificación (§13.E)."""

    __tablename__ = "quiz_attempts"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    quiz_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("quizzes.id", ondelete="CASCADE"), index=True
    )
    answers: Mapped[dict] = mapped_column(JSON, default=dict)  # {question_id: texto}
    score: Mapped[float | None] = mapped_column(Float, nullable=True)  # 0-100
    correct_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    per_question: Mapped[list] = mapped_column(JSON, default=list)  # [{id, correct, explanation, refs}]
    needs_manual_review: Mapped[bool] = mapped_column(Boolean, default=False)  # ensayos sin LLM
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    quiz: Mapped[Quiz] = relationship(back_populates="attempts")
