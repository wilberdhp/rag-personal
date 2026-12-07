"""Endpoints de chat y conversaciones (Fase 3, §16): streaming SSE con citas.

``POST /chat`` devuelve un stream ``text/event-stream`` con los eventos del
ChatService (meta → context → token* → done | error). Las conversaciones y sus
mensajes persisten en SQLite; ``GET /conversations`` lista, ``GET/{id}``
detalla con mensajes y citas, ``DELETE/{id}`` elimina (mensajes en cascada).
"""

from __future__ import annotations

import json
import logging
import uuid

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select

from app.db.base import session_scope
from app.models import Conversation, Message
from app.rag.generation.chat_service import ChatService, ChatTurn
from app.schemas.chat import (
    ChatRequest,
    CitationOut,
    ConversationDetail,
    ConversationOut,
    MessageOut,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["chat"])


def _conversation_out(session, conversation: Conversation) -> ConversationOut:
    out = ConversationOut.model_validate(conversation)
    out.message_count = int(
        session.execute(
            select(func.count())
            .select_from(Message)
            .where(Message.conversation_id == conversation.id)
        ).scalar_one()
    )
    return out


def _message_out(row: Message) -> MessageOut:
    citations: list[CitationOut] = []
    if row.citations:
        try:
            citations = [CitationOut(**c) for c in json.loads(row.citations)]
        except (ValueError, TypeError):  # pragma: no cover - JSON corrupto
            citations = []
    return MessageOut(
        id=row.id,
        role=row.role,
        content=row.content,
        mode=row.mode,
        citations=citations,
        model=row.model,
        created_at=row.created_at,
    )


@router.post("/chat", summary="Chat con generación streaming (SSE), citas y modos Biblioteca/Aprendizaje")
async def chat(request: Request, body: ChatRequest) -> StreamingResponse:
    service: ChatService = request.app.state.chat_service

    async def event_stream():
        try:
            async for event in service.stream(
                ChatTurn(
                    message=body.message,
                    mode=body.mode,
                    conversation_id=body.conversation_id,
                    subject=body.subject,
                    document_ids=body.document_ids,
                    top_k=body.top_k,
                    tutor_mode=body.tutor_mode,
                    knowledge_level=body.knowledge_level,
                )
            ):
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
        except Exception as exc:  # pragma: no cover - fallo del generador
            logger.exception("Fallo inesperado en el chat")
            yield f"data: {json.dumps({'type': 'error', 'message': f'Error inesperado: {type(exc).__name__}'}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/conversations", response_model=list[ConversationOut], summary="Lista conversaciones")
def list_conversations(request: Request, limit: int = Query(50, ge=1, le=200)) -> list[ConversationOut]:
    session = request.app.state.session_factory()
    try:
        conversations = session.execute(
            select(Conversation).order_by(Conversation.updated_at.desc()).limit(limit)
        ).scalars().all()
        return [_conversation_out(session, conversation) for conversation in conversations]
    finally:
        session.close()


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail, summary="Conversación con mensajes y citas")
def get_conversation(request: Request, conversation_id: str) -> ConversationDetail:
    session = request.app.state.session_factory()
    try:
        conversation = session.get(Conversation, conversation_id)
        if conversation is None:
            raise HTTPException(status_code=404, detail="La conversación no existe.")
        messages = session.execute(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at)
        ).scalars().all()
        return ConversationDetail(
            conversation=_conversation_out(session, conversation),
            messages=[_message_out(row) for row in messages],
        )
    finally:
        session.close()


@router.delete("/conversations/{conversation_id}", summary="Elimina una conversación y sus mensajes")
def delete_conversation(request: Request, conversation_id: str) -> dict[str, object]:
    session_factory = request.app.state.session_factory
    with session_scope(session_factory) as session:
        conversation = session.get(Conversation, conversation_id)
        if conversation is None:
            raise HTTPException(status_code=404, detail="La conversación no existe.")
        title = conversation.title
        session.delete(conversation)
    return {"deleted": True, "conversation_id": conversation_id, "title": title}
