"""Endpoints de la plataforma de estudio (Fase 7, §13).

Todo lo generado por IA (resúmenes, flashcards, evaluaciones, rutas) procede
del contexto real de la biblioteca y conserva referencias a documento y
páginas; si el modelo de chat no está disponible, 503 con mensaje claro.
Las estadísticas (§13.G) se calculan exclusivamente de la actividad
registrada en las tablas de estudio — sin indicadores artificiales.
"""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import SessionFactoryDep, SettingsDep
from app.models import (
    Flashcard,
    Quiz,
    QuizAttempt,
    QuizQuestion,
    ReviewEvent,
    StudyPlan,
    StudySummary,
    StudyTopic,
    Subject,
    utcnow,
)
from app.schemas.study import (
    AttemptResult,
    AttemptOut,
    AttemptSubmit,
    FlashcardCreate,
    FlashcardGenerateRequest,
    FlashcardOut,
    PlanCreate,
    PlanGenerateRequest,
    PlanOut,
    QuizGenerateRequest,
    QuizOut,
    ReviewRequest,
    ReviewResult,
    StatsOut,
    SubjectCreate,
    SubjectOut,
    SummaryOut,
    SummaryRequest,
    TopicCreate,
    TopicOut,
    TopicPatch,
)
from app.study.grading import grade_attempt
from app.study.service import StudyGenerationError, StudyGenerator
from app.study.sm2 import GRADE_LABELS, schedule

router = APIRouter(prefix="/study", tags=["study"])


def _iso(value) -> str | None:
    return value.isoformat() if value else None


def _session(factory) -> Session:
    return factory()


# --- Asignaturas (§13.A/§17) -------------------------------------------------


@router.get("/subjects", response_model=list[SubjectOut], summary="Asignaturas")
def list_subjects(factory: SessionFactoryDep) -> list[SubjectOut]:
    session = _session(factory)
    try:
        rows = session.execute(select(Subject).order_by(Subject.name)).scalars().all()
        return [SubjectOut.model_validate(row) for row in rows]
    finally:
        session.close()


@router.post("/subjects", response_model=SubjectOut, status_code=201, summary="Crea una asignatura")
def create_subject(factory: SessionFactoryDep, body: SubjectCreate) -> SubjectOut:
    session = _session(factory)
    try:
        if session.execute(select(Subject).where(Subject.name == body.name)).scalar_one_or_none():
            raise HTTPException(status_code=409, detail=f"Ya existe la asignatura «{body.name}».")
        subject = Subject(name=body.name, description=body.description, color=body.color)
        session.add(subject)
        session.commit()
        return SubjectOut.model_validate(subject)
    finally:
        session.close()


# --- Temas y notas personales (§13.A) ----------------------------------------


@router.get("/topics", response_model=list[TopicOut], summary="Temas de estudio")
def list_topics(
    factory: SessionFactoryDep,
    subject_id: str | None = None,
    status: str | None = None,
    document_id: str | None = None,
) -> list[TopicOut]:
    session = _session(factory)
    try:
        query = select(StudyTopic).order_by(StudyTopic.created_at.desc())
        if subject_id:
            query = query.where(StudyTopic.subject_id == subject_id)
        if status:
            query = query.where(StudyTopic.status == status)
        if document_id:
            query = query.where(StudyTopic.document_id == document_id)
        rows = session.execute(query).scalars().all()
        return [TopicOut.model_validate(row) for row in rows]
    finally:
        session.close()


@router.post("/topics", response_model=TopicOut, status_code=201, summary="Crea un tema")
def create_topic(factory: SessionFactoryDep, body: TopicCreate) -> TopicOut:
    session = _session(factory)
    try:
        topic = StudyTopic(
            subject_id=body.subject_id,
            document_id=body.document_id,
            title=body.title,
            notes=body.notes,
        )
        session.add(topic)
        session.commit()
        return TopicOut.model_validate(topic)
    finally:
        session.close()


