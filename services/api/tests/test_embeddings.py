"""Pruebas del servicio de embeddings (Fase 3, criterio §22: generar embeddings)."""

from __future__ import annotations

import asyncio

import pytest

from app.rag.embeddings.service import EmbeddingError, EmbeddingService
from tests.helpers_rag import make_embed_mixed_dims_transport, make_embed_transport


def test_embed_texts_returns_one_vector_per_text() -> None:
    service = EmbeddingService("http://ollama.test", "embeddinggemma", transport=make_embed_transport())
    vectors = asyncio.run(service.embed_texts(["texto uno", "texto dos"]))
    assert len(vectors) == 2
    assert len({len(v) for v in vectors}) == 1  # dimensiones homogéneas
    assert vectors[0] != vectors[1]


def test_embed_batching_splits_requests(monkeypatch) -> None:
    captured: list[dict] = []
    service = EmbeddingService(
        "http://ollama.test", "embeddinggemma", transport=make_embed_transport(capture=captured)
    )
    monkeypatch.setattr("app.rag.embeddings.service._HTTP_BATCH", 2)
    asyncio.run(service.embed_texts([f"texto {i}" for i in range(5)]))
    assert [len(call["input"]) for call in captured] == [2, 2, 1]  # lotes de 2
    assert all(call["model"] == "embeddinggemma" for call in captured)


def test_embed_query_applies_configured_prefix() -> None:
    captured: list[dict] = []
    service = EmbeddingService(
        "http://ollama.test",
        "embeddinggemma",
        query_prefix="task: search result | query: ",
        transport=make_embed_transport(capture=captured),
    )
    asyncio.run(service.embed_query("velocidad media"))
    assert captured[0]["input"] == ["task: search result | query: velocidad media"]


def test_duplicate_texts_are_cached_not_recomputed() -> None:
    captured: list[dict] = []
    service = EmbeddingService(
        "http://ollama.test", "embeddinggemma", transport=make_embed_transport(capture=captured)
    )
    first = asyncio.run(service.embed_texts(["mismo texto", "mismo texto"]))
    second = asyncio.run(service.embed_texts(["mismo texto"]))
    assert first[0] == first[1] == second[0]
    assert len(captured) == 1  # solo una llamada: el resto salió de la caché


def test_incomplete_response_raises_clear_error() -> None:
    # respuesta HTTP 200 sin la clave "embeddings"
    import httpx

    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={}))
    service = EmbeddingService("http://ollama.test", "embeddinggemma", transport=transport)
    with pytest.raises(EmbeddingError) as excinfo:
        asyncio.run(service.embed_texts(["hola"]))
    assert "embeddings" in str(excinfo.value)


def test_inconsistent_dimensions_raise_error() -> None:
    service = EmbeddingService(
        "http://ollama.test", "embeddinggemma", transport=make_embed_mixed_dims_transport()
    )
    with pytest.raises(EmbeddingError):
        asyncio.run(service.embed_texts(["a", "b", "c"]))


def test_uninstalled_model_lists_available() -> None:
    service = EmbeddingService(
        "http://ollama.test",
        "embeddinggemma",
        transport=make_embed_transport(installed=("llama3:8b",)),
    )
    with pytest.raises(EmbeddingError) as excinfo:
        asyncio.run(service.check_model_installed())
    assert "llama3:8b" in str(excinfo.value)  # sugiere los disponibles
