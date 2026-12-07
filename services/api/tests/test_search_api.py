"""Pruebas de la API de búsqueda (Fase 3): híbrida, filtros e historial."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.rag.embeddings.service import EmbeddingService
from app.rag.qdrant_service import QdrantService
from app.rag.retrieval.search_service import SearchService
from tests.helpers_rag import QdrantMemory, make_embed_transport

PHYSICS_CHUNK = (
    "La velocidad media se define como el cambio de posición dividido entre el "
    "tiempo empleado en el recorrido del movimiento."
)
HISTORY_CHUNK = (
    "La revolución francesa transformó la estructura social de Francia a partir "
    "del año 1789 con la caída de la monarquía absoluta."
)


def _seed_documents(app, chunks: list[tuple[str, str, str]]) -> list[str]:
    """Crea documentos y fragmentos directamente en SQLite (tests de recuperación)."""
    from app.models import Chunk, Document

    chunk_ids = []
    with app.state.session_factory() as session:
        for content, subject, title in chunks:
            document = Document(
                id=uuid.uuid4().hex,
                title=title,
                original_name=f"{title.lower().replace(' ', '-')}.md",
                format="markdown",
                subject=subject,
                original_path=f"documents/{uuid.uuid4().hex}/original.md",
                sha256=uuid.uuid4().hex,
                size_bytes=len(content),
                status="processed",
            )
            session.add(document)
            session.flush()
            chunk = Chunk(
                id=uuid.uuid4().hex,
                document_id=document.id,
                seq=0,
                content=content,
                content_type="text",
                token_count=20,
            )
            session.add(chunk)
            session.commit()
            chunk_ids.append(chunk.id)
    return chunk_ids


def _with_search_mocks(app, qdrant_memory: QdrantMemory) -> None:
    """Sustituye el SearchService por uno con transports simulados."""
    settings = app.state.settings
    app.state.search_service = SearchService(
        settings,
        app.state.session_factory,
        embedding_service=EmbeddingService(
            settings.ollama_url,
            settings.embedding_model,
            timeout=settings.embed_timeout_seconds,
            transport=make_embed_transport(),
        ),
        qdrant_service=QdrantService(
            settings.qdrant_url,
            timeout=settings.service_timeout_seconds,
            transport=qdrant_memory.transport,
        ),
    )


def test_hybrid_search_fuses_semantic_and_lexical(test_settings) -> None:
    app = create_app(test_settings)
    chunk_ids = _seed_documents(
        app,
        [
            (PHYSICS_CHUNK, "Física", "Apuntes de física"),
            (HISTORY_CHUNK, "Historia", "Historia moderna"),
        ],
    )
    # la vía semántica devuelve el fragmento de física (también top léxico) y
    # un punto huérfano que debe filtrarse al validar contra SQLite
    qdrant = QdrantMemory(
        search_hits=[
            {"id": "p1", "score": 0.92, "payload": {"chunk_id": chunk_ids[0]}},
            {"id": "p2", "score": 0.61, "payload": {"chunk_id": "chunk-borrado"}},
        ]
    )
    _with_search_mocks(app, qdrant)

    with TestClient(app) as client:
        response = client.post("/api/v1/search", json={"query": "velocidad media del movimiento"})
        assert response.status_code == 200
        body = response.json()
        assert body["mode_used"] == "hybrid"
        assert body["total"] >= 1
        assert body["warnings"] == []
        # el huérfano no aparece: SQLite es la fuente de verdad (§17)
        assert all(item["chunk_id"] != "chunk-borrado" for item in body["items"])
        top = body["items"][0]
        assert top["chunk_id"] == chunk_ids[0]
        assert top["document_title"] == "Apuntes de física"
        assert top["subject"] == "Física"
        assert "semantic" in top["sources"] and "lexical" in top["sources"]


def test_subject_filter_restricts_results(test_settings) -> None:
    app = create_app(test_settings)
    _seed_documents(
        app,
        [
            (PHYSICS_CHUNK, "Física", "Apuntes de física"),
            (HISTORY_CHUNK, "Historia", "Historia moderna"),
        ],
    )
    _with_search_mocks(app, QdrantMemory(search_hits=[]))  # vía léxica únicamente

    with TestClient(app) as client:
        all_results = client.post(
            "/api/v1/search", json={"query": "estructura social monarquía"}
        ).json()
        assert any(item["subject"] == "Historia" for item in all_results["items"])

        filtered = client.post(
            "/api/v1/search",
            json={"query": "estructura social monarquía", "subject": "Historia"},
        ).json()
        assert filtered["items"]
        assert all(item["subject"] == "Historia" for item in filtered["items"])


def test_search_on_empty_library_reports_mode_none_and_warning(test_settings) -> None:
    app = create_app(test_settings)
    # sin mocks: Ollama/Qdrant inaccesibles → degradación honesta e informada
    with TestClient(app) as client:
        body = client.post("/api/v1/search", json={"query": "cualquier cosa"}).json()
        assert body["total"] == 0
        assert body["mode_used"] == "none"
        assert body["items"] == []
        assert body["warnings"]  # explica por qué no hubo vía semántica
        assert "semántica" in body["warnings"][0]


def test_search_history_is_recorded(test_settings) -> None:
    app = create_app(test_settings)
    _with_search_mocks(app, QdrantMemory(search_hits=[]))
    with TestClient(app) as client:
        client.post("/api/v1/search", json={"query": "primera búsqueda", "subject": "Física"})
        client.post("/api/v1/search", json={"query": "segunda búsqueda"})
        history = client.get("/api/v1/search/history").json()
        assert len(history) >= 2
        assert history[0]["query"] == "segunda búsqueda"  # la más reciente primero
        assert history[1]["results_count"] == 0
        recorded = [row for row in history if row["query"] == "primera búsqueda"]
        assert recorded and "Física" in (recorded[0]["filters"] or "")


@pytest.mark.parametrize("payload", [{"query": ""}, {"message": "sin query"}])
def test_search_validates_request(test_settings, payload) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        response = client.post("/api/v1/search", json=payload)
        assert response.status_code in (400, 422)