@router.patch("/topics/{topic_id}", response_model=TopicOut, summary="Estado y notas del tema")
def patch_topic(factory: SessionFactoryDep, topic_id: str, body: TopicPatch) -> TopicOut:
    session = _session(factory)
    try:
        topic = session.get(StudyTopic, topic_id)
        if topic is None:
            raise HTTPException(status_code=404, detail="El tema no existe.")
        if body.status is not None:
            topic.status = body.status
            topic.completed_at = utcnow() if body.status == "completed" else None
        if body.notes is not None:
            topic.notes = body.notes
        session.commit()
        return TopicOut.model_validate(topic)
    finally:
        session.close()


# --- Resúmenes (§13.C) --------------------------------------------------------


@router.get("/summaries", response_model=list[SummaryOut], summary="Resúmenes guardados")
def list_summaries(factory: SessionFactoryDep, document_id: str | None = None) -> list[SummaryOut]:
    session = _session(factory)
    try:
        query = select(StudySummary).order_by(StudySummary.created_at.desc())
        if document_id:
            query = query.where(StudySummary.document_id == document_id)
        rows = session.execute(query).scalars().all()
        return [SummaryOut.model_validate(row) for row in rows]
    finally:
        session.close()


@router.post(
    "/summaries/generate",
    response_model=SummaryOut,
    status_code=201,
    summary="Genera un resumen desde el contexto real del documento (§13.C)",
)
async def generate_summary(factory: SessionFactoryDep, settings: SettingsDep, body: SummaryRequest) -> SummaryOut:
    session = _session(factory)
    try:
        generator = StudyGenerator(settings)
        try:
            text, refs, model = await generator.generate_summary(session, body.document_id, body.kind, body.scope)
        except StudyGenerationError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        summary = StudySummary(
            document_id=body.document_id,
            kind=body.kind,
            scope=body.scope,
            content=text,
            source_refs=refs,
            model=model,
        )
        session.add(summary)
        session.commit()
        return SummaryOut.model_validate(summary)
    finally:
        session.close()


# --- Flashcards y repetición espaciada (§13.D) --------------------------------


def _flashcard_out(card: Flashcard) -> FlashcardOut:
    return FlashcardOut.model_validate(card)


@router.get("/flashcards", response_model=list[FlashcardOut], summary="Tarjetas (cola por vencimiento)")
def list_flashcards(
    factory: SessionFactoryDep,
    subject_id: str | None = None,
    document_id: str | None = None,
    due: bool = False,
) -> list[FlashcardOut]:
    session = _session(factory)
    try:
        query = select(Flashcard).order_by(Flashcard.next_review_at.nulls_last(), Flashcard.created_at)
        if subject_id:
            query = query.where(Flashcard.subject_id == subject_id)
        if document_id:
            query = query.where(Flashcard.document_id == document_id)
        if due:
            query = query.where(Flashcard.next_review_at <= utcnow())
        rows = session.execute(query).scalars().all()
        return [_flashcard_out(card) for card in rows]
    finally:
        session.close()


@router.post("/flashcards", response_model=FlashcardOut, status_code=201, summary="Crea una tarjeta manual")
def create_flashcard(factory: SessionFactoryDep, body: FlashcardCreate) -> FlashcardOut:
    session = _session(factory)
    try:
        card = Flashcard(
            subject_id=body.subject_id,
            document_id=body.document_id,
            question=body.question,
            answer=body.answer,
            difficulty=body.difficulty,
            source="manual",
            next_review_at=utcnow(),  # disponible para repasar de inmediato
        )
        session.add(card)
        session.commit()
        return _flashcard_out(card)
    finally:
        session.close()


@router.post(
    "/flashcards/generate",
    response_model=list[FlashcardOut],
    status_code=201,
    summary="Genera tarjetas desde el documento (IA con referencias reales)",
)
async def generate_flashcards(factory: SessionFactoryDep, settings: SettingsDep, body: FlashcardGenerateRequest) -> list[FlashcardOut]:
    session = _session(factory)
    try:
        generator = StudyGenerator(settings)
        try:
            cards_data = await generator.generate_flashcards(session, body.document_id, body.count)
        except StudyGenerationError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        created: list[Flashcard] = []
        for item in cards_data:
            card = Flashcard(
                subject_id=body.subject_id,
                document_id=body.document_id,
                question=str(item["question"])[:2000],
                answer=str(item["answer"])[:2000],
                difficulty=str(item.get("difficulty", "medium"))[:20],
                source="ai",
                model=settings.chat_model,
                next_review_at=utcnow(),
            )
            session.add(card)
            created.append(card)
        session.commit()
        return [_flashcard_out(card) for card in created]
    finally:
        session.close()


