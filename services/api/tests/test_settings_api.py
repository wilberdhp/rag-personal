"""Pruebas de la configuración editable (Fase 4, §16/§20) y contadores."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.test_indexing import PHYSICS_CONTENT, indexed_mocks  # noqa: F401 (fixture)


def test_get_settings_returns_effective_values_and_meta(test_settings) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        body = client.get("/api/v1/settings").json()
    assert body["values"]["chat_temperature"] == 0.7
    assert body["values"]["retrieval_top_k"] >= 1
    assert body["values"]["external_search_enabled"] is False  # §10: desactivada por defecto
    assert body["meta"]["rrf_k"]["section"] == "rag"
    assert body["meta"]["embedding_model"]["rebuild"] is True
    assert body["meta"]["ollama_url"]["section"] == "sistema"
    # claves protegidas fuera de la lista editable
    assert "data_dir" not in body["values"] and "db_url" not in body["values"]


def test_put_settings_updates_runtime_and_persists(test_settings) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        response = client.put(
            "/api/v1/settings",
            json={"values": {"retrieval_top_k": 3, "hybrid_search": False, "chat_temperature": 0.3}},
        )
        assert response.status_code == 200
        values = response.json()["values"]
        assert values["retrieval_top_k"] == 3
        assert values["hybrid_search"] is False
        assert values["chat_temperature"] == 0.3

    # nueva instancia sobre la misma base de datos: sobrevive a un reinicio
    app2 = create_app(test_settings)
    with TestClient(app2) as client:
        values = client.get("/api/v1/settings").json()["values"]
    assert values["retrieval_top_k"] == 3
    assert values["hybrid_search"] is False
    assert values["chat_temperature"] == 0.3


@pytest.mark.parametrize(
    "patch",
    [
        {"chat_temperature": 5.0},  # fuera de rango (le 2.0)
        {"retrieval_top_k": 0},  # ge=1
        {"rrf_k": "alto"},  # tipo incorrecto
        {"pkai_secret": 1},  # clave desconocida
        {"data_dir": "/tmp"},  # clave protegida
    ],
)
def test_put_settings_rejects_invalid_patches(test_settings, patch) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        response = client.put("/api/v1/settings", json={"values": patch})
        assert response.status_code == 400
        # nada se persiste
        values = client.get("/api/v1/settings").json()["values"]
        assert values["retrieval_top_k"] == test_settings.retrieval_top_k


def test_put_settings_enforces_cross_field_validation(test_settings) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        size = client.get("/api/v1/settings").json()["values"]["chunk_size_tokens"]
        response = client.put(
            "/api/v1/settings", json={"values": {"chunk_overlap_tokens": size}}
        )
        assert response.status_code == 400
        assert "menor" in response.json()["detail"]


def test_put_settings_only_allows_local_services(test_settings) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        response = client.put(
            "/api/v1/settings", json={"values": {"ollama_url": "http://ejemplo.com:11434"}}
        )
        assert response.status_code == 400
        assert "local" in response.json()["detail"]


def test_put_settings_rebuilds_rag_services_on_model_change(test_settings) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        before = app.state.search_service._embedding.model
        response = client.put(
            "/api/v1/settings", json={"values": {"embedding_model": "otro-embeddings"}}
        )
        assert response.status_code == 200
        after = app.state.search_service._embedding.model
        assert before != after and after == "otro-embeddings"
        # el servicio de chat también se reconstruye con la misma configuración
        assert app.state.chat_service.settings.embedding_model == "otro-embeddings"


def test_put_settings_applies_top_k_to_search(test_settings) -> None:
    """Un ajuste escalonado surte efecto al momento (servicios leen el runtime)."""
    import uuid

    from fastapi.testclient import TestClient as _TC  # noqa: F401

    from app.models import Chunk, Document
    from tests.helpers_rag import QdrantMemory, make_embed_transport
    from app.rag.embeddings.service import EmbeddingService
    from app.rag.qdrant_service import QdrantService
    from app.rag.retrieval.search_service import SearchService

    app = create_app(test_settings)
    with app.state.session_factory() as session:
        document = Document(
            id=uuid.uuid4().hex,
            title="Apuntes",
            original_name="apuntes.md",
            format="markdown",
            subject="Física",
            original_path="documents/x/original.md",
            sha256=uuid.uuid4().hex,
            size_bytes=100,
            status="indexed",
        )
        session.add(document)
        session.flush()
        for index in range(3):
            session.add(
                Chunk(
                    id=uuid.uuid4().hex,
                    document_id=document.id,
                    seq=index,
                    content=f"Fragmento {index} sobre velocidad media del movimiento",
                    content_type="text",
                    token_count=10,
                )
            )
        session.commit()
        chunk_ids = [c.id for c in document.chunks]

    memory = QdrantMemory(
        search_hits=[
            {"id": f"p{i}", "score": 0.9 - i * 0.1, "payload": {"chunk_id": chunk_ids[i]}}
            for i in range(3)
        ]
    )
    settings_runtime = app.state.settings
    app.state.search_service = SearchService(
        settings_runtime,
        app.state.session_factory,
        embedding_service=EmbeddingService(
            settings_runtime.ollama_url,
            settings_runtime.embedding_model,
            timeout=settings_runtime.embed_timeout_seconds,
            transport=make_embed_transport(),
        ),
        qdrant_service=QdrantService(
            settings_runtime.qdrant_url,
            timeout=settings_runtime.service_timeout_seconds,
            transport=memory.transport,
        ),
    )

    with TestClient(app) as client:
        # top_k por defecto (6): devuelve hasta 3
        assert client.post("/api/v1/search", json={"query": "velocidad media"}).json()["total"] == 3
        # el ajuste se aplica al momento, sin reconstruir servicios
        response = client.put("/api/v1/settings", json={"values": {"retrieval_top_k": 1}})
        assert response.status_code == 200
        assert client.post("/api/v1/search", json={"query": "velocidad media"}).json()["total"] == 1


def test_system_status_counts_indexed_documents(test_settings, indexed_mocks, make_markdown) -> None:
    app = create_app(test_settings)
    path = make_markdown(name="conteo.md", content=PHYSICS_CONTENT)
    from app.ingestion.service import import_file, process_job

    with app.state.session_factory() as session:
        document, job = import_file(
            session, app.state.settings, filename="conteo.md", source=path
        )
        process_job(session, app.state.settings, job.id)
        session.commit()
        document_id = document.id

    with TestClient(app) as client:
        counts = client.get("/api/v1/system/status").json()["counts"]
        assert counts["indexed"] == 1
        assert counts["documents"] == 1

        detail = client.get(f"/api/v1/documents/{document_id}").json()
        assert detail["status"] == "indexed"
        assert detail["embedding_model"] == app.state.settings.embedding_model
        assert "knowledge_chunks" in (detail["indexing_config"] or "")


def test_privacy_flags_can_be_toggled(test_settings) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        response = client.put(
            "/api/v1/settings",
            json={"values": {"external_search_enabled": True, "confirm_destructive": False}},
        )
        assert response.status_code == 200
        values = response.json()["values"]
        assert values["external_search_enabled"] is True
        assert values["confirm_destructive"] is False
