"""Búsqueda híbrida: semántica (Qdrant) + léxica (FTS5) fusionadas por RRF.

Flujo de la sección 9 (1-8): recibe la consulta, calcula el embedding, recupera
por las dos vías, aplica filtros, fusiona con Reciprocal Rank Fusion y elimina
resultados redundantes. Cada resultado se valida contra SQLite (fuente de
verdad) para excluir puntos huérfanos de Qdrant y para servir metadatos de
cita autoritativos. Degradación honesta: si Ollama o Qdrant fallan, la búsqueda
sigue funcionando por la vía disponible y el motivo queda informado.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.models import Chunk, Document
from app.rag.embeddings.service import EmbeddingError, EmbeddingService
from app.rag.qdrant_service import QdrantError, QdrantService
from app.rag.ranking.fusion import SearchHit, drop_redundant, fuse_rrf
from app.rag.retrieval.lexical import LexicalSearch

logger = logging.getLogger(__name__)


@dataclass
class SearchResult:
    """Resultado completo de una búsqueda para la API y el chat."""

    query: str
    mode_used: str  # hybrid | semantic | lexical | none
    items: list[SearchHit] = field(default_factory=list)
    took_ms: float = 0.0
    warnings: list[str] = field(default_factory=list)


class SearchService:
    """Orquesta la recuperación semántica, léxica e híbrida."""

    def __init__(
        self,
        settings: Settings,
        session_factory: sessionmaker[Session],
        embedding_service: EmbeddingService | None = None,
        qdrant_service: QdrantService | None = None,
    ) -> None:
        self.settings = settings
        self._session_factory = session_factory
        self._embedding = embedding_service or EmbeddingService(
            settings.ollama_url,
            settings.embedding_model,
            timeout=settings.embed_timeout_seconds,
            query_prefix=settings.embed_query_prefix,
        )
        self._qdrant = qdrant_service or QdrantService(
            settings.qdrant_url, timeout=max(settings.service_timeout_seconds, 5.0)
        )
        self._lexical = LexicalSearch(session_factory)

    async def search(
        self,
        query: str,
        *,
        subject: str | None = None,
        document_id: str | None = None,
        format: str | None = None,
        content_type: str | None = None,
        top_k: int | None = None,
    ) -> SearchResult:
        settings = self.settings
        top_k = top_k or settings.retrieval_top_k
        started = time.perf_counter()
        warnings: list[str] = []
        candidate_lists: list[list[SearchHit]] = []

        # --- vía léxica (FTS5/BM25 sobre SQLite; siempre disponible) ---
        lexical_hits = self._lexical.search(
            query,
            limit=top_k * 3,
            subject=subject,
            document_id=document_id,
            format=format,
            content_type=content_type,
        )
        if lexical_hits:
            candidate_lists.append(lexical_hits)

        # --- vía semántica (embedding + Qdrant) ---
        semantic_hits: list[SearchHit] = []
        try:
            vector = await self._embedding.embed_query(query)
            raw_hits = await self._qdrant.search(
                settings.qdrant_collection,
                vector,
                limit=top_k * 3,
                filters={"subject": subject, "document_id": document_id, "format": format},
                score_threshold=settings.similarity_threshold,
            )
            semantic_hits = self._validate_and_enrich(raw_hits, content_type=content_type)
        except (EmbeddingError, QdrantError) as exc:
            warnings.append(f"búsqueda semántica no disponible: {exc}")
        if semantic_hits:
            candidate_lists.append(semantic_hits)

        # --- fusión ---
        if len(candidate_lists) > 1:
            mode_used = "hybrid"
            fused = fuse_rrf(candidate_lists, k=settings.rrf_k)
        elif candidate_lists:
            mode_used = "semantic" if candidate_lists[0] is semantic_hits else "lexical"
            fused = candidate_lists[0]
        else:
            mode_used = "none"
            fused = []

        if settings.search_dedup:
            fused = drop_redundant(fused)

        took_ms = (time.perf_counter() - started) * 1000
        return SearchResult(
            query=query,
            mode_used=mode_used,
            items=fused[:top_k],
            took_ms=round(took_ms, 1),
            warnings=warnings,
        )

    def _validate_and_enrich(
        self, hits: list, *, content_type: str | None
    ) -> list[SearchHit]:
        """Valida los puntos de Qdrant contra SQLite y construye SearchHit.

        - Descarta puntos huérfanos (documento o fragmento ya borrado de la
          biblioteca): SQLite es la fuente de verdad (§17).
        - Aplica el filtro de tipo de contenido que Qdrant no recibió.
        - Devuelve los metadatos de cita desde la base, no desde el payload
          (que puede estar desactualizado tras una reindexación a medias).
        """
        if not hits:
            return []
        session = self._session_factory()
        try:
            validated: list[SearchHit] = []
            for hit in hits:
                chunk_id = str(hit.payload.get("chunk_id") or "")
                if not chunk_id:
                    continue
                row = session.execute(
                    select(Chunk, Document)
                    .join(Document, Document.id == Chunk.document_id)
                    .where(Chunk.id == chunk_id)
                ).first()
                if row is None:
                    continue
                chunk, document = row
                if content_type and chunk.content_type != content_type:
                    continue
                validated.append(
                    SearchHit(
                        chunk_id=chunk.id,
                        document_id=document.id,
                        document_title=document.title,
                        content=chunk.content,
                        chapter=chunk.chapter,
                        section=chunk.section,
                        page_start=chunk.page_start,
                        page_end=chunk.page_end,
                        content_type=chunk.content_type,
                        subject=document.subject,
                        format=document.format,
                        file_path=document.original_path,
                        score=hit.score,
                        score_semantic=hit.score,
                        sources=["semantic"],
                    )
                )
            validated.sort(key=lambda h: h.score, reverse=True)
            return validated
        finally:
            session.close()