@router.post("/flashcards/{card_id}/review", response_model=ReviewResult, summary="Repasa una tarjeta (SM-2)")
def review_flashcard(factory: SessionFactoryDep, card_id: str, body: ReviewRequest) -> ReviewResult:
    session = _session(factory)
    try:
        card = session.get(Flashcard, card_id)
        if card is None:
            raise HTTPException(status_code=404, detail="La tarjeta no existe.")
        if body.grade not in GRADE_LABELS:
            raise HTTPException(status_code=422, detail=f"Nota no válida: usa {', '.join(GRADE_LABELS)}.")
        grade_value = GRADE_LABELS[body.grade]
        outcome = schedule(
            ease_factor=card.ease_factor,
            interval_days=card.interval_days,
            repetitions=card.repetitions,
            grade=grade_value,
        )
        card.ease_factor = outcome.ease_factor
        card.interval_days = outcome.interval_days
        card.repetitions = outcome.repetitions
        card.next_review_at = outcome.next_review_at
        session.add(
            ReviewEvent(
                flashcard_id=card.id,
                grade=grade_value,
                interval_days=outcome.interval_days,
                ease_factor=outcome.ease_factor,
            )
        )
        session.commit()
        return ReviewResult(
            flashcard_id=card.id,
            grade_label=body.grade,
            grade_value=grade_value,
            interval_days=outcome.interval_days,
            ease_factor=outcome.ease_factor,
            repetitions=outcome.repetitions,
            next_review_at=outcome.next_review_at,
        )
    finally:
        session.close()


@router.get("/flashcards/{card_id}/reviews", summary="Historial de repaso de la tarjeta (§13.D)")
def flashcard_reviews(factory: SessionFactoryDep, card_id: str) -> list[dict]:
    session = _session(factory)
    try:
        if session.get(Flashcard, card_id) is None:
            raise HTTPException(status_code=404, detail="La tarjeta no existe.")
        rows = session.execute(
            select(ReviewEvent)
            .where(ReviewEvent.flashcard_id == card_id)
            .order_by(ReviewEvent.reviewed_at.desc())
        ).scalars().all()
        return [
            {
                "grade": row.grade,
                "interval_days": row.interval_days,
                "ease_factor": row.ease_factor,
                "reviewed_at": _iso(row.reviewed_at),
            }
            for row in rows
        ]
    finally:
        session.close()


# --- Evaluaciones (§13.E) ------------------------------------------------------


def _quiz_out(session: Session, quiz: Quiz, *, include_questions: bool = True) -> QuizOut:
    attempts = session.execute(
        select(QuizAttempt).where(QuizAttempt.quiz_id == quiz.id).order_by(QuizAttempt.started_at.desc())
    ).scalars().all()
    questions: list = []
    if include_questions:
        rows = session.execute(
            select(QuizQuestion).where(QuizQuestion.quiz_id == quiz.id).order_by(QuizQuestion.position)
        ).scalars().all()
        questions = [
            {
                "id": q.id,
                "type": q.type,
                "prompt": q.prompt,
                "options": q.options,
                "position": q.position,
                "topic": q.topic,
            }
            for q in rows
        ]
    graded = [a.score for a in attempts if a.score is not None]
    return QuizOut(
        id=quiz.id,
        subject_id=quiz.subject_id,
        document_id=quiz.document_id,
        title=quiz.title,
        description=quiz.description,
        source=quiz.source,
        model=quiz.model,
        created_at=quiz.created_at,
        questions=questions,
        attempts_count=len(attempts),
        last_score=graded[0] if graded else None,
    )


