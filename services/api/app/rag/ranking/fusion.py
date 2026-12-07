"""Fusión Reciprocal Rank Fusion y eliminación de redundantes (Fase 3, §9).

- ``fuse_rrf`` combina varias listas ordenadas (semántica, léxica, ...) con
  score = Σ 1/(k + posición). ``k`` es configurable (PKAI_RRF_K) y el diseño
  deja sitio a un reranker local posterior (se añadiría como una lista más o
  reordenando la lista fusionada).
- ``drop_redundant`` elimina fragmentos del mismo documento cuyo contenido es
  subcadena de uno ya seleccionado o que arranca por el solapamiento del
  chunking (cola del anterior), conservando siempre el mejor clasificado.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class SearchHit:
    """Resultado de recuperación enriquecido con metadatos de cita."""

    chunk_id: str
    document_id: str
    document_title: str
    content: str
    chapter: str | None = None
    section: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    content_type: str = "text"
    subject: str | None = None
    format: str | None = None
    file_path: str | None = None
    score: float = 0.0
    score_semantic: float | None = None
    score_lexical: float | None = None
    sources: list[str] = field(default_factory=list)  # de dónde salió: semantic/lexical


def fuse_rrf(lists: list[list[SearchHit]], k: int = 60) -> list[SearchHit]:
    """Fusiona listas de resultados por RRF y devuelve una única ordenada."""
    rrf_scores: dict[str, float] = {}
    best: dict[str, SearchHit] = {}

    for hits in lists:
        for position, hit in enumerate(hits, start=1):
            chunk_id = hit.chunk_id
            rrf_scores[chunk_id] = rrf_scores.get(chunk_id, 0.0) + 1.0 / (k + position)
            existing = best.get(chunk_id)
            if existing is None:
                best[chunk_id] = hit
                continue
            # conserva el hit con más texto y completa metadatos y scores de ambas vías
            target = existing if len(existing.content) >= len(hit.content) else hit
            other = existing if target is hit else hit
            target.sources = sorted(set(existing.sources) | set(hit.sources))
            if target.score_semantic is None:
                target.score_semantic = other.score_semantic
            if target.score_lexical is None:
                target.score_lexical = other.score_lexical
            if target.chapter is None:
                target.chapter = other.chapter
            if target.section is None:
                target.section = other.section
            if target.page_start is None:
                target.page_start = other.page_start
            if target.page_end is None:
                target.page_end = other.page_end
            best[chunk_id] = target

    fused: list[SearchHit] = []
    for chunk_id, hit in best.items():
        hit.score = round(rrf_scores[chunk_id], 6)
        fused.append(hit)
    fused.sort(key=lambda h: h.score, reverse=True)
    return fused


def _normalize(text: str) -> str:
    return " ".join(text.split()).lower()


def drop_redundant(hits: list[SearchHit], overlap_words: int = 10) -> list[SearchHit]:
    """Elimina fragmentos redundantes conservando el orden de entrada.

    Un fragmento se considera redundante si su texto está contenido en uno ya
    seleccionado, o si sus primeras palabras coinciden exactamente con la cola
    de un fragmento anterior del mismo documento (el solapamiento que deja el
    chunking). La comparación se hace palabra a palabra para que la
    normalización de espacios no desalinee los recortes.
    """
    selected: list[SearchHit] = []
    for hit in hits:
        normalized = _normalize(hit.content)
        head_words = " ".join(normalized.split()[:overlap_words])
        redundant = False
        for kept in selected:
            if kept.document_id != hit.document_id:
                continue
            kept_normalized = _normalize(kept.content)
            if not normalized or not kept_normalized:
                continue
            if normalized in kept_normalized or kept_normalized in normalized:
                redundant = True
                break
            if head_words and kept_normalized.endswith(head_words):
                redundant = True
                break
        if not redundant:
            selected.append(hit)
    return selected
