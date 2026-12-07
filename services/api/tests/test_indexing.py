"""Pruebas de indexación en Qdrant integrada al pipeline (Fase 3, criterios §22:
indexar fragmentos, degradación sin servicios y borrado de puntos asociados)."""

from __future__ import annotations

import pytest

from app.ingestion.service import (
    create_reindex_job,
    delete_document,
    import_file,
    process_job,
)
from app.rag.embeddings.service import EmbeddingService
from app.rag.qdrant_service import QdrantService
from tests.helpers_rag import QdrantMemory, make_embed_transport

PHYSICS_CONTENT = (
    "# Cinemática\n\nLa velocidad media se define como el cambio de posición "
    "dividido entre el tiempo empleado en el recorrido del movimiento. Este "
    "concepto aparece en los ejercicios del examen y en la práctica de la clase. "
)


def _fake_embedding(settings):
    return EmbeddingService(
        settings.ollama_url,
        settings.embedding_model,
        timeout=settings.embed_timeout_seconds,
        transport=make_embed_transport(),
    )


def _fake_qdrant(memory: QdrantMemory):
    return QdrantService("http://qdrant.test", timeout=5.0, transport=memory.transport)


@pytest.fixture()
def indexed_mocks(monkeypatch):
    """Sustituye las fábricas de servicios de indexación por simulacros."""
    memory = QdrantMemory()
    monkeypatch.setattr("app.rag.indexing._embedding_service", _fake_embedding)
    monkeypatch.setattr(
        "app.rag.indexing._qdrant_service", lambda settings: _fake_qdrant(memory)
    )
    return memory


def _import_and_process(app, name: str):
    path = app.state.settings.data_dir.parent / "fixtures" / name  # no usado: make_markdown
    raise AssertionError("helper reemplazado por import_file directo en cada test")


def test_process_job_indexes_document(app, indexed_mocks, make_markdown) -> None:
    path = make_markdown(name="indexable.md", content=PHYSICS_CONTENT)
    with app.state.session_factory() as session:
        document, job = import_file(
            session, app.state.settings, filename="indexable.md", source=path, subject="Física"
        )
        process_job(session, app.state.settings, job.id)
        session.commit()

        assert document.status == "indexed"
        assert job.status == "completed"
        assert "indexados" in (job.detail or "")
        chunks = document.chunks
        assert chunks
        assert all(chunk.qdrant_point_id for chunk in chunks)
        assert all(chunk.embedding_model == app.state.settings.embedding_model for chunk in chunks)
        assert document.embedding_model == app.state.settings.embedding_model
        assert document.indexing_config and "knowledge_chunks" in document.indexing_config

    memory = indexed_mocks
    points = memory.collections["knowledge_chunks"]["points"]
    assert len(points) == len(chunks)
    payload = next(iter(points.values()))[1]
    assert payload["document_id"] == document.id
    assert payload["chunk_id"] == chunks[0].id
    assert payload["text"] == chunks[0].content
    assert payload["title"] == document.title
    assert payload["subject"] == "Física"
    assert payload["format"] == "markdown"
    assert payload["file_path"] == document.original_path
    assert payload["indexed_at"]


def test_process_job_without_services_stays_processed(app, make_markdown) -> None:
    """Sin Ollama/Qdrant (puertos cerrados), el documento queda procesado y la
    indexación pendiente, con motivo claro en el trabajo (degradación honesta)."""
    path = make_markdown(name="sin-indice.md", content=PHYSICS_CONTENT)
    with app.state.session_factory() as session:
        document, job = import_file(
            session, app.state.settings, filename="sin-indice.md", source=path
        )
        process_job(session, app.state.settings, job.id)
        session.commit()

        assert document.status == "processed"
        assert job.status == "completed"
        assert "indexación pendiente" in (job.detail or "")
        assert all(chunk.qdrant_point_id is None for chunk in document.chunks)


def test_reindex_replaces_points_without_duplicates(app, indexed_mocks, make_markdown) -> None:
    path = make_markdown(name="reindexable.md", content=PHYSICS_CONTENT)
    with app.state.session_factory() as session:
        document, job = import_file(
            session, app.state.settings, filename="reindexable.md", source=path
        )
        process_job(session, app.state.settings, job.id)
        session.commit()
        points_after_first = len(indexed_mocks.upserted)

        # reindexado: los puntos previos del documento se borran antes de reinsertar
        job2 = create_reindex_job(session, app.state.settings, document.id)
        process_job(session, app.state.settings, job2.id)
        session.commit()
        assert document.status == "indexed"
        memory_points = indexed_mocks.collections["knowledge_chunks"]["points"]
        assert len(memory_points) == points_after_first  # sin duplicados (§9)


def test_delete_document_removes_index_points(app, indexed_mocks, make_markdown) -> None:
    path = make_markdown(name="borrable-index.md", content=PHYSICS_CONTENT)
    with app.state.session_factory() as session:
        document, job = import_file(
            session, app.state.settings, filename="borrable-index.md", source=path
        )
        process_job(session, app.state.settings, job.id)
        session.commit()
        document_id = document.id

        result = delete_document(session, app.state.settings, document_id)
        assert result["index_cleared"] is True
        assert result["chunks_deleted"] > 0

    memory = indexed_mocks
    assert memory.deleted_filters  # se envió el filtro por document_id
    assert memory.collections["knowledge_chunks"]["points"] == {}  # criterio §22


def test_orphan_points_are_filtered_from_search(app, make_markdown, monkeypatch) -> None:
    """Un punto que Qdrant no pudo borrar (huérfano) no debe aparecer en búsquedas."""
    from fastapi.testclient import TestClient

    from app.rag.retrieval.search_service import SearchService

    memory = QdrantMemory(ignore_deletes=True)
    monkeypatch.setattr("app.rag.indexing._embedding_service", _fake_embedding)
    monkeypatch.setattr(
        "app.rag.indexing._qdrant_service", lambda settings: _fake_qdrant(memory)
    )

    path = make_markdown(name="huerfano.md", content=PHYSICS_CONTENT)
    with app.state.session_factory() as session:
        document, job = import_file(
            session, app.state.settings, filename="huerfano.md", source=path
        )
        process_job(session, app.state.settings, job.id)
        session.commit()
        orphan_chunk_id = document.chunks[0].id
        delete_document(session, app.state.settings, document.id)
        session.commit()  # sin commit el borrado se perdería al cerrar la sesión

    # la búsqueda semántica devuelve el punto que quedó huérfano en el índice
    memory.search_hits = [{"id": "p1", "score": 0.95, "payload": {"chunk_id": orphan_chunk_id}}]
    settings = app.state.settings
    app.state.search_service = SearchService(
        settings,
        app.state.session_factory,
        embedding_service=_fake_embedding(settings),
        qdrant_service=_fake_qdrant(memory),
    )

    with TestClient(app) as client:
        body = client.post("/api/v1/search", json={"query": "velocidad media"}).json()
        assert body["total"] == 0  # el huérfano se excluyó: SQLite es la fuente de verdad