@router.get("/quizzes", response_model=list[QuizOut], summary="Evaluaciones")
def list_quizzes(factory: SessionFactoryDep, subject_id: str | None = None) -> list[QuizOut]:
    session = _session(factory)
    try:
        query = select(Quiz).order_by(Quiz.created_at.desc())
        if subject_id:
            query = query.where(Quiz.subject_id == subject_id)
        rows = session.execute(query).scalars().all()
        return [_quiz_out(session, quiz) for quiz in rows]
    finally:
        session.close()


@router.get("/quizzes/{quiz_id}", response_model=QuizOut, summary="Evaluación (sin respuestas)")
def get_quiz(factory: SessionFactoryDep, quiz_id: str) -> QuizOut:
    session = _session(factory)
    try:
        quiz = session.get(Quiz, quiz_id)
        if quiz is None:
            raise HTTPException(status_code=404, detail="La evaluación no existe.")
        return _quiz_out(session, quiz)
    finally:
        session.close()


@router.post("/quizzes/generate", response_model=QuizOut, status_code=201, summary="Genera una evaluación (IA, §13.E)")
async def generate_quiz(factory: SessionFactoryDep, settings: SettingsDep, body: QuizGenerateRequest) -> QuizOut:
    session = _session(factory)
    try:
        generator = StudyGenerator(settings)
        try:
            questions_data = await generator.generate_quiz(session, body.document_id, body.count, body.types)
        except StudyGenerationError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        quiz = Quiz(
            subject_id=body.subject_id,
            document_id=body.document_id,
            title=body.title or f"Evaluación generada ({len(questions_data)} preguntas)",
            source="ai",
            model=settings.chat_model,
        )
        session.add(quiz)
        session.flush()
        for position, item in enumerate(questions_data):
            session.add(
                QuizQuestion(
                    quiz_id=quiz.id,
                    type=str(item.get("type", "short_answer"))[:24],
                    prompt=str(item["prompt"]),
                    options=item.get("options"),
                    answer=str(item["answer"]),
                    explanation=item.get("explanation"),
                    topic=item.get("topic"),
                    source_refs=[{"document_id": body.document_id}],
                    position=position,
                )
            )
        session.commit()
        return _quiz_out(session, quiz)
    finally:
        session.close()


@router.post("/quizzes/{quiz_id}/attempts", response_model=AttemptOut, status_code=201, summary="Comienza un intento")
def start_attempt(factory: SessionFactoryDep, quiz_id: str) -> AttemptOut:
    session = _session(factory)
    try:
        quiz = session.get(Quiz, quiz_id)
        if quiz is None:
            raise HTTPException(status_code=404, detail="La evaluación no existe.")
        questions = session.execute(
            select(QuizQuestion).where(QuizQuestion.quiz_id == quiz_id)
        ).scalars().all()
        if not questions:
            raise HTTPException(status_code=400, detail="La evaluación no tiene preguntas.")
        attempt = QuizAttempt(quiz_id=quiz_id, answers={})
        session.add(attempt)
        session.commit()
        return AttemptOut(
            id=attempt.id,
            quiz_id=attempt.quiz_id,
            started_at=attempt.started_at,
            finished_at=None,
            score=None,
            needs_manual_review=False,
        )
    finally:
        session.close()


@router.post("/attempts/{attempt_id}/submit", response_model=AttemptResult, summary="Entrega y corrige el intento (§13.E)")
def submit_attempt(factory: SessionFactoryDep, attempt_id: str, body: AttemptSubmit) -> AttemptResult:
    session = _session(factory)
    try:
        attempt = session.get(QuizAttempt, attempt_id)
        if attempt is None:
            raise HTTPException(status_code=404, detail="El intento no existe.")
        if attempt.finished_at is not None:
            raise HTTPException(status_code=409, detail="Este intento ya fue entregado.")
        questions = session.execute(
            select(QuizQuestion).where(QuizQuestion.quiz_id == attempt.quiz_id).order_by(QuizQuestion.position)
        ).scalars().all()
        result = grade_attempt(questions, body.answers)
        attempt.answers = body.answers
        attempt.score = result["score"]
        attempt.correct_count = result["correct_count"]
        attempt.total_count = result["total_count"]
        attempt.per_question = result["per_question"]
        attempt.needs_manual_review = result["needs_manual_review"]
        attempt.finished_at = utcnow()
        session.commit()
        return AttemptResult(attempt_id=attempt.id, **{k: result[k] for k in result})
    finally:
        session.close()


