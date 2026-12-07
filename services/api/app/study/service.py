"""Generador de materiales de estudio con IA (Fase 7, §13.C/D/E/F).

Todos los materiales (resúmenes, flashcards, evaluaciones y rutas) se generan
a partir del **contexto real** de la biblioteca: los fragmentos del documento
en SQLite con su página de origen, que se conservan como referencias. Si el
modelo de chat no está disponible o no instalado, se lanza
``StudyGenerationError`` con un mensaje claro — nunca se inventa contenido ni
se fabrican fuentes.

Salida JSON estructurada; si el modelo devuelve JSON inválido se reintenta
extrayendo el bloque ```json``` y, si tampoco, error honesto.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.llm.ollama_client import model_matches
from app.models import Chunk, Document

logger = logging.getLogger(__name__)


class StudyGenerationError(Exception):
    """El material no pudo generarse; el mensaje es mostrable al usuario."""


MAX_CONTEXT_CHARS = 12000


@dataclass
class DocContext:
    """Fragmentos reales del documento + referencias acumuladas."""

    text: str
    refs: list[dict]  # [{document_id, chunk_id, pages:[start..end]}]


def document_context(session: Session, document_id: str, *, max_chars: int = MAX_CONTEXT_CHARS) -> DocContext:
    """Reúne los fragmentos del documento (biblioteca real, con páginas)."""
    document = session.get(Document, document_id)
    if document is None:
        raise StudyGenerationError("El documento no existe en la biblioteca.")
    chunks = session.execute(
        select(Chunk).where(Chunk.document_id == document_id).order_by(Chunk.seq)
    ).scalars().all()
    if not chunks:
        raise StudyGenerationError(
            "El documento aún no tiene fragmentos procesados; espera a que termine el procesamiento."
        )
    parts: list[str] = []
    refs: list[dict] = []
    used = 0
    for chunk in chunks:
        piece = f"[{chunk.seq + 1}] {chunk.content}"
        if used + len(piece) > max_chars:
            break
        parts.append(piece)
        used += len(piece)
        pages = (
            list(range(chunk.page_start, (chunk.page_end or chunk.page_start) + 1))
            if chunk.page_start
            else []
        )
        refs.append({"document_id": document_id, "chunk_id": chunk.id, "pages": pages})
    return DocContext("\n\n".join(parts), refs)


SUMMARY_PROMPTS: dict[str, str] = {
    "general": "Resume el documento completo en 5-8 frases fieles al contenido.",
    "chapter": "Resume el capítulo o parte indicada en 4-6 frases fieles.",
    "section": "Resume la sección indicada en 2-4 frases fieles.",
    "scheme": "Produce un esquema jerárquico en Markdown del contenido.",
    "key_concepts": "Lista los conceptos clave con una definición breve de cada uno.",
    "glossary": "Produce un glosario alfabético término → definición con los términos del texto.",
    "comparison": "Compara los conceptos o enfoques principales del texto en una tabla Markdown.",
    "study_guide": "Produce una guía de estudio: ideas esenciales, preguntas típicas y puntos a memorizar.",
}

TUTOR_MODES: dict[str, str] = {
    "simple": "Explica con lenguaje sencillo y analogías cotidianas.",
    "technical": "Explica con rigor técnico y terminología precisa.",
    "step_by_step": "Explica paso a paso, numerando cada etapa.",
    "socratic": "Usa el método socrático: pregunta al usuario para guiarle hasta la respuesta.",
    "problem_solving": "Guía la resolución de problemas con un ejemplo resuelto y otro propuesto.",
    "exam_prep": "Prepara para un examen: puntos clave, trampas habituales y preguntas de práctica.",
    "review": "Repasa conocimientos anteriores: resumen breve y verificación de lo aprendido.",
}

KNOWLEDGE_LEVELS: dict[str, str] = {
    "beginner": "El usuario es principiante: define cada término la primera vez.",
    "intermediate": "El usuario tiene nivel intermedio: no expliques lo básico, profundiza.",
    "advanced": "El usuario es avanzado: ve al grano con matices y excepciones.",
}


def tutor_system_prompt(mode: str, level: str) -> str:
    """Prompt de sistema del tutor (§13.B): modalidad + nivel del usuario."""
    base = (
        "Eres el tutor personal del usuario en su plataforma de estudio. "
        "Cuando uses la biblioteca personal, cita las fuentes como [n]; distingue siempre "
        "entre lo que procede de las fuentes y lo que es explicación generada. No inventes "
        "hechos ni fuentes."
    )
    base += " " + TUTOR_MODES.get(mode, TUTOR_MODES["simple"])
    base += " " + KNOWLEDGE_LEVELS.get(level, KNOWLEDGE_LEVELS["beginner"])
    return base


def _extract_json(text: str) -> object:
    """JSON del modelo: intento directo y luego bloque ```json```."""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"```(?:json)?\s*(.+?)```", text, flags=re.DOTALL)
        if match:
            return json.loads(match.group(1))
        raise


class StudyGenerator:
    """Genera materiales desde el contexto real usando el modelo de chat."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def _chat(self, system: str, user: str) -> str:
        """Llamada no-streaming a Ollama con verificación real del modelo (§4)."""
        if not self._settings.chat_model:
            raise StudyGenerationError("No hay modelo de chat configurado.")
        async with httpx.AsyncClient(timeout=180.0) as client:
            try:
                tags = await client.get(f"{self._settings.ollama_url}/api/tags")
                tags.raise_for_status()
                names = [m.get("name", "") for m in tags.json().get("models", [])]
            except Exception as exc:
                raise StudyGenerationError(
                    f"Ollama no está accesible en {self._settings.ollama_url}: {type(exc).__name__}"
                ) from exc
            if not any(model_matches(self._settings.chat_model, name) for name in names):
                available = ", ".join(names) if names else "ninguno"
                raise StudyGenerationError(
                    f"El modelo «{self._settings.chat_model}» no está instalado "
                    f"(disponibles: {available}). Instálalo con `ollama pull {self._settings.chat_model}`."
                )
            try:
                response = await client.post(
                    f"{self._settings.ollama_url}/api/chat",
                    json={
                        "model": self._settings.chat_model,
                        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                        "stream": False,
                        "options": {"temperature": 0.3},
                    },
                )
                response.raise_for_status()
                text = str(response.json().get("message", {}).get("content", "")).strip()
            except Exception as exc:
                raise StudyGenerationError(
                    f"La generación falló: {type(exc).__name__}. El modelo quizá no responde."
                ) from exc
        if not text:
            raise StudyGenerationError("El modelo devolvió una respuesta vacía.")
        return text

    async def generate_summary(self, session: Session, document_id: str, kind: str, scope: str | None) -> tuple[str, list[dict], str]:
        """Resumen (§13.C) con referencias reales; devuelve (texto, refs, modelo)."""
        prompt = SUMMARY_PROMPTS.get(kind)
        if prompt is None:
            raise StudyGenerationError(f"Tipo de resumen no soportado: «{kind}».")
        context = document_context(session, document_id)
        ask = f"{prompt}\n\nContenido del documento:\n\n{context.text}"
        if scope:
            ask = f"Parte solicitada: {scope}\n\n{ask}"
        text = await self._chat(
            "Eres un generador de materiales de estudio. Sé fiel al contenido; no añadas "
            "información externa. Responde en español.",
            ask,
        )
        return text, context.refs, self._settings.chat_model

    async def generate_flashcards(self, session: Session, document_id: str, count: int) -> list[dict]:
        """Flashcards (§13.D) desde el documento; [{question, answer, difficulty}]."""
        context = document_context(session, document_id)
        ask = (
            f"Genera {count} tarjetas de memoria fieles al contenido, en JSON:\n"
            '[{"question": "...", "answer": "...", "difficulty": "easy|medium|hard"}]\n\n'
            f"Contenido:\n\n{context.text}"
        )
        raw = await self._chat(
            "Eres un generador de flashcards. Responde SOLO con el JSON válido.",
            ask,
        )
        try:
            data = _extract_json(raw)
            if isinstance(data, str):
                data = json.loads(data)
            cards = [c for c in data if isinstance(c, dict) and c.get("question") and c.get("answer")]
        except Exception as exc:
            raise StudyGenerationError("El modelo no devolvió JSON válido para las tarjetas.") from exc
        if not cards:
            raise StudyGenerationError("El modelo no generó tarjetas utilizables.")
        return cards[:count]

    async def generate_quiz(
        self, session: Session, document_id: str, count: int, types: list[str]
    ) -> list[dict]:
        """Preguntas (§13.E) con respuesta, explicación y tema; tipos solicitados."""
        context = document_context(session, document_id)
        types_desc = {
            "multiple_choice": "selección múltiple (4 opciones en «options», la correcta en «answer»)",
            "true_false": "verdadero o falso (options: [\"Verdadero\", \"Falso\"])",
            "short_answer": "respuesta corta (palabras clave correctas separadas por ; en «answer»)",
            "essay": "desarrollo (respuesta modelo en «answer», se corrige con revisión)",
            "fill_blank": "completar espacios (la palabra o frase que falta en «answer»)",
        }
        allowed = [t for t in types if t in types_desc] or ["multiple_choice", "true_false", "short_answer"]
        types_text = "\n".join(f"- {t}: {types_desc[t]}" for t in allowed)
        ask = (
            f"Genera {count} preguntas de evaluación mezclando estos tipos:\n{types_text}\n"
            "En JSON: [{\"type\": \"...\", \"prompt\": \"...\", \"options\": [...] o null, "
            "\"answer\": \"...\", \"explanation\": \"...\", \"topic\": \"tema breve\"}]. "
            "Cada pregunta debe poder responderse SOLO con el contenido.\n\n"
            f"Contenido:\n\n{context.text}"
        )
        raw = await self._chat(
            "Eres un generador de evaluaciones. Responde SOLO con el JSON válido.",
            ask,
        )
        try:
            data = _extract_json(raw)
            if isinstance(data, str):
                data = json.loads(data)
            questions = [q for q in data if isinstance(q, dict) and q.get("prompt") and q.get("answer")]
        except Exception as exc:
            raise StudyGenerationError("El modelo no devolvió JSON válido para la evaluación.") from exc
        if not questions:
            raise StudyGenerationError("El modelo no generó preguntas utilizables.")
        return questions[:count]

    async def generate_plan(self, session: Session, goal: str) -> dict:
        """Ruta de aprendizaje (§13.F) desde el objetivo; usa la biblioteca si aporta."""
        # recursos reales disponibles en la biblioteca (títulos + páginas)
        docs = session.execute(select(Document).order_by(Document.title)).scalars().all()
        library = "\n".join(f"- {d.title} ({d.format})" for d in docs[:40]) or "(biblioteca vacía)"
        ask = (
            f"Diseña una ruta de aprendizaje para: «{goal}».\n"
            "En JSON: {\"title\": \"...\", \"goal\": \"...\", \"prerequisites\": \"...\", "
            "\"resources\": [{\"document_title\": \"...\", \"note\": \"...\"}], "
            "\"topics\": [\"tema 1\", \"tema 2\", ...] (8-12 temas en orden recomendado, "
            "de lo básico a lo avanzado)}. Responde SOLO con el JSON válido.\n\n"
            f"Documentos disponibles en la biblioteca del usuario:\n{library}"
        )
        raw = await self._chat(
            "Eres un diseñador de rutas de aprendizaje. Responde SOLO con el JSON válido.",
            ask,
        )
        try:
            data = _extract_json(raw)
            if isinstance(data, str):
                data = json.loads(data)
            if not isinstance(data, dict) or not data.get("topics"):
                raise ValueError("sin temas")
        except Exception as exc:
            raise StudyGenerationError("El modelo no devolvió JSON válido para la ruta.") from exc
        return data
