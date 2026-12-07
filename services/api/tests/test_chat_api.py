"""Pruebas del chat RAG (Fase 3): streaming, citas, modos y persistencia."""

from __future__ import annotations

import json
import uuid

from fastapi.testclient import TestClient

from app.llm.ollama_client import OllamaClient
from app.main import create_app
from app.rag.embeddings.service import EmbeddingService
from app.rag.generation.chat_service import ChatService
from app.rag.qdrant_service import QdrantService
from app.rag.retrieval.search_service import SearchService
from tests.helpers_rag import QdrantMemory, make_chat_transport, make_embed_transport

PHYSICS_CHUNK = (
    "La velocidad media se define como el cambio de posición dividido entre el "
    "tiempo empleado en el recorrido del movimiento."
)


def _seed_chunk(app, content: str = PHYSICS_CHUNK) -> str:
    from app.models import Chunk, Document

    with app.state.session_factory() as session:
        document = Document(
            id=uuid.uuid4().hex,
            title="Apuntes de física",
            original_name="apuntes.md",
            format="markdown",
            subject="Física",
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
        return chunk.id


def _wire_rag(app, *, qdrant: QdrantMemory, chat_transport, embed_transport=None) -> list:
    """Reemplaza search_service y chat_service por versiones con mocks."""
    settings = app.state.settings
    capture: list[dict] = []
    app.state.search_service = SearchService(
        settings,
        app.state.session_factory,
        embedding_service=EmbeddingService(
            settings.ollama_url,
            settings.embedding_model,
            timeout=settings.embed_timeout_seconds,
            transport=embed_transport or make_embed_transport(),
        ),
        qdrant_service=QdrantService(
            settings.qdrant_url,
            timeout=settings.service_timeout_seconds,
            transport=qdrant.transport,
        ),
    )
    app.state.chat_service = ChatService(
        settings,
        app.state.session_factory,
        app.state.search_service,
        ollama_client=OllamaClient(
            settings.ollama_url,
            timeout=settings.chat_timeout_seconds,
            transport=chat_transport(capture=capture) if callable(chat_transport) else chat_transport,
        ),
    )
    return capture


def _read_sse_events(client: TestClient, payload: dict) -> list[dict]:
    events: list[dict] = []
    with client.stream("POST", "/api/v1/chat", json=payload) as response:
        assert response.status_code == 200
        for line in response.iter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
    return events


def test_chat_without_evidence_answers_deterministically(test_settings) -> None:
    app = create_app(test_settings)
    capture = _wire_rag(app, qdrant=QdrantMemory(), chat_transport=make_chat_transport)

    with TestClient(app) as client:
        events = _read_sse_events(client, {"message": "¿Qué dice la fuente sobre la ósmosis?"})
    types = [event["type"] for event in events]
    assert types == ["meta", "context", "token", "done"]
    assert events[1]["sources"] == []
    assert "No he encontrado evidencia suficiente" in events[2]["text"]
    assert events[3]["no_evidence"] is True and events[3]["citations"] == []
    assert capture == []  # sin evidencia no se llama al modelo (respuesta determinista)


def test_chat_streams_tokens_with_verifiable_citations(test_settings) -> None:
    app = create_app(test_settings)
    chunk_id = _seed_chunk(app)
    qdrant = QdrantMemory(
        search_hits=[{"id": "p1", "score": 0.9, "payload": {"chunk_id": chunk_id}}]
    )
    capture = _wire_rag(app, qdrant=qdrant, chat_transport=make_chat_transport)

    with TestClient(app) as client:
        events = _read_sse_events(
            client, {"message": "¿Cómo se define la velocidad media?", "mode": "biblioteca"}
        )
    types = [event["type"] for event in events]
    assert types[0] == "meta" and types[1] == "context"
    assert types.count("token") == 2  # los fragmentos del transporte simulado
    assert types[-1] == "done"

    context_event = events[1]
    assert context_event["search_mode"] == "hybrid"
    assert len(context_event["sources"]) == 1
    source = context_event["sources"][0]
    assert source["document_title"] == "Apuntes de física"
    assert source["chunk_id"] == chunk_id and source["number"] == 1

    done_event = events[-1]
    assert done_event["citations"] == context_event["sources"]

    # el prompt recibido por el modelo: sistema + contexto numerado, sin duplicar la pregunta
    assert capture, "el modelo debe haber sido llamado"
    prompt_messages = capture[0]["messages"]
    assert prompt_messages[0]["role"] == "system" and "biblioteca" in prompt_messages[0]["content"]
    user_prompt = prompt_messages[-1]["content"]
    assert "[1] Apuntes de física" in user_prompt
    assert "¿Cómo se define la velocidad media?" in user_prompt

    # los mensajes quedaron persistidos con sus citas
    conversation_id = events[0]["conversation_id"]
    detail = client.get(f"/api/v1/conversations/{conversation_id}").json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
    assistant = detail["messages"][1]
    assert assistant["citations"] == context_event["sources"]
    listing = client.get("/api/v1/conversations").json()
    assert any(c["id"] == conversation_id for c in listing)


def test_chat_reports_uninstalled_model_with_options(test_settings) -> None:
    app = create_app(test_settings)
    chunk_id = _seed_chunk(app)  # con evidencia el flujo llega a la comprobación del modelo
    qdrant = QdrantMemory(
        search_hits=[{"id": "p1", "score": 0.9, "payload": {"chunk_id": chunk_id}}]
    )
    capture = _wire_rag(
        app,
        qdrant=qdrant,
        chat_transport=lambda **kw: make_chat_transport(installed=("llama3:8b",), **kw),
    )

    with TestClient(app) as client:
        events = _read_sse_events(client, {"message": "¿Cómo se define la velocidad media?"})
    assert events[-1]["type"] == "error"
    assert "no está instalado" in events[-1]["message"]
    assert "llama3:8b" in events[-1]["message"]
    assert all(event["type"] != "done" for event in events)
    assert capture == []  # nunca se llamó a /api/chat


def test_chat_with_ollama_down_reports_clear_error(test_settings) -> None:
    app = create_app(test_settings)
    chunk_id = _seed_chunk(app)
    qdrant = QdrantMemory(
        search_hits=[{"id": "p1", "score": 0.9, "payload": {"chunk_id": chunk_id}}]
    )
    # search con mocks; el cliente de Ollama real (puerto cerrado) para la generación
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
            transport=qdrant.transport,
        ),
    )
    app.state.chat_service = ChatService(settings, app.state.session_factory, app.state.search_service)

    with TestClient(app) as client:
        events = _read_sse_events(client, {"message": "¿Cómo se define la velocidad media?"})
    assert events[-1]["type"] == "error"
    assert "Ollama no está accesible" in events[-1]["message"]


