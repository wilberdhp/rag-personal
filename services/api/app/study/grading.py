"""Corrección de evaluaciones (§13.E): calificación real y honesta.

- Selección múltiple, verdadero/falso y completar espacios: comparación
  normalizada (minúsculas, sin puntuación superflua) — determinista.
- Respuesta corta: todas las palabras clave de «answer» (separadas por ;) deben
  aparecer en la respuesta del usuario.
- Desarrollo: NO se autocalifica (la app no simula un corrector); queda marcada
  como ``needs_manual_review`` y no puntúa hasta revisión manual.

Al finalizar devuelve: puntuación, aciertos, explicación de errores, fuentes
del contenido y temas que necesitan refuerzo (§13.E).
"""

from __future__ import annotations

import re
import unicodedata

from app.models import QuizQuestion


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).strip().casefold()
    return re.sub(r"\s+", " ", text)


def _strip_punct(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", _normalize(text))).strip()


def _is_true_false_match(given: str, expected: str) -> bool:
    truthy = {"verdadero", "true", "v", "sí", "si", "correcto", "1"}
    falsy = {"falso", "false", "f", "no", "incorrecto", "0"}
    value = _normalize(given).rstrip(".")
    exp_truthy = _normalize(expected) in truthy
    if value in truthy:
        return exp_truthy
    if value in falsy:
        return not exp_truthy
    return False


def is_correct(question: QuizQuestion, given: str) -> bool:
    """Corrección determinista por tipo; el desarrollo nunca se autocalifica."""
    if question.type == "essay":
        return False  # requiere revisión manual (honesto, §13.E)
    if not given or not given.strip():
        return False
    if question.type == "true_false":
        return _is_true_false_match(given, question.answer)
    if question.type == "multiple_choice":
        return _strip_punct(given) == _strip_punct(question.answer)
    if question.type == "fill_blank":
        return _strip_punct(given) == _strip_punct(question.answer)
    if question.type == "short_answer":
        keywords = [kw.strip() for kw in question.answer.split(";") if kw.strip()]
        haystack = _normalize(given)
        return all(_normalize(kw) in haystack for kw in keywords) if keywords else False
    return _normalize(given) == _normalize(question.answer)


def grade_attempt(questions: list[QuizQuestion], answers: dict[str, str]) -> dict:
    """Corrige un intento completo; devuelve el resultado persistible (§13.E)."""
    per_question: list[dict] = []
    gradable = 0
    correct_count = 0
    needs_manual = False
    reinforcement: dict[str, int] = {}

    for question in questions:
        given = str(answers.get(question.id, "") or "")
        if question.type == "essay":
            needs_manual = True
            per_question.append(
                {
                    "id": question.id,
                    "type": question.type,
                    "given": given,
                    "correct": None,
                    "needs_manual_review": True,
                    "explanation": question.explanation,
                    "refs": question.source_refs or [],
                    "topic": question.topic,
                }
            )
            continue
        gradable += 1
        ok = is_correct(question, given)
        if ok:
            correct_count += 1
        else:
            topic = question.topic or "General"
            reinforcement[topic] = reinforcement.get(topic, 0) + 1
        per_question.append(
            {
                "id": question.id,
                "type": question.type,
                "given": given,
                "correct": ok,
                "needs_manual_review": False,
                "explanation": question.explanation,
                "refs": question.source_refs or [],
                "topic": question.topic,
            }
        )

    score = round(correct_count / gradable * 100, 1) if gradable else None
    return {
        "per_question": per_question,
        "score": score,
        "correct_count": correct_count,
        "total_count": len(questions),
        "needs_manual_review": needs_manual,
        "reinforcement_topics": [
            {"topic": topic, "errors": errors}
            for topic, errors in sorted(reinforcement.items(), key=lambda kv: -kv[1])
        ],
    }
