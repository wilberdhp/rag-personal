"""Endpoints de búsqueda (Fase 3, §16): POST /search y GET /search/history."""

from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Query, Request
from sqlalchemy import select

from app.db.base import session_scope
from app.models import SearchHistory
from app.rag.retrieval.search_service import SearchService, SearchResult
from app.schemas.search import (
    SearchHitOut,
    SearchHistoryOut,
    SearchRequest,
    SearchResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/search", tags=["search"])


def _hit_out(hit) -> SearchHitOut:
    return SearchHitOut(
        chunk_id=hit.chunk_id,
        document_id=hit.document_id,
        document_title=hit.document_title,
        content=hit.content,
        chapter=hit.chapter,
        section=hit.section,
        page_start=hit.page_start,
        page_end=hit.page_end,
        content_type=hit.content_type,
        subject=hit.subject,
        format=hit.format,
        file_path=hit.file_path,
        score=hit.score,
        score_semantic=hit.score_semantic,
        score_lexical=hit.score_lexical,
        sources=list(hit.sources),
    )


@router.post("", response_model=SearchResponse, summary="Búsqueda híbrida (semántica + léxica + RRF)")
async def search(request: Request, body: SearchRequest) -> SearchResponse:
    service: SearchService = request.app.state.search_service
    session_factory = request.app.state.session_factory
    settings = request.app.state.settings

    result: SearchResult = await service.search(
        body.query,
        subject=body.subject,
        document_id=body.document_id,
        format=body.format,
        content_type=body.content_type,
        top_k=body.top_k,
    )

    # historial (mejor esfuerzo: nunca bloquea la respuesta de búsqueda)
    try:
        filters = {
            key: value
            for key, value in {
                "subject": body.subject,
                "document_id": body.document_id,
                "format": body.format,
                "content_type": body.content_type,
            }.items()
            if value
        }
        with session_scope(session_factory) as session:
            session.add(
                SearchHistory(
                    query=body.query[:1000],
                    mode_used=result.mode_used,
                    filters=json.dumps(filters, ensure_ascii=False) if filters else None,
                    results_count=len(result.items),
                )
            )
    except Exception:  # pragma: no cover - defensivo
        logger.warning("No se pudo registrar la búsqueda en el historial", exc_info=True)

    return SearchResponse(
        query=result.query,
        mode_used=result.mode_used,
        total=len(result.items),
        took_ms=result.took_ms,
        warnings=result.warnings,
        items=[_hit_out(hit) for hit in result.items],
    )


@router.get(
    "/history",
    response_model=list[SearchHistoryOut],
    summary="Últimas búsquedas registradas",
)
def search_history(request: Request, limit: int = Query(20, ge=1, le=100)) -> list[SearchHistoryOut]:
    session_factory = request.app.state.session_factory
    settings = request.app.state.settings
    session = session_factory()
    try:
        rows = session.execute(
            select(SearchHistory)
            .order_by(SearchHistory.created_at.desc(), SearchHistory.id.desc())
            .limit(min(limit, settings.search_history_limit))
        ).scalars().all()
    finally:
        session.close()
    return [SearchHistoryOut.model_validate(row) for row in rows]
