"""Reconstrucción de índices (Fase 9, §21).

- SQLite FTS5: ``chunks_fts`` es una tabla de contenido externo
  (``content='chunks'``), por lo que la reconstrucción oficial es
  ``INSERT INTO chunks_fts(chunks_fts) VALUES('rebuild')`` — recalcula el
  índice desde los fragmentos reales.
- Qdrant: opcionalmente re-embedding completo por lotes (``reembed=True``);
  si el servicio no está disponible se informa con honestidad y no se toca
  nada. Nunca se inventan puntos reindexados.
"""

from __future__ import annotations

import logging
import math

import httpx
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import Chunk

logger = logging.getLogger(__name__)


def rebuild_indexes(session: Session, settings: Settings, *, reembed: bool = False) -> dict:
    """Reconstruye el índice léxico y, si se pide y es posible, el vectorial."""
    result: dict = {"fts": {}, "qdrant": {}}

    total_chunks = session.execute(select(func.count(Chunk.id))).scalar_one()
    session.execute(text("INSERT INTO chunks_fts(chunks_fts) VALUES('rebuild')"))
    session.commit()
    fts_rows = session.execute(text("SELECT count(*) FROM chunks_fts")).scalar_one()
    result["fts"] = {"command": "rebuild", "chunks": total_chunks, "fts_rows": fts_rows, "consistent": fts_rows == total_chunks}

    points = None
    reachable = False
    try:
        with httpx.Client(timeout=5.0) as client:
            response = client.get(f"{settings.qdrant_url}/collections/{settings.qdrant_collection}")
            reachable = response.status_code == 200
            if reachable:
                points = response.json().get("result", {}).get("points_count")
    except httpx.HTTPError:
        reachable = False
    result["qdrant"] = {
        "reachable": reachable,
        "points_count": points,
        "reembedded": 0,
        "note": None if reachable else "Qdrant no disponible: el índice vectorial no se ha tocado.",
    }

    if reembed and reachable:
        # reutiliza el indexador real de la Fase 3 (embedding + upsert por documento)
        from app.models import Document
        from app.rag.indexing import index_document

        documents = session.execute(select(Document).order_by(Document.title)).scalars().all()
        done = 0
        try:
            for document in documents:
                indexed = index_document(session, settings, document)
                done += indexed
                result["qdrant"]["reembedded"] = done
        except Exception as exc:  # noqa: BLE001 — fallo de red/modelo: informe honesto
            logger.info("Re-embedding interrumpido tras %s puntos: %s", done, type(exc).__name__)
            result["qdrant"]["note"] = f"Re-embedding interrumpido tras {done} puntos: {type(exc).__name__}."
        result["qdrant"]["total_chunks"] = total_chunks

    return result


def index_status(session: Session) -> dict:
    """Estado real de los índices: conteos y consistencia FTS↔chunks."""
    total_chunks = session.execute(select(func.count(Chunk.id))).scalar_one()
    try:
        fts_rows = session.execute(text("SELECT count(*) FROM chunks_fts")).scalar_one()
        fts_ok = fts_rows == total_chunks
    except Exception:  # pragma: no cover — tabla ausente en bases muy antiguas
        fts_rows, fts_ok = None, False
    documents = session.execute(select(func.count(Chunk.document_id).distinct())).scalar_one()
    return {
        "documents": documents,
        "chunks": total_chunks,
        "fts_rows": fts_rows,
        "fts_consistent": fts_ok,
        "needs_reindex": not fts_ok,
    }


def percentile(values: list[float], fraction: float) -> float:
    """Percentil por interpolación simple (p50/p95 de latencias reales)."""
    if not values:
        return 0.0
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)
