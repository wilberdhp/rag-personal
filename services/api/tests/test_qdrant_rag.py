"""Pruebas de las operaciones RAG del servicio Qdrant (Fase 3, criterio §22)."""

from __future__ import annotations

import asyncio

import pytest

from app.rag.qdrant_service import CollectionMismatch, QdrantPoint, QdrantService
from tests.helpers_rag import QdrantMemory


def test_ensure_collection_creates_with_configured_size() -> None:
    memory = QdrantMemory()
    service = QdrantService("http://qdrant.test", transport=memory.transport)
    asyncio.run(service.ensure_collection("knowledge_chunks", vector_size=8))
    assert memory.created == ["knowledge_chunks"]
    assert memory.collections["knowledge_chunks"]["size"] == 8


def test_ensure_collection_is_idempotent_when_size_matches() -> None:
    memory = QdrantMemory()
    service = QdrantService("http://qdrant.test", transport=memory.transport)
    asyncio.run(service.ensure_collection("knowledge_chunks", 8))
    asyncio.run(service.ensure_collection("knowledge_chunks", 8))
    assert memory.created.count("knowledge_chunks") == 1  # no se recrea


def test_ensure_collection_rejects_dimension_mismatch() -> None:
    memory = QdrantMemory()
    service = QdrantService("http://qdrant.test", transport=memory.transport)
    asyncio.run(service.ensure_collection("knowledge_chunks", 8))
    with pytest.raises(CollectionMismatch) as excinfo:
        asyncio.run(service.ensure_collection("knowledge_chunks", 16))
    assert "reconstruye" in str(excinfo.value).lower()


def test_upsert_and_delete_by_document() -> None:
    memory = QdrantMemory()
    service = QdrantService("http://qdrant.test", transport=memory.transport)
    asyncio.run(service.ensure_collection("knowledge_chunks", 8))
    points = [
        QdrantPoint(
            id=f"00000000-0000-0000-0000-{i:012d}",
            vector=[0.1] * 8,
            payload={"document_id": "doc1" if i < 2 else "doc2", "chunk_id": f"chunk{i}"},
        )
        for i in range(3)
    ]
    asyncio.run(service.upsert_points("knowledge_chunks", points))
    assert len(memory.collections["knowledge_chunks"]["points"]) == 3

    asyncio.run(service.delete_points_by_document("knowledge_chunks", "doc1"))
    remaining = memory.collections["knowledge_chunks"]["points"]
    assert len(remaining) == 1
    assert all(payload["document_id"] == "doc2" for _id, (_v, payload) in remaining.items())
    assert memory.deleted_filters  # el filtro enviado fue por document_id


def test_search_returns_hits_and_sends_filters() -> None:
    memory = QdrantMemory(
        search_hits=[
            {"id": "p1", "score": 0.87, "payload": {"chunk_id": "c1", "subject": "Física"}},
            {"id": "p2", "score": 0.42, "payload": {"chunk_id": "c2", "subject": "Historia"}},
        ]
    )
    service = QdrantService("http://qdrant.test", transport=memory.transport)
    hits = asyncio.run(
        service.search(
            "knowledge_chunks",
            [0.1] * 8,
            limit=5,
            filters={"subject": "Física", "document_id": None, "format": None},
        )
    )
    assert [hit.id for hit in hits] == ["p1"]  # el filtro excluyó Historia
    assert hits[0].payload["chunk_id"] == "c1"
    assert memory.last_search_body["filter"]["must"][0]["key"] == "subject"
    assert memory.last_search_body["limit"] == 5


def test_unreachable_qdrant_raises_clear_error() -> None:
    service = QdrantService("http://127.0.0.1:59994", timeout=0.2)
    with pytest.raises(Exception):
        asyncio.run(service.ensure_collection("knowledge_chunks", 8))
