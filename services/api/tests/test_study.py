"""Pruebas de la plataforma de estudio (Fase 7, §13): SM-2, corrección,
generación honesta, evaluaciones, rutas y estadísticas reales."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.models import Chunk, Document, utcnow
from app.study.grading import grade_attempt
from app.study.service import (
    StudyGenerationError,
    StudyGenerator,
    document_context,
    tutor_system_prompt,
)
from app.study.sm2 import schedule


# --- SM-2 (§13.D) ------------------------------------------------------------


def test_sm2_first_correct() -> None:
    outcome = schedule(grade=4)
    assert outcome.repetitions == 1 and outcome.interval_days == 1
    assert outcome.ease_factor == pytest.approx(2.5)


def test_sm2_interval_ladder() -> None:
    first = schedule(grade=4)
    second = schedule(ease_factor=first.ease_factor, interval_days=first.interval_days, repetitions=first.repetitions, grade=4)
    assert second.interval_days == 6
    third = schedule(ease_factor=second.ease_factor, interval_days=second.interval_days, repetitions=second.repetitions, grade=4)
    assert third.interval_days == round(6 * third.ease_factor)


def test_sm2_lapse_resets() -> None:
    outcome = schedule(ease_factor=2.5, interval_days=15, repetitions=4, grade=1)
    assert outcome.repetitions == 0 and outcome.interval_days == 1
    assert outcome.ease_factor < 2.5


def test_sm2_ease_floor() -> None:
    ease = 2.5
    for _ in range(10):
        ease = schedule(ease_factor=ease, grade=0).ease_factor
    assert ease == pytest.approx(1.3)  # nunca baja del suelo (SM-2)


def test_sm2_rejects_invalid_grade() -> None:
    with pytest.raises(ValueError):
        schedule(grade=6)


# --- Corrección (§13.E) -------------------------------------------------------

def _question(qtype: str, answer: str, options=None, topic="Cinemática") -> object:
    from app.models import QuizQuestion

    return QuizQuestion(
        id=uuid.uuid4().hex,
        quiz_id="q",
        type=qtype,
        prompt="...",
        options=options,
        answer=answer,
        explanation="porque sí",
        position=0,
        topic=topic,
    )


def test_grading_multiple_choice() -> None:
    question = _question("multiple_choice", "9,81 m/s²", options=["9,81 m/s²", "1,62 m/s²"])
    assert grade_attempt([question], {question.id: "9,81 m/s²"})["correct_count"] == 1
    result = grade_attempt([question], {question.id: "1,62 m/s²"})
    assert result["correct_count"] == 0
    assert result["reinforcement_topics"][0]["topic"] == "Cinemática"


def test_grading_true_false_normalization() -> None:
    question = _question("true_false", "Verdadero")
    assert grade_attempt([question], {question.id: "true"})["correct_count"] == 1
    assert grade_attempt([question], {question.id: "sí"})["correct_count"] == 1
    assert grade_attempt([question], {question.id: "Falso"})["correct_count"] == 0


def test_grading_short_answer_requires_keywords() -> None:
    question = _question("short_answer", "mitocondria; ATP")
    assert grade_attempt([question], {question.id: "La MITOCONDRIA produce ATP."})["correct_count"] == 1
    assert grade_attempt([question], {question.id: "La mitocondria produce glucosa."})["correct_count"] == 0


def test_grading_fill_blank_ignores_punctuation() -> None:
    question = _question("fill_blank", "F = m · a")
    assert grade_attempt([question], {question.id: "f = m a"})["correct_count"] == 1


def test_grading_essay_honest() -> None:
    essay = _question("essay", "respuesta modelo", topic="Termodinámica")
    mc = _question("multiple_choice", "A")
    result = grade_attempt([mc, essay], {mc.id: "A", essay.id: "lo que sea"})
    assert result["needs_manual_review"] is True
    assert result["total_count"] == 2 and result["correct_count"] == 1
    assert result["score"] == 100.0  # solo lo corregible puntúa (el ensayo no se autocalifica)
    essay_entry = next(entry for entry in result["per_question"] if entry["type"] == "essay")
    assert essay_entry["correct"] is None and essay_entry["needs_manual_review"] is True


# --- Contexto de documento y generador ----------------------------------------


@pytest.fixture()
def doc_with_chunks(test_settings):
    """Documento procesado (2 fragmentos con páginas) insertado directamente."""
    app = create_app(test_settings)
    document_id = uuid.uuid4().hex
    with app.state.session_factory() as session:
        document = Document(
            id=document_id,
            title="Apuntes de física",
            original_name="apuntes.md",
            format="markdown",
            original_path=f"documents/{document_id}/original.md",
            sha256=uuid.uuid4().hex,
            size_bytes=100,
            status="processed",
        )
        session.add(document)
        for seq, (text, page) in enumerate(
            [("La energía cinética depende de la masa y la velocidad.", 1), ("El momentum se conserva en sistemas aislados.", 2)]
        ):
            session.add(
                Chunk(
                    id=uuid.uuid4().hex,
                    document_id=document_id,
                    seq=seq,
                    content=text,
                    token_count=20,
                    page_start=page,
                    page_end=page,
                )
            )
        session.commit()
    return app, document_id


def test_document_context_collects_refs(test_settings, doc_with_chunks) -> None:
    app, document_id = doc_with_chunks
    with app.state.session_factory() as session:
        context = document_context(session, document_id)
        assert "energía cinética" in context.text
        assert [ref["pages"] for ref in context.refs] == [[1], [2]]


def test_document_context_requires_chunks(test_settings, doc_with_chunks) -> None:
    app, _ = doc_with_chunks
    with app.state.session_factory() as session:
        with pytest.raises(StudyGenerationError, match="no existe"):
            document_context(session, "no-existe" + uuid.uuid4().hex[:8])


def test_tutor_prompt_composition() -> None:
    prompt = tutor_system_prompt("socratic", "advanced")
    assert "socrático" in prompt
    assert "avanzado" in prompt
    assert "[n]" in prompt  # cita fuentes de la biblioteca (§13.B)


# --- API: resúmenes, flashcards, evaluaciones, rutas, estadísticas -------------


async def _fake_chat(self, system: str, user: str) -> str:
    return "Resumen fiel del contenido con [1] y [2]."


@pytest.fixture()
def client(doc_with_chunks, monkeypatch):
    app, document_id = doc_with_chunks
    monkeypatch.setattr(StudyGenerator, "_chat", _fake_chat)
    with TestClient(app) as test_client:
        yield test_client, document_id


def test_subjects_create_and_duplicate(client) -> None:
    test_client, _ = client
    first = test_client.post("/api/v1/study/subjects", json={"name": "Física", "color": "#3b82f6"})
    assert first.status_code == 201
    assert test_client.post("/api/v1/study/subjects", json={"name": "Física"}).status_code == 409
    assert len(test_client.get("/api/v1/study/subjects").json()) == 1


def test_topics_lifecycle_with_notes(client) -> None:
    test_client, document_id = client
    topic = test_client.post(
        "/api/v1/study/topics", json={"title": "Energía cinética", "document_id": document_id}
    ).json()
    patched = test_client.patch(
        f"/api/v1/study/topics/{topic['id']}", json={"status": "completed", "notes": "Repasar fórmulas"}
    ).json()
    assert patched["status"] == "completed" and patched["completed_at"]
    assert patched["notes"] == "Repasar fórmulas"
    pendings = test_client.get("/api/v1/study/topics", params={"status": "completed"}).json()
    assert len(pendings) == 1


def test_summary_generate_saves_refs(client) -> None:
    test_client, document_id = client
    summary = test_client.post(
        "/api/v1/study/summaries/generate", json={"document_id": document_id, "kind": "general"}
    )
    assert summary.status_code == 201
    body = summary.json()
    assert "Resumen fiel" in body["content"]
    assert len(body["source_refs"]) == 2  # referencias reales a los fragmentos
    listed = test_client.get("/api/v1/study/summaries", params={"document_id": document_id}).json()
    assert len(listed) == 1


def test_summary_kind_validated(client) -> None:
    test_client, document_id = client
    response = test_client.post(
        "/api/v1/study/summaries/generate", json={"document_id": document_id, "kind": "inventado"}
    )
    assert response.status_code == 503


def test_flashcards_manual_due_and_review(client) -> None:
    test_client, _ = client
    card = test_client.post(
        "/api/v1/study/flashcards",
        json={"question": "¿Qué es la energía cinética?", "answer": "½·m·v²", "difficulty": "easy"},
    ).json()
    assert card["source"] == "manual" and card["ease_factor"] == 2.5
    due = test_client.get("/api/v1/study/flashcards", params={"due": "true"}).json()
    assert len(due) == 1

    review = test_client.post(f"/api/v1/study/flashcards/{card['id']}/review", json={"grade": "good"}).json()
    assert review["interval_days"] == 1 and review["grade_value"] == 4
    assert test_client.get("/api/v1/study/flashcards", params={"due": "true"}).json() == []

    lapse = test_client.post(f"/api/v1/study/flashcards/{card['id']}/review", json={"grade": "again"}).json()
    assert lapse["repetitions"] == 0
    history = test_client.get(f"/api/v1/study/flashcards/{card['id']}/reviews").json()
    assert len(history) == 2 and history[0]["grade"] == 1  # más reciente primero


def test_flashcards_generate_with_refs(client, monkeypatch) -> None:
    test_client, document_id = client

    async def fake_chat(self, system: str, user: str) -> str:
        return json.dumps(
            [
                {"question": "¿De qué depende la energía cinética?", "answer": "Masa y velocidad", "difficulty": "easy"},
                {"question": "¿Qué se conserva en sistemas aislados?", "answer": "El momentum", "difficulty": "medium"},
            ]
        )

    monkeypatch.setattr(StudyGenerator, "_chat", fake_chat)
    created = test_client.post(
        "/api/v1/study/flashcards/generate",
        json={"document_id": document_id, "count": 2, "subject_id": None},
    )
    assert created.status_code == 201
    cards = created.json()
    assert len(cards) == 2 and cards[0]["source"] == "ai"
    assert cards[0]["model"] == "gemma4:12b"


def test_quiz_flow_with_results(client, monkeypatch) -> None:
    test_client, document_id = client
    quiz_payload = json.dumps(
        [
            {
                "type": "multiple_choice",
                "prompt": "¿De qué depende la energía cinética?",
                "options": ["Masa y velocidad", "Solo masa"],
                "answer": "Masa y velocidad",
                "explanation": "Ec = ½·m·v²",
                "topic": "Energía",
            },
            {
                "type": "true_false",
                "prompt": "El momentum se conserva siempre.",
                "options": ["Verdadero", "Falso"],
                "answer": "Falso",
                "explanation": "Solo en sistemas aislados [2].",
                "topic": "Momentum",
            },
            {
                "type": "essay",
                "prompt": "Explica la conservación del momentum.",
                "answer": "modelo",
                "explanation": None,
                "topic": "Momentum",
            },
        ]
    )

    async def fake_chat(self, system: str, user: str) -> str:
        return quiz_payload

    monkeypatch.setattr(StudyGenerator, "_chat", fake_chat)
    created = test_client.post(
        "/api/v1/study/quizzes/generate", json={"document_id": document_id, "count": 3}
    )
    assert created.status_code == 201
    quiz = created.json()
    assert len(quiz["questions"]) == 3
    assert all("answer" not in question for question in quiz["questions"])  # respuestas ocultas

    attempt = test_client.post(f"/api/v1/study/quizzes/{quiz['id']}/attempts").json()
    answers = {
        quiz["questions"][0]["id"]: "masa y velocidad",  # correcta (normalización)
        quiz["questions"][1]["id"]: "Verdadero",  # incorrecta
        quiz["questions"][2]["id"]: "Se conserva si no hay fuerzas externas.",  # ensayo
    }
    result = test_client.post(f"/api/v1/study/attempts/{attempt['id']}/submit", json={"answers": answers}).json()
    assert result["score"] == 50.0  # ensayo no puntúa: 1/2 corregibles
    assert result["needs_manual_review"] is True
    topics = [item["topic"] for item in result["reinforcement_topics"]]
    assert topics == ["Momentum"]
    wrong = next(entry for entry in result["per_question"] if entry["correct"] is False)
    assert wrong["explanation"] == "Solo en sistemas aislados [2]." and wrong["refs"]

    assert (
        test_client.post(f"/api/v1/study/attempts/{attempt['id']}/submit", json={"answers": answers}).status_code
        == 409
    )


def test_plans_manual_progress_and_completion(client) -> None:
    test_client, _ = client
    plan = test_client.post(
        "/api/v1/study/plans",
        json={"title": "Ruta de mecánica", "goal": "Dominar la mecánica clásica", "topics": ["Cinemática", "Dinámica", "Energía"]},
    ).json()
    assert plan["progress_percent"] == 0.0 and len(plan["topics"]) == 3

    test_client.patch(f"/api/v1/study/topics/{plan['topics'][0]['id']}", json={"status": "completed"})
    test_client.patch(f"/api/v1/study/topics/{plan['topics'][1]['id']}", json={"status": "in_progress"})
    updated = test_client.get("/api/v1/study/plans").json()[0]
    assert updated["progress_percent"] == pytest.approx(33.3)

    finished = test_client.patch(f"/api/v1/study/plans/{plan['id']}", json={"status": "completed"}).json()
    assert finished["status"] == "completed"


def test_plan_generate_with_ai(client, monkeypatch) -> None:
    test_client, _ = client
    plan_data = json.dumps(
        {
            "title": "Ruta: termodinámica",
            "goal": "Comprender las leyes de la termodinámica",
            "prerequisites": "Mecánica básica",
            "resources": [{"document_title": "Apuntes de física", "note": "capítulos 1-3"}],
            "topics": ["Temperatura y calor", "Primera ley", "Entropía", "Máquinas térmicas"],
        }
    )

    async def fake_chat(self, system: str, user: str) -> str:
        return plan_data

    monkeypatch.setattr(StudyGenerator, "_chat", fake_chat)
    created = test_client.post("/api/v1/study/plans/generate", json={"goal": "aprender termodinámica"})

    assert created.status_code == 201
    plan = created.json()
    assert len(plan["topics"]) == 4 and plan["topics"][0]["position"] == 0
    assert plan["resources"][0]["document_title"] == "Apuntes de física"
    assert plan["model"] == "gemma4:12b"


def test_stats_only_real_activity(client) -> None:
    test_client, document_id = client
    empty = test_client.get("/api/v1/study/stats").json()
    assert empty["empty"] is True and empty["flashcards_total"] == 0

    card = test_client.post(
        "/api/v1/study/flashcards", json={"question": "P1", "answer": "R1"}
    ).json()
    test_client.post(f"/api/v1/study/flashcards/{card['id']}/review", json={"grade": "easy"})
    stats = test_client.get("/api/v1/study/stats").json()
    assert stats["empty"] is False
    assert stats["flashcards_total"] == 1 and stats["reviews_total"] == 1
    assert stats["reviews_last_7_days"] == 1 and stats["flashcards_due"] == 0
    assert stats["quizzes_total"] == 0 and stats["average_score"] is None
