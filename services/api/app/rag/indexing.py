"""Indexación de fragmentos en Qdrant (Fase 3, sección 9 de la especificación).

- Los puntos usan el ID del fragmento (UUID con guiones) para que una
  reindexación actualice en lugar de duplicar (además se borran primero los
  puntos del documento por filtro de payload).
- El payload guarda todo lo que exige la especificación: document_id,
  chunk_id, texto, título, capítulo, sección, páginas, categoría, tipo de
  contenido, ruta del archivo, formato y fecha de indexación.
- El resultado se verifica (respuesta de upsert con ``wait=true``) antes de
  marcar el documento como "indexed" (regla nº 21).
- Sin Ollama/Qdrant disponibles, el documento queda "processed" y el trabajo
  registra la indexación como pendiente con el motivo.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import Chunk, Document, utcnow
from app.rag.embeddings.service import EmbeddingError, EmbeddingService
from app.rag.qdrant_service import QdrantError, QdrantPoint, QdrantService

logger = logging.getLogger(__name__)

__all__ = [
    "EmbeddingError",
    "QdrantError",
    "index_document",
    "point_id_for",
    "remove_document_points",
]


def point_id_for(chunk_id: str) -> str:
    """Convierte el id hex del chunk en UUID con guiones (formato de Qdrant)."""
    clean = chunk_id.replace("-", "")
    return f"{clean[:8]}-{clean[8:12]}-{clean[12:16]}-{clean[16:20]}-{clean[20:]}"


def _embedding_service(settings: Settings) -> EmbeddingService:
    return EmbeddingService(
        settings.ollama_url,
        settings.embedding_model,
        timeout=settings.embed_timeout_seconds,
        query_prefix=settings.embed_query_prefix,
    )


def _qdrant_service(settings: Settings) -> QdrantService:
    return QdrantService(settings.qdrant_url, timeout=max(settings.service_timeout_seconds, 5.0))


def _point_payload(chunk: Chunk, document: Document, indexed_at: str) -> dict[str, object]:
    return {
        "document_id": document.id,
        "chunk_id": chunk.id,
        "text": chunk.content,
        "title": document.title,
        "chapter": chunk.chapter,
        "section": chunk.section,
        "page_start": chunk.page_start,
        "page_end": chunk.page_end,
        "subject": document.subject,
        "content_type": chunk.content_type,
        "file_path": document.original_path,
        "format": document.format,
        "indexed_at": indexed_at,
    }


async def _index_document_async(
    session: Session,
    settings: Settings,
    document: Document,
    *,
    embedding_service: EmbeddingService | None = None,
    qdrant_service: QdrantService | None = None,
) -> tuple[bool, str]:
    # el worker añade los chunks en esta misma sesión sin autoflush:
    # volcarlos antes de consultar (si no, la consulta no los ve)
    session.flush()
    chunks = (
        session.query(Chunk)
        .filter(Chunk.document_id == document.id)
        .order_by(Chunk.seq)
        .all()
    )
    if not chunks:
        return False, "sin fragmentos que indexar"

    embedding = embedding_service or _embedding_service(settings)
    await embedding.check_model_installed()
    vectors = await embedding.embed_texts([chunk.content for chunk in chunks])
    dimension = embedding.dimension(vectors)

    qdrant = qdrant_service or _qdrant_service(settings)
    collection = settings.qdrant_collection
    await qdrant.ensure_collection(collection, dimension)
    # reindexación sin duplicados: primero los puntos previos del documento
    await qdrant.delete_points_by_document(collection, document.id)

    indexed_at = datetime.now(timezone.utc).isoformat()
    points = [
        QdrantPoint(
            id=point_id_for(chunk.id),
            vector=vector,
            payload=_point_payload(chunk, document, indexed_at),
        )
        for chunk, vector in zip(chunks, vectors)
    ]
    await qdrant.upsert_points(collection, points)

    for chunk in chunks:
        chunk.qdrant_point_id = point_id_for(chunk.id)
        chunk.indexed_at = utcnow()
        chunk.embedding_model = settings.embedding_model
    document.status = "indexed"
    document.embedding_model = settings.embedding_model
    document.indexing_config = json.dumps(
        {"collection": collection, "vector_size": dimension, "distance": "Cosine"}
    )
    return True, (
        f"{len(points)} fragmentos indexados en «{collection}» "
        f"(modelo {settings.embedding_model}, dim {dimension})"
    )


def index_document(
    session: Session,
    settings: Settings,
    document: Document,
    *,
    embedding_service: EmbeddingService | None = None,
    qdrant_service: QdrantService | None = None,
) -> tuple[bool, str]:
    """Indexa los fragmentos del documento (llamada síncrona desde el worker).

    ``embedding_service``/``qdrant_service`` permiten inyectar instancias con
    transporte simulado en las pruebas.
    """
    try:
        return asyncio.run(
            _index_document_async(
                session,
                settings,
                document,
                embedding_service=embedding_service,
                qdrant_service=qdrant_service,
            )
        )
    except (EmbeddingError, QdrantError) as exc:
        logger.warning("Indexación pendiente para %s: %s", document.id, exc)
        return False, f"indexación pendiente: {exc}"


def remove_document_points(
    settings: Settings, document_id: str, *, qdrant_service: QdrantService | None = None
) -> tuple[bool, str]:
    """Elimina del índice los puntos del documento borrado (criterio §22).

    Si Qdrant no está accesible, se devuelve False con el motivo: los puntos
    huérfanos quedarán excluidos de la búsqueda por validación contra SQLite,
    y se podrán purgar reconstruyendo el índice.
    """
    qdrant = qdrant_service or _qdrant_service(settings)

    async def _run() -> int:
        return await qdrant.delete_points_by_document(settings.qdrant_collection, document_id)

    try:
        asyncio.run(_run())
        return True, "fragmentos eliminados del índice vectorial"
    except QdrantError as exc:
        logger.warning("No se pudieron borrar puntos de %s: %s", document_id, exc)
        return False, (
            "el documento se borró de la biblioteca, pero sus fragmentos seguirán en Qdrant "
            f"hasta reconstruir el índice ({exc})"
        )
