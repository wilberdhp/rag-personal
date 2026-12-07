"""Evaluación del RAG (Fase 9, §21 «Evaluación del RAG» + §22).

§22 exige registrar por pregunta: fuente esperada, fragmento esperado,
resultados recuperados, calidad y precisión de las citas. Este módulo ejecuta
la recuperación REAL (léxica por defecto; híbrida opcional si los servicios
responden) sobre los casos almacenados y calcula métricas estándar:

- ``hit@k``: proporción de casos cuya fuente esperada aparece en los k
  resultados.
- ``MRR``: media del recíproco del puesto de la primera fuente correcta.
- ``precisión de citas``: por caso, fracción de resultados recuperados que
  pertenecen a la fuente esperada (los resultados de otras fuentes son citas
  incorrectas); la métrica agregada es la media.

Si un caso no encuentra su fuente, se registra tal cual: la evaluación sirve
para comparar configuraciones, no para embellecer resultados.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.models import RagEvalCase, RagEvalRun
from app.rag.retrieval.lexical import LexicalSearch
from app.rag.retrieval.search_service import SearchService


def _services(settings: Settings, session_factory: sessionmaker[Session]):
    lexical = LexicalSearch(session_factory)
    hybrid = SearchService(settings, session_factory)
    return lexical, hybrid


async def run_evaluation(
    session: Session,
    session_factory: sessionmaker[Session],
    settings: Settings,
    *,
    top_k: int = 5,
    use_hybrid: bool = False,
) -> dict:
    """Ejecuta la evaluación completa y persiste la corrida con sus métricas."""
    top_k = max(1, min(int(top_k), 20))
    cases = session.execute(select(RagEvalCase).order_by(RagEvalCase.created_at)).scalars().all()
    if not cases:
        raise ValueError("No hay casos de evaluación: añade primero algunas preguntas con su fuente esperada.")

    lexical, hybrid = _services(settings, session_factory)
    warnings: list[str] = []
    hybrid_used = False
    results: list[dict] = []

    for case in cases:
        retrieved: list[dict] = []
        if use_hybrid:
            try:
                search_result = await hybrid.search(case.question, top_k=top_k)
                hits = search_result.items
                hybrid_used = search_result.mode_used != "none"
                if search_result.warnings:
                    warnings.extend(f"[{case.id[:8]}] {warning}" for warning in search_result.warnings[:2])
            except Exception as exc:  # noqa: BLE001 — sin servicios semánticos: cae a léxica
                warnings.append(f"[{case.id[:8]}] híbrida no disponible ({type(exc).__name__}); se usó léxica.")
                hits = lexical.search(case.question, limit=top_k)
        else:
            hits = lexical.search(case.question, limit=top_k)

        retrieved = [
            {
                "document_id": hit.document_id,
                "document_title": hit.document_title,
                "chunk_id": hit.chunk_id,
                "score": round(float(hit.score), 4),
                "page_start": hit.page_start,
            }
            for hit in hits
        ]
        expected = case.expected_document_title.strip().casefold()
        rank = next(
            (position for position, item in enumerate(retrieved, start=1) if item["document_title"].strip().casefold() == expected),
            None,
        )
        # fragmento esperado: ¿aparece (normalizado) en algún resultado recuperado?
        fragment_found = None
        if case.expected_fragment:
            needle = " ".join(case.expected_fragment.split()).casefold()
            fragment_found = any(
                needle in " ".join(item.get("document_title", "").split()).casefold()
                or needle in _hit_content(session, item["chunk_id"])
                for item in retrieved
            )
        # precisión de citas: fracción de resultados que pertenecen a la fuente esperada
        relevant = sum(1 for item in retrieved if item["document_title"].strip().casefold() == expected)
        precision = (relevant / len(retrieved) if retrieved else 0.0)
        results.append(
            {
                "case_id": case.id,
                "question": case.question,
                "expected_document_title": case.expected_document_title,
                "expected_fragment": case.expected_fragment,
                "found": rank is not None,
                "rank": rank,
                "reciprocal_rank": (1.0 / rank if rank else 0.0),
                "citation_precision": round(precision, 4),
                "fragment_found": fragment_found,
                "retrieved": retrieved,
            }
        )

    hits = sum(1 for item in results if item["found"])
    mrr = sum(item["reciprocal_rank"] for item in results) / len(results)
    citation_precision = sum(item["citation_precision"] for item in results) / len(results)
    fragment_checked = [item for item in results if item["fragment_found"] is not None]
    fragment_rate = (
        sum(1 for item in fragment_checked if item["fragment_found"]) / len(fragment_checked)
        if fragment_checked
        else None
    )

    run = RagEvalRun(
        top_k=top_k,
        total_cases=len(results),
        hits=hits,
        hit_rate=round(hits / len(results), 4),
        mrr=round(mrr, 4),
        citation_precision=round(citation_precision, 4),
        hybrid_used=hybrid_used,
        warnings=warnings[:20],
        results=results,
    )
    session.add(run)
    session.commit()
    return {
        "id": run.id,
        "top_k": run.top_k,
        "total_cases": run.total_cases,
        "hits": run.hits,
        "hit_rate": run.hit_rate,
        "mrr": run.mrr,
        "citation_precision": run.citation_precision,
        "fragment_match_rate": round(fragment_rate, 4) if fragment_rate is not None else None,
        "hybrid_used": run.hybrid_used,
        "warnings": run.warnings,
        "results": run.results,
        "created_at": run.created_at.isoformat(),
    }


def _hit_content(session: Session, chunk_id: str) -> str:
    from app.models import Chunk

    chunk = session.get(Chunk, chunk_id)
    return " ".join(chunk.content.split()).casefold() if chunk else ""
