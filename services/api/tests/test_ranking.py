"""Pruebas de fusión RRF, eliminación de redundantes y contexto (Fase 3)."""

from __future__ import annotations

import pytest

from app.ingestion.chunking.chunker import estimate_tokens
from app.rag.context.builder import build_context
from app.rag.ranking.fusion import SearchHit, drop_redundant, fuse_rrf
from app.rag.retrieval.lexical import fts_match_query


def _hit(chunk_id: str, content: str, document_id: str = "doc1", **kwargs) -> SearchHit:
    return SearchHit(
        chunk_id=chunk_id,
        document_id=document_id,
        document_title="Documento de prueba",
        content=content,
        **kwargs,
    )


def test_rrf_fusion_prefers_cross_list_agreement() -> None:
    semantic = [
        _hit("c1", "texto uno", score_semantic=0.9, sources=["semantic"]),
        _hit("c2", "texto dos", score_semantic=0.8, sources=["semantic"]),
        _hit("c3", "texto tres", score_semantic=0.7, sources=["semantic"]),
    ]
    lexical = [
        _hit("c1", "texto uno", score_lexical=0.9, sources=["lexical"]),
        _hit("c2", "texto dos", score_lexical=0.8, sources=["lexical"]),
    ]
    fused = fuse_rrf([semantic, lexical], k=60)
    # c1 va primero en ambas listas → primero; c2 en ambas → segundo; c3 solo en una
    assert [hit.chunk_id for hit in fused[:2]] == ["c1", "c2"]
    assert fused[0].score == pytest.approx(2 / (60 + 1), rel=1e-4)
    assert fused[0].score_semantic is not None and fused[0].score_lexical is not None
    assert set(fused[0].sources) == {"semantic", "lexical"}


def test_drop_redundant_removes_overlap_and_substrings() -> None:
    base = " ".join(f"palabra{i}" for i in range(50))
    hits = [
        _hit("c1", base),
        _hit("c2", base[-100:] + " " + "continuación distinta del fragmento siguiente"),  # solapamiento
        _hit("c3", base[:200]),  # subcadena de c1
        _hit("c4", "contenido totalmente distinto de otro documento", document_id="doc2"),
    ]
    kept = drop_redundant(hits)
    assert [hit.chunk_id for hit in kept] == ["c1", "c4"]


def test_fts_match_query_sanitizes_operators() -> None:
    assert fts_match_query('velocidad "media" (cinemática)') == '"velocidad" "media" "cinemática"'
    assert fts_match_query("a -x") == ""  # términos de 1 carácter se descartan
    assert fts_match_query("   ") == ""


def test_build_context_numbers_sources_and_respects_limit() -> None:
    hits = [
        _hit(f"c{i}", f"Contenido del fragmento {i}. " * 10, chapter="Capítulo", page_start=i)
        for i in range(1, 5)
    ]
    context, sources = build_context(hits, max_chars=700)
    assert "[1]" in context and "[2]" in context
    assert len(sources) < len(hits)  # se cortó por el límite
    assert len(context) <= 700
    assert sources[0].hit.chapter == "Capítulo" and sources[0].hit.page_start == 1
    assert all(source.number == index for index, source in enumerate(sources, start=1))
    # el token estimado nunca es cero para texto real
    assert estimate_tokens(context) > 0