def test_learning_mode_calls_model_even_without_evidence(test_settings) -> None:
    app = create_app(test_settings)
    capture = _wire_rag(app, qdrant=QdrantMemory(), chat_transport=make_chat_transport)

    with TestClient(app) as client:
        events = _read_sse_events(
            client, {"message": "Explícame la ósmosis con una analogía", "mode": "aprendizaje"}
        )
    assert any(event["type"] == "token" for event in events)
    assert capture, "el modo aprendizaje siempre consulta al modelo (tutor)"
    system_prompt = capture[0]["messages"][0]["content"]
    assert "tutor personal" in system_prompt
    assert events[-1]["type"] == "done" and events[-1]["citations"] == []


def test_conversations_persist_after_restart_and_can_be_deleted(test_settings) -> None:
    app = create_app(test_settings)
    chunk_id = _seed_chunk(app)
    qdrant = QdrantMemory(
        search_hits=[{"id": "p1", "score": 0.9, "payload": {"chunk_id": chunk_id}}]
    )
    _wire_rag(app, qdrant=qdrant, chat_transport=make_chat_transport)

    with TestClient(app) as client:
        events = _read_sse_events(client, {"message": "¿Qué es la velocidad media?"})
        conversation_id = events[0]["conversation_id"]

    # segunda instancia de la app sobre la misma base (simula reinicio)
    app2 = create_app(test_settings)
    _wire_rag(app2, qdrant=qdrant, chat_transport=make_chat_transport)
    with TestClient(app2) as client:
        listing = client.get("/api/v1/conversations").json()
        assert any(c["id"] == conversation_id for c in listing)
        detail = client.get(f"/api/v1/conversations/{conversation_id}").json()
        assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
        assert detail["conversation"]["message_count"] == 2

        deleted = client.delete(f"/api/v1/conversations/{conversation_id}")
        assert deleted.status_code == 200 and deleted.json()["deleted"] is True
        assert client.get(f"/api/v1/conversations/{conversation_id}").status_code == 404