@router.get("/quizzes/{quiz_id}/attempts", response_model=list[AttemptOut], summary="Intentos de la evaluación")
def quiz_attempts(factory: SessionFactoryDep, quiz_id: str) -> list[AttemptOut]:
    session = _session(factory)
    try:
        rows = session.execute(
            select(QuizAttempt)
            .where(QuizAttempt.quiz_id == quiz_id)
            .order_by(QuizAttempt.started_at.desc())
        ).scalars().all()
        return [
            AttemptOut(
                id=a.id,
                quiz_id=a.quiz_id,
                started_at=a.started_at,
                finished_at=a.finished_at,
                score=a.score,
                needs_manual_review=a.needs_manual_review,
            )
            for a in rows
        ]
    finally:
        session.close()


# --- Rutas de aprendizaje (§13.F) ----------------------------------------------


def _plan_out(plan: StudyPlan) -> PlanOut:
    topics = list(plan.topics)
    completed = sum(1 for topic in topics if topic.status == "completed")
    progress = round(completed / len(topics) * 100, 1) if topics else 0.0
    return PlanOut(
        id=plan.id,
        subject_id=plan.subject_id,
        title=plan.title,
        goal=plan.goal,
        prerequisites=plan.prerequisites,
        resources=plan.resources or [],
        status=plan.status,
        model=plan.model,
        created_at=plan.created_at,
        topics=[
            {
                "id": topic.id,
                "title": topic.title,
                "status": topic.status,
                "position": topic.position,
                "document_id": topic.document_id,
            }
            for topic in topics
        ],
        progress_percent=progress,
    )


@router.get("/plans", response_model=list[PlanOut], summary="Rutas de aprendizaje")
def list_plans(factory: SessionFactoryDep) -> list[PlanOut]:
    session = _session(factory)
    try:
        rows = session.execute(select(StudyPlan).order_by(StudyPlan.created_at.desc())).scalars().all()
        return [_plan_out(plan) for plan in rows]
    finally:
        session.close()


@router.post("/plans", response_model=PlanOut, status_code=201, summary="Crea una ruta manual")
def create_plan(factory: SessionFactoryDep, body: PlanCreate) -> PlanOut:
    session = _session(factory)
    try:
        plan = StudyPlan(
            subject_id=body.subject_id,
            title=body.title,
            goal=body.goal,
            prerequisites=body.prerequisites,
        )
        for position, title in enumerate(body.topics):
            plan.topics.append(StudyTopic(title=title[:512], position=position))
        session.add(plan)
        session.commit()
        return _plan_out(plan)
    finally:
        session.close()


@router.post("/plans/generate", response_model=PlanOut, status_code=201, summary="Genera una ruta con IA (§13.F)")
async def generate_plan(factory: SessionFactoryDep, settings: SettingsDep, body: PlanGenerateRequest) -> PlanOut:
    session = _session(factory)
    try:
        generator = StudyGenerator(settings)
        try:
            data = await generator.generate_plan(session, body.goal)
        except StudyGenerationError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        resources = []
        for item in data.get("resources", [])[:20]:
            if isinstance(item, dict):
                resources.append({"document_title": str(item.get("document_title", ""))[:512], "note": str(item.get("note", ""))[:512]})
            else:
                resources.append({"document_title": str(item)[:512], "note": ""})
        plan = StudyPlan(
            subject_id=body.subject_id,
            title=str(data.get("title", body.goal))[:512],
            goal=str(data.get("goal", body.goal))[:4000],
            prerequisites=str(data.get("prerequisites", ""))[:4000],
            resources=resources,
            model=settings.chat_model,
        )
        for position, topic_title in enumerate(data["topics"][:30]):
            plan.topics.append(StudyTopic(title=str(topic_title)[:512], position=position))
        session.add(plan)
        session.commit()
        return _plan_out(plan)
    finally:
        session.close()


