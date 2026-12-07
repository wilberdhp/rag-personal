"""Construcción del contexto para el modelo (Fase 3, §9: flujo de consulta 8-9).

El contexto se numera ``[1]..[n]`` y cada bloque lleva la cabecera con los
metadatos reales del fragmento (documento, capítulo, sección, páginas), de
modo que las citas del modelo se correspondan con fuentes recuperadas y no
con números inventados. Respeta el límite de caracteres configurado.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.ingestion.chunking.chunker import estimate_tokens
from app.rag.ranking.fusion import SearchHit


@dataclass
class ContextSource:
    """Fuente incluida en el contexto, con su número de cita."""

    number: int
    hit: SearchHit
    chars: int


def _header(source_number: int, hit: SearchHit) -> str:
    location: list[str] = [f"[{source_number}] {hit.document_title}"]
    if hit.format:
        location.append(f"formato: {hit.format}")
    if hit.subject:
        location.append(f"categoría: {hit.subject}")
    if hit.chapter:
        location.append(f"capítulo: {hit.chapter}")
    if hit.section and hit.section != hit.chapter:
        location.append(f"sección: {hit.section}")
    if hit.page_start:
        pages = f"p. {hit.page_start}" + (f"-{hit.page_end}" if hit.page_end and hit.page_end != hit.page_start else "")
        location.append(pages)
    return " · ".join(location)


def build_context(hits: list[SearchHit], max_chars: int) -> tuple[str, list[ContextSource]]:
    """Construye el bloque de contexto numerado; corta cuando agota ``max_chars``.

    Devuelve ``(texto, fuentes_usadas)``; las fuentes usadas son las que el
    backend ofrece como citas al frontend (nunca las que no entraron).
    """
    parts: list[str] = []
    used: list[ContextSource] = []
    budget = max_chars

    for index, hit in enumerate(hits, start=1):
        block = f"{_header(index, hit)}\n{hit.content}"
        if len(block) > budget:
            if not parts:
                # un único fragmento mayor que el límite: se recorta honestamente
                block = block[:budget]
                parts.append(block)
                used.append(ContextSource(number=index, hit=hit, chars=budget))
            break
        parts.append(block)
        used.append(ContextSource(number=index, hit=hit, chars=len(block)))
        budget -= len(block)

    context = "\n\n".join(parts)
    return context, used


def context_stats(text: str) -> dict[str, int]:
    """Estadísticas del contexto construido (caracteres y tokens estimados)."""
    return {"chars": len(text), "tokens_estimated": estimate_tokens(text)}
