"""Generación de respuestas con Gemma vía Ollama (Fase 3, secciones 9-10).

Implementa el flujo de consulta completo: recuperación → contexto numerado →
prompt con instrucciones anti-alucinación → streaming de tokens → citas
asociadas a los metadatos reales recuperados. Persiste conversación y mensajes
en SQLite (regla nº 21: no se da por terminada hasta verificar el resultado).

Modos (sección 10):
- ``biblioteca``: responde SOLO con el contexto recuperado; si no hay
  evidencia, responde de forma determinista sin llamar al modelo.
- ``aprendizaje``: tutor personal; usa la biblioteca cuando aporta y marca
  explícitamente qué es explicación generada por el modelo.

Eventos emitidos (el route los convierte a SSE):
``meta`` → {conversation_id, user_message_id, mode, model}
``context`` → {sources, search_mode, warnings, stats}
``token`` → {text}
``done`` → {message_id, citations, no_evidence}
``error`` → {message}
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.db.base import session_scope
from app.llm.ollama_client import OllamaClient, OllamaGenerationError, model_matches
from app.models import Conversation, Message
from app.rag.context.builder import build_context, context_stats
from app.rag.embeddings.service import EmbeddingError
from app.rag.qdrant_service import QdrantError
from app.rag.ranking.fusion import SearchHit
from app.rag.retrieval.search_service import SearchService
from app.study.service import tutor_system_prompt

logger = logging.getLogger(__name__)

# Máximo de mensajes previos incluidos como contexto conversacional
_HISTORY_MESSAGES = 8

SYSTEM_PROMPT_LIBRARY = """Eres el asistente de la biblioteca de conocimiento personal del usuario.
Reglas obligatorias:
1. Responde prioritariamente con el CONTEXTO proporcionado; no inventes hechos que no estén en él.
2. Cita las fuentes usando los números entre corchetes que aparecen en el contexto, p. ej. [1] o [1][3].
3. Nunca inventes citas, títulos ni números de página: solo los del contexto.
4. Si el contexto no contiene evidencia suficiente para responder, dilo explícitamente.
5. Distingue claramente lo que es cita respaldada por una fuente ([n]) de tu explicación adicional.
6. Mantén el idioma de la pregunta del usuario."""

SYSTEM_PROMPT_LEARNING = """Eres el tutor personal del usuario en su plataforma de estudio.
Puedes usar tus conocimientos generales para explicar, poner analogías y ejemplos, y proponer ejercicios.
Reglas obligatorias:
1. Cuando uses información del CONTEXTO de la biblioteca del usuario, cítala con sus números [n].
2. Marca explícitamente qué parte es explicación generada por ti (p. ej. "Explicación propia:") y qué parte procede de su biblioteca.
3. No atribuyas a sus documentos información que no contengan.
4. No mezcles fuentes externas con documentos personales sin indicarlo.
5. Adapta la explicación al nivel que indique el usuario y explica los términos técnicos.
6. Mantén el idioma de la pregunta del usuario."""

NO_EVIDENCE_TEXT = (
    "No he encontrado evidencia suficiente en tu biblioteca para responder a esa pregunta "
    "con fuentes verificables. Prueba con otros términos, importa documentos relacionados "
    "o cambia al modo Aprendizaje, donde puedo explicarte el tema con conocimiento general "
    "del modelo marcándolo como explicación propia."
)


@dataclass
class Citation:
    """Cita asociada a un fragmento recuperado (metadatos reales, §9)."""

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

    def as_dict(self) -> dict[str, object]:
        data: dict[str, object] = {
            "number": self.number,
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "document_title": self.document_title,
            "chapter": self.chapter,
            "section": self.section,
            "page_start": self.page_start,
            "page_end": self.page_end,
            "content_type": self.content_type,
            "subject": self.subject,
            "format": self.format,
        }
        if self.score is not None:
            data["score"] = round(self.score, 4)
        return data


@dataclass
class ChatTurn:
    """Parámetros de una petición de chat (capa de servicio)."""

    message: str
    mode: str = "biblioteca"
    conversation_id: str | None = None
    subject: str | None = None
    document_ids: list[str] = field(default_factory=list)
    top_k: int | None = None
    # Fase 7 (§13.B): modalidad de tutoría y nivel del usuario
    tutor_mode: str = "simple"
    knowledge_level: str = "beginner"


class ChatService:
    """Orquesta recuperación, contexto y generación en streaming."""

    def __init__(
        self,
        settings: Settings,
        session_factory: sessionmaker[Session],
        search_service: SearchService,
        ollama_client: OllamaClient | None = None,
    ) -> None:
        self.settings = settings
        self._session_factory = session_factory
        self._search = search_service
        self._ollama = ollama_client or OllamaClient(
            settings.ollama_url, timeout=settings.chat_timeout_seconds
        )

    # --- helpers de persistencia ----------------------------------------

    def _conversation(
        self, session: Session, conversation_id: str | None, message: str, mode: str
    ) -> Conversation:
        """Devuelve la conversación existente o crea una con título del mensaje."""
        if conversation_id:
            conversation = session.get(Conversation, conversation_id)
            if conversation is None:
                raise ValueError("La conversación indicada no existe.")
            conversation.mode = mode
            conversation.updated_at = datetime.now(timezone.utc)
            return conversation
        conversation = Conversation(
            id=uuid.uuid4().hex,
            title=message.strip()[:256] or "Nueva conversación",
            mode=mode,
        )
        session.add(conversation)
        session.flush()
        return conversation

    def _history(
        self, session: Session, conversation_id: str, exclude_id: str | None = None
    ) -> list[dict[str, str]]:
        """Últimos mensajes previos (excluye el mensaje actual ya persistido)."""
        query = (
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at.desc())
        )
        if exclude_id:
            query = query.where(Message.id != exclude_id)
        rows = session.execute(query.limit(_HISTORY_MESSAGES)).scalars().all()
        return [{"role": row.role, "content": row.content} for row in reversed(rows)]

    def _save_user_message(self, session: Session, conversation: Conversation, message: str) -> Message:
        row = Message(
            id=uuid.uuid4().hex,
            conversation_id=conversation.id,
            role="user",
            content=message,
            mode=conversation.mode,
        )
        session.add(row)
        session.flush()
        return row

    def _save_assistant_message(
        self, session: Session, conversation: Conversation, content: str, citations: list[Citation]
    ) -> Message:
        row = Message(
            id=uuid.uuid4().hex,
            conversation_id=conversation.id,
            role="assistant",
            content=content,
            mode=conversation.mode,
            citations=json.dumps([c.as_dict() for c in citations], ensure_ascii=False),
            model=self.settings.chat_model,
        )
        session.add(row)
        conversation.updated_at = datetime.now(timezone.utc)
        session.flush()
        return row

    # --- generador principal ---------------------------------------------

    async def stream(self, turn: ChatTurn) -> AsyncIterator[dict[str, object]]:
        """Genera los eventos de la respuesta (un dict por evento SSE)."""
        settings = self.settings
        mode = turn.mode
        citations: list[Citation] = []
        accumulated: list[str] = []

        # 1. conversación + mensaje del usuario (persistidos de inmediato)
        with session_scope(self._session_factory) as session:
            conversation = self._conversation(session, turn.conversation_id, turn.message, mode)
            user_message = self._save_user_message(session, conversation, turn.message)
            conversation_id = conversation.id
            user_message_id = user_message.id

        yield {
            "type": "meta",
            "conversation_id": conversation_id,
            "user_message_id": user_message_id,
            "mode": mode,
            "model": settings.chat_model,
        }

        # 2. recuperación (ambos modos consultan la biblioteca; §10 tutor usa la biblioteca)
        search_result = await self._search.search(
            turn.message,
            subject=turn.subject,
            document_id=turn.document_ids[0] if len(turn.document_ids) == 1 else None,
            top_k=turn.top_k,
        )
        hits = list(search_result.items)
        if len(turn.document_ids) > 1:
            allowed = set(turn.document_ids)
            hits = [hit for hit in hits if hit.document_id in allowed]

        context_text, used_sources = build_context(hits, settings.context_max_chars)
        citations = [
            Citation(
                number=source.number,
                chunk_id=source.hit.chunk_id,
                document_id=source.hit.document_id,
                document_title=source.hit.document_title,
                chapter=source.hit.chapter,
                section=source.hit.section,
                page_start=source.hit.page_start,
                page_end=source.hit.page_end,
                content_type=source.hit.content_type,
                subject=source.hit.subject,
                format=source.hit.format,
                score=source.hit.score,
            )
            for source in used_sources
        ]

        yield {
            "type": "context",
            "sources": [c.as_dict() for c in citations],
            "search_mode": search_result.mode_used,
            "warnings": search_result.warnings,
            "stats": context_stats(context_text),
        }

        # 3. modo biblioteca sin evidencia: respuesta determinista sin modelo
        if mode == "biblioteca" and not citations:
            yield {"type": "token", "text": NO_EVIDENCE_TEXT}
            accumulated.append(NO_EVIDENCE_TEXT)
            with session_scope(self._session_factory) as session:
                conversation = session.get(Conversation, conversation_id)
                assistant = self._save_assistant_message(session, conversation, NO_EVIDENCE_TEXT, [])
                message_id = assistant.id
            yield {"type": "done", "message_id": message_id, "citations": [], "no_evidence": True}
            return

        # 4. validación del modelo de chat (§4: no asumir etiquetas instaladas)
        try:
            installed = [m.name for m in await self._ollama.list_models()]
        except Exception as exc:
            yield {
                "type": "error",
                "message": f"Ollama no está accesible en {settings.ollama_url}: {type(exc).__name__}",
            }
            return
        if not any(model_matches(settings.chat_model, name) for name in installed):
            available = ", ".join(installed) if installed else "ninguno"
            yield {
                "type": "error",
                "message": (
                    f"El modelo de chat «{settings.chat_model}» no está instalado en Ollama. "
                    f"Modelos disponibles: {available}. Instálalo con "
                    f"`ollama pull {settings.chat_model}` o cambia PKAI_CHAT_MODEL."
                ),
            }
            return

        # 5. historial reciente + prompt según modo
        with session_scope(self._session_factory) as session:
            history = self._history(session, conversation_id, exclude_id=user_message_id)

        system_prompt = (
            SYSTEM_PROMPT_LIBRARY
            if mode == "biblioteca"
            else tutor_system_prompt(turn.tutor_mode, turn.knowledge_level)
        )
        if mode == "biblioteca":
            user_content = (
                f"Contexto recuperado de la biblioteca del usuario:\n\n{context_text}\n\n"
                f"Pregunta: {turn.message}"
            )
        elif citations:
            user_content = (
                f"Fuentes de la biblioteca del usuario disponibles (cita con [n] si las usas):\n\n"
                f"{context_text}\n\nPregunta: {turn.message}"
            )
        else:
            user_content = turn.message

        messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
        messages.extend(history)
        messages.append({"role": "user", "content": user_content})

        # 6. generación en streaming; se persiste lo acumulado aunque interrumpa
        try:
            async for fragment, done, _payload in self._ollama.chat_stream(
                model=settings.chat_model,
                messages=messages,
                options={"temperature": settings.chat_temperature, "num_ctx": settings.chat_num_ctx},
            ):
                if fragment:
                    accumulated.append(fragment)
                    yield {"type": "token", "text": fragment}
                if done:
                    break
        except OllamaGenerationError as exc:
            partial = "".join(accumulated)
            note = f"{partial}\n\n[Generación interrumpida: {exc}]" if partial else f"[Generación interrumpida: {exc}]"
            with session_scope(self._session_factory) as session:
                conversation = session.get(Conversation, conversation_id)
                assistant = self._save_assistant_message(session, conversation, note, citations)
                message_id = assistant.id
            yield {"type": "error", "message": str(exc)}
            yield {
                "type": "done",
                "message_id": message_id,
                "citations": [c.as_dict() for c in citations],
                "no_evidence": False,
            }
            return

        text = "".join(accumulated)
        with session_scope(self._session_factory) as session:
            conversation = session.get(Conversation, conversation_id)
            assistant = self._save_assistant_message(session, conversation, text, citations)
            message_id = assistant.id
        yield {
            "type": "done",
            "message_id": message_id,
            "citations": [c.as_dict() for c in citations],
            "no_evidence": False,
        }