@router.patch("/plans/{plan_id}", response_model=PlanOut, summary="Estado de la ruta (finalizar)")
def patch_plan(factory: SessionFactoryDep, plan_id: str, body: dict) -> PlanOut:
    session = _session(factory)
    try:
        plan = session.get(StudyPlan, plan_id)
        if plan is None:
            raise HTTPException(status_code=404, detail="La ruta no existe.")
        status = body.get("status")
        if status not in ("active", "completed"):
            raise HTTPException(status_code=422, detail="Estado no válido: active o completed.")
        plan.status = status
        session.commit()
        return _plan_out(plan)
    finally:
        session.close()


# --- Estadísticas (§13.G: solo actividad real) ----------------------------------


@router.get("/stats", response_model=StatsOut, summary="Historial de aprendizaje (datos reales)")
def study_stats(factory: SessionFactoryDep) -> StatsOut:
    session = _session(factory)
    try:
        now = utcnow()
        week_ago = now - timedelta(days=7)

        cards_total = session.execute(select(func.count()).select_from(Flashcard)).scalar_one()
        cards_due = session.execute(
            select(func.count()).select_from(Flashcard).where(Flashcard.next_review_at <= now)
        ).scalar_one()
        cards_mastered = session.execute(
            select(func.count())
            .select_from(Flashcard)
            .where(Flashcard.repetitions >= 3, Flashcard.interval_days >= 21)
        ).scalar_one()
        reviews_total = session.execute(select(func.count()).select_from(ReviewEvent)).scalar_one()
        reviews_week = session.execute(
            select(func.count()).select_from(ReviewEvent).where(ReviewEvent.reviewed_at >= week_ago)
        ).scalar_one()
        quizzes_total = session.execute(select(func.count()).select_from(Quiz)).scalar_one()
        attempts_total = session.execute(select(func.count()).select_from(QuizAttempt)).scalar_one()
        attempts_graded = session.execute(
            select(func.count()).select_from(QuizAttempt).where(QuizAttempt.score.is_not(None))
        ).scalar_one()
        attempts_pending = session.execute(
            select(func.count()).select_from(QuizAttempt).where(QuizAttempt.needs_manual_review.is_(True))
        ).scalar_one()
        scores = session.execute(
            select(QuizAttempt.score).where(QuizAttempt.score.is_not(None))
        ).scalars().all()
        topics_total = session.execute(select(func.count()).select_from(StudyTopic)).scalar_one()
        topics_completed = session.execute(
            select(func.count()).select_from(StudyTopic).where(StudyTopic.status == "completed")
        ).scalar_one()
        plans_total = session.execute(select(func.count()).select_from(StudyPlan)).scalar_one()
        plans_completed = session.execute(
            select(func.count()).select_from(StudyPlan).where(StudyPlan.status == "completed")
        ).scalar_one()

        # errores frecuentes: temas de las preguntas fallidas reales (§13.G)
        errors: dict[str, int] = {}
        per_question_rows = session.execute(
            select(QuizAttempt.per_question).where(QuizAttempt.per_question.is_not(None))
        ).scalars().all()
        for entries in per_question_rows:
            for entry in entries or []:
                if entry.get("correct") is False:
                    topic = entry.get("topic") or "General"
                    errors[topic] = errors.get(topic, 0) + 1
        frequent = [
            {"topic": topic, "errors": count}
            for topic, count in sorted(errors.items(), key=lambda kv: -kv[1])[:8]
        ]

        empty = (
            reviews_total == 0
            and attempts_total == 0
            and topics_total == 0
            and plans_total == 0
            and cards_total == 0
        )
        return StatsOut(
            flashcards_total=cards_total,
            flashcards_due=cards_due,
            flashcards_mastered=cards_mastered,
            reviews_total=reviews_total,
            reviews_last_7_days=reviews_week,
            quizzes_total=quizzes_total,
            attempts_total=attempts_total,
            attempts_graded=attempts_graded,
            average_score=round(sum(scores) / len(scores), 1) if scores else None,
            attempts_needing_review=attempts_pending,
            topics_total=topics_total,
            topics_completed=topics_completed,
            plans_total=plans_total,
            plans_completed=plans_completed,
            frequent_errors=frequent,
            empty=empty,
        )
    finally:
        session.close()
