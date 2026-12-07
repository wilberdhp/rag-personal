"""Pruebas de rendimiento reales (Fase 9, §21 «Pruebas de rendimiento»).

Lanza consultas derivadas del contenido real de los fragmentos y mide las
latencias de la vía léxica (FTS5/BM25, siempre disponible) y de la vía
híbrida (si Ollama/Qdrant responden). Persiste p50/p95 y los conteos del
índice; los avisos explican qué no se pudo medir — nada simulado.
"""

from __future__ import annotations

import random
import time

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.maintenance.reindex import index_status, percentile
from app.models import BenchmarkResult, Chunk
from app.rag.retrieval.lexical import LexicalSearch


def _queries_from_data(session: Session, *, count: int) -> list[str]:
    """Consultas construidas a partir de fragmentos reales (no inventadas)."""
    chunks = session.execute(select(Chunk.content).limit(500)).scalars().all()
    if not chunks:
        return []
    queries: list[str] = []
    for content in chunks:
        words = [word for word in content.split() if len(word) > 4][:8]
        if len(words) >= 3:
            queries.append(" ".join(words[:6]))
        if len(queries) >= count:
            break
    return queries


def run_benchmark(
    session: Session,
    session_factory: sessionmaker[Session],
    settings: Settings,
    *,
    queries: int = 10,
    top_k: int = 8,
) -> dict:
    """Mide latencias reales y persiste el resultado del benchmark."""
    queries = max(1, min(int(queries), 50))
    top_k = max(1, min(int(top_k), 20))
    query_list = _queries_from_data(session, count=queries)
    notes: list[str] = []
    if not query_list:
        notes.append("No hay fragmentos indexados: importe documentos para medir con datos reales.")

    lexical = LexicalSearch(session_factory)
    lexical_ms: list[float] = []
    hybrid_available = False
    hybrid_ms: list[float] = []
    if query_list:
        for query in query_list:
            started = time.perf_counter()
            lexical.search(query, limit=top_k)
            lexical_ms.append((time.perf_counter() - started) * 1000.0)

        hybrid_available = _probe_hybrid(settings, notes)
        if hybrid_available:
            hybrid = _build_hybrid(session_factory, settings)
            import asyncio

            for query in query_list:
                started = time.perf_counter()
                try:
                    asyncio.run(hybrid.search(query, top_k=top_k))
                    hybrid_ms.append((time.perf_counter() - started) * 1000.0)
                except Exception as exc:  # noqa: BLE001 — informe honesto por consulta
                    notes.append(f"Híbrida falló en una consulta: {type(exc).__name__}.")
                    break
            if not hybrid_ms:
                hybrid_available = False

    result = BenchmarkResult(
        queries=len(query_list),
        lexical_p50_ms=round(percentile(lexical_ms, 0.50), 3),
        lexical_p95_ms=round(percentile(lexical_ms, 0.95), 3),
        hybrid_p50_ms=round(percentile(hybrid_ms, 0.50), 3) if hybrid_ms else None,
        hybrid_p95_ms=round(percentile(hybrid_ms, 0.95), 3) if hybrid_ms else None,
        hybrid_available=hybrid_available,
        index_counts=index_status(session),
        notes=notes,
    )
    session.add(result)
    session.commit()
    return {
        "id": result.id,
        "queries": result.queries,
        "lexical_p50_ms": result.lexical_p50_ms,
        "lexical_p95_ms": result.lexical_p95_ms,
        "hybrid_p50_ms": result.hybrid_p50_ms,
        "hybrid_p95_ms": result.hybrid_p95_ms,
        "hybrid_available": result.hybrid_available,
        "index_counts": result.index_counts,
        "notes": result.notes,
        "created_at": result.created_at.isoformat(),
    }


def _probe_hybrid(settings: Settings, notes: list[str]) -> bool:
    """Comprueba si Ollama y Qdrant responden antes de medir la vía híbrida."""
    import httpx

    try:
        with httpx.Client(timeout=3.0) as client:
            ollama_ok = client.get(f"{settings.ollama_url}/api/tags").status_code == 200
            qdrant_ok = (
                client.get(f"{settings.qdrant_url}/collections/{settings.qdrant_collection}").status_code == 200
            )
    except httpx.HTTPError:
        notes.append("Servicios semánticos no disponibles: solo se mide la vía léxica.")
        return False
    if not ollama_ok:
        notes.append("Ollama no disponible: solo se mide la vía léxica.")
    if not qdrant_ok:
        notes.append("Qdrant no disponible o colección vacía: solo se mide la vía léxica.")
    return ollama_ok and qdrant_ok


def _build_hybrid(session_factory: sessionmaker[Session], settings: Settings):
    from app.rag.retrieval.search_service import SearchService

    return SearchService(settings, session_factory)
