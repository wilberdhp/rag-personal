"""Esquemas de la plataforma de estudio (Fase 7, §13)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

TUTOR_MODES = ["simple", "technical", "step_by_step", "socratic", "problem_solving", "exam_prep", "review"]
KNOWLEDGE_LEVELS = ["beginner", "intermediate", "advanced"]
SUMMARY_KINDS = ["general", "chapter", "section", "scheme", "key_concepts", "glossary", "comparison", "study_guide"]
QUESTION_TYPES = ["multiple_choice", "true_false", "short_answer", "essay", "fill_blank"]
GRADE_LABELS = ["again", "hard", "good", "easy"]


class SubjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    description: str | None
    color: str | None
    created_at: datetime | None = None


class SubjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    color: str | None = None


class TopicOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    subject_id: str | None
    plan_id: str | None
    document_id: str | None
    title: str
    status: str
    notes: str | None
    position: int
    completed_at: datetime | None = None


class TopicCreate(BaseModel):
    subject_id: str | None = None
    document_id: str | None = None
    title: str = Field(min_length=1, max_length=512)
    notes: str | None = None


class TopicPatch(BaseModel):
    """Estado (§13.A: pendiente/en curso/completado) y notas personales."""

    status: str | None = Field(default=None, pattern="^(pending|in_progress|completed)$")
    notes: str | None = None


class SummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    kind: str
    scope: str | None
    content: str
    source_refs: list
    model: str | None
    created_at: datetime | None = None


class SummaryRequest(BaseModel):
    document_id: str
    kind: str
    scope: str | None = Field(default=None, max_length=512)


class FlashcardOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    subject_id: str | None
    document_id: str | None
    topic_id: str | None
    question: str
    answer: str
    source_refs: list
    difficulty: str
    source: str
    model: str | None
    ease_factor: float
    interval_days: int
    repetitions: int
    next_review_at: datetime | None = None
    created_at: datetime | None = None


class FlashcardCreate(BaseModel):
    subject_id: str | None = None
    document_id: str | None = None
    question: str = Field(min_length=1)
    answer: str = Field(min_length=1)
    difficulty: str = Field(default="medium", pattern="^(easy|medium|hard)$")


class FlashcardGenerateRequest(BaseModel):
    document_id: str
    count: int = Field(default=8, ge=1, le=30)
    subject_id: str | None = None


class ReviewRequest(BaseModel):
    grade: str  # again|hard|good|easy (SM-2)


class ReviewResult(BaseModel):
    flashcard_id: str
    grade_label: str
    grade_value: int
    interval_days: int
    ease_factor: float
    repetitions: int
    next_review_at: datetime


class QuizQuestionOut(BaseModel):
    """Pregunta para responder; la respuesta correcta nunca se expone aquí."""

    id: str
    type: str
    prompt: str
    options: list | None
    position: int
    topic: str | None


class QuizOut(BaseModel):
    id: str
    subject_id: str | None
    document_id: str | None
    title: str
    description: str | None
    source: str
    model: str | None
    created_at: datetime | None = None
    questions: list[QuizQuestionOut] = []
    attempts_count: int = 0
    last_score: float | None = None


class QuizGenerateRequest(BaseModel):
    document_id: str
    count: int = Field(default=6, ge=1, le=20)
    types: list[str] = Field(default_factory=list)
    subject_id: str | None = None
    title: str | None = Field(default=None, max_length=512)


class AttemptOut(BaseModel):
    id: str
    quiz_id: str
    started_at: datetime | None = None
    finished_at: datetime | None = None
    score: float | None
    needs_manual_review: bool


class AttemptSubmit(BaseModel):
    answers: dict[str, str]


class AttemptResult(BaseModel):
    """Resultado (§13.E): calificación, aciertos, errores explicados y refuerzo."""

    attempt_id: str
    score: float | None
    correct_count: int
    total_count: int
    needs_manual_review: bool
    per_question: list[dict]
    reinforcement_topics: list[dict]


class PlanTopicOut(BaseModel):
    id: str
    title: str
    status: str
    position: int
    document_id: str | None


class PlanOut(BaseModel):
    id: str
    subject_id: str | None
    title: str
    goal: str | None
    prerequisites: str | None
    resources: list
    status: str
    model: str | None
    created_at: datetime | None = None
    topics: list[PlanTopicOut] = []
    progress_percent: float = 0.0


class PlanCreate(BaseModel):
    subject_id: str | None = None
    title: str = Field(min_length=1, max_length=512)
    goal: str | None = None
    prerequisites: str | None = None
    topics: list[str] = Field(default_factory=list, max_length=30)


class PlanGenerateRequest(BaseModel):
    goal: str = Field(min_length=3, max_length=1000)
    subject_id: str | None = None


class StatsOut(BaseModel):
    """Indicadores calculados SOLO de actividad real registrada (§13.G)."""

    flashcards_total: int
    flashcards_due: int
    flashcards_mastered: int
    reviews_total: int
    reviews_last_7_days: int
    quizzes_total: int
    attempts_total: int
    attempts_graded: int
    average_score: float | None
    attempts_needing_review: int
    topics_total: int
    topics_completed: int
    plans_total: int
    plans_completed: int
    frequent_errors: list[dict]
    empty: bool
