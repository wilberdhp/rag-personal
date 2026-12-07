"""Pruebas de la Fase 9 (§21/§22/§18/§19): copias de seguridad, reconstrucción
de índices, benchmark de rendimiento, memoria, evaluación del RAG y sobre de
errores. Todo se verifica contra datos y mediciones reales."""

from __future__ import annotations

import uuid
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.models import Chunk, Document


@pytest.fixture()
def app(test_settings):
    return create_app(test_settings)


@pytest.fixture()
def client(app):
    with TestClient(app) as test_client:
        yield test_client


def _document_with_chunk(session, title: str, content: str) -> Document:
    settings = session.info.get("settings")
    document = Document(
        id=uuid.uuid4().hex,
        title=title,
        original_name=f"{uuid.uuid4().hex[:8]}.md",
        format="markdown",
        original_path=f"documents/{uuid.uuid4().hex[:8]}/original.md",
        sha256=uuid.uuid4().hex,
        size_bytes=200,
        status="processed",
    )
    session.add(document)
    session.flush()
    session.add(Chunk(id=uuid.uuid4().hex, document_id=document.id, seq=1, content=content, token_count=30, page_start=1, page_end=1))
    original = settings.data_dir / document.original_path
    original.parent.mkdir(parents=True, exist_ok=True)
    original.write_text(f"# {title}\n\n{content}\n", encoding="utf-8")
    session.commit()
    return document


# --- copias de seguridad (§19) ----------------------------------------------------


def test_backup_contains_db_documents_and_manifest(client, test_settings) -> None:
    with _session_scope(client) as session:
        _document_with_chunk(session, "Física cuántica", "La función de onda describe el estado cuántico.")
    created = client.post("/api/v1/system/backup")
    assert created.status_code == 201, created.text
    summary = created.json()
    assert summary["integrity_check"] == "ok" and summary["documents_files"] >= 1

    backup_zip = test_settings.data_dir / "backups" / summary["name"]
    assert backup_zip.exists()
    with zipfile.ZipFile(backup_zip) as bundle:
        names = bundle.namelist()
        assert "metadata/app.db" in names and "manifest.json" in names
        assert any(name.startswith("documents/") for name in names)
        assert len(bundle.read("metadata/app.db")) > 0


def test_backup_list_reports_entries(client) -> None:
    client.post("/api/v1/system/backup", params={"label": "antes-de-tocar"})
    listed = client.get("/api/v1/system/backups").json()
    assert len(listed) == 1
    assert listed[0]["name"].startswith("backup-") and listed[0]["created_at"]


def test_backup_restore_roundtrip(client, app, test_settings) -> None:
    with _session_scope(client) as session:
        document = _document_with_chunk(session, "Guía de restauración", "Contenido original de la guía.")
        document_id = document.id
    backup = client.post("/api/v1/system/backup").json()

    # daño real: se borra el documento y su fichero original
    with _session_scope(client) as session:
        document = session.get(Document, document_id)
        original = test_settings.data_dir / document.original_path
        if original.exists():
            original.unlink()
        session.delete(document)
        session.commit()
    with _session_scope(client) as session:
        assert session.get(Document, document_id) is None

    restored = client.post("/api/v1/system/restore", json={"name": backup["name"]})
    assert restored.status_code == 200, restored.text
    assert restored.json()["integrity_check"] == "ok"
    with _session_scope(client) as session:
        document = session.get(Document, document_id)
        assert document is not None and document.title == "Guía de restauración"
        assert (test_settings.data_dir / document.original_path).exists()


def test_restore_rejects_bad_names(client) -> None:
    assert client.post("/api/v1/system/restore", json={"name": "../../etc/passwd"}).status_code == 409
    assert client.post("/api/v1/system/restore", json={"name": "backup-noexiste.zip"}).status_code == 409


# --- reconstrucción de índices ------------------------------------------------------


def test_reindex_restores_broken_fts(client) -> None:
    with _session_scope(client) as session:
        _document_with_chunk(session, "Mecánica lagrangiana", "El formalismo lagrangiano describe sistemas dinámicos.")
    before = client.post("/api/v1/search", json={"query": "lagrangiano"}).json()
    assert len(before["items"]) == 1  # el índice funciona al principio

    from sqlalchemy import text as sql_text

    with _session_scope(client) as session:
        session.execute(sql_text("DELETE FROM chunks_fts"))
        session.commit()
    broken = client.post("/api/v1/search", json={"query": "lagrangiano"}).json()
    assert broken["items"] == []  # índice roto: sin resultados

    reindexed = client.post("/api/v1/system/reindex", json={"reembed": False})
    assert reindexed.status_code == 200
    body = reindexed.json()
    assert body["fts"]["consistent"] is True
    assert body["qdrant"]["reachable"] is False  # sin Qdrant en pruebas: informe honesto
    assert "no disponible" in body["qdrant"]["note"]

    fixed = client.post("/api/v1/search", json={"query": "lagrangiano"}).json()
    assert len(fixed["items"]) == 1  # la reconstrucción restaura la búsqueda


def test_indexes_status_consistent(client) -> None:
    with _session_scope(client) as session:
        _document_with_chunk(session, "Termodinámica", "La entropía de un sistema aislado no disminuye.")
    status = client.get("/api/v1/system/indexes").json()
    assert status["chunks"] == 1 and status["fts_rows"] == 1
    assert status["fts_consistent"] is True and status["needs_reindex"] is False


# --- benchmark de rendimiento (§21) ---------------------------------------------------


def test_benchmark_without_data_is_honest(client) -> None:
    result = client.post("/api/v1/system/benchmark", json={"queries": 3}).json()
    assert result["queries"] == 0
    assert any("importe documentos" in note for note in result["notes"])


def test_benchmark_measures_and_persists(client) -> None:
    with _session_scope(client) as session:
        _document_with_chunk(session, "Óptica geométrica", "El principio de Fermat gobierna la trayectoria de la luz y sus reflexiones.")
        _document_with_chunk(session, "Gravitación universal", "La fuerza gravitatoria disminuye con el cuadrado de la distancia entre masas.")
    result = client.post("/api/v1/system/benchmark", json={"queries": 3, "top_k": 5})
    assert result.status_code == 200
    body = result.json()
    assert body["queries"] == 2  # una consulta por fragmento disponible en el corpus
    assert body["lexical_p50_ms"] >= 0 and body["lexical_p95_ms"] >= body["lexical_p50_ms"] - 1e-9
    assert body["hybrid_available"] is False  # sin Ollama/Qdrant en pruebas
    assert any("léxica" in note for note in body["notes"])

    history = client.get("/api/v1/system/benchmarks").json()
    assert len(history) == 1 and history[0]["index_counts"]["chunks"] == 2


def test_memory_endpoint_reports_process(client) -> None:
    memory = client.get("/api/v1/system/memory").json()
    assert memory["rss_kb"] is None or memory["rss_kb"] > 0
    assert memory["gc_objects"] > 0


def test_unload_model_without_ollama_is_honest(client) -> None:
    assert client.post("/api/v1/system/memory/unload").status_code == 503


# --- evaluación del RAG (§22) ----------------------------------------------------------


def test_eval_case_crud(client) -> None:
    created = client.post(
        "/api/v1/eval/cases",
        json={"question": "¿Qué dice la primera ley de Newton?", "expected_document_title": "Leyes de Newton", "expected_fragment": "estado de movimiento"},
    )
    assert created.status_code == 201
    case = created.json()
    listed = client.get("/api/v1/eval/cases").json()
    assert len(listed) == 1 and listed[0]["expected_fragment"] == "estado de movimiento"
    assert client.delete(f"/api/v1/eval/cases/{case['id']}").json()["deleted"] is True
    assert client.delete(f"/api/v1/eval/cases/{case['id']}").status_code == 404


def test_eval_run_requires_cases(client) -> None:
    assert client.post("/api/v1/eval/run", json={"top_k": 5}).status_code == 409


def test_eval_run_metrics_on_real_retrieval(client) -> None:
    with _session_scope(client) as session:
        _document_with_chunk(session, "Leyes de Newton", "La primera ley de Newton establece la inercia: un cuerpo mantiene su estado de movimiento si la fuerza neta es nula.")
        _document_with_chunk(session, "Composición química", "El agua está formada por dos átomos de hidrógeno y uno de oxígeno.")

    client.post("/api/v1/eval/cases", json={"question": "primera ley de Newton inercia", "expected_document_title": "Leyes de Newton"})
    client.post("/api/v1/eval/cases", json={"question": "átomos de hidrógeno oxígeno", "expected_document_title": "Leyes de Newton"})  # fuente errónea a propósito

    run = client.post("/api/v1/eval/run", json={"top_k": 5})
    assert run.status_code == 201
    body = run.json()
    assert body["total_cases"] == 2 and body["hits"] == 1
    assert body["hit_rate"] == 0.5
    assert body["mrr"] == pytest.approx(0.5)  # primer caso rango 1; segundo sin acierto
    assert body["hybrid_used"] is False
    first = body["results"][0]
    assert first["found"] is True and first["rank"] == 1
    assert first["citation_precision"] == 1.0
    assert first["retrieved"] and first["retrieved"][0]["document_title"] == "Leyes de Newton"
    second = body["results"][1]
    assert second["found"] is False and second["citation_precision"] == 0.0

    detail = client.get(f"/api/v1/eval/runs/{body['id']}").json()
    assert detail["mrr"] == body["mrr"]
    history = client.get("/api/v1/eval/runs").json()
    assert len(history) == 1 and history[0]["total_cases"] == 2


def test_eval_fragment_match_recorded(client) -> None:
    with _session_scope(client) as session:
        _document_with_chunk(session, "Relatividad especial", "La velocidad de la luz es constante para todos los observadores inerciales.")
    client.post(
        "/api/v1/eval/cases",
        json={"question": "velocidad de la luz constante observadores", "expected_document_title": "Relatividad especial", "expected_fragment": "constante para todos los observadores"},
    )
    body = client.post("/api/v1/eval/run", json={"top_k": 3}).json()
    assert body["fragment_match_rate"] == 1.0
    assert body["results"][0]["fragment_found"] is True


# --- sobre de errores (manejo de fallos, §21) -------------------------------------------


def test_error_envelope_on_not_found(client) -> None:
    response = client.get("/api/v1/documents/no-existe")
    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == 404
    assert body["detail"] == body["error"]["message"]
    assert "no existe" in body["detail"].casefold()


# --- ayudas -------------------------------------------------------------------------------


class _SessionScope:
    def __init__(self, client) -> None:
        self._client = client

    def __enter__(self):
        self._session = self._client.app.state.session_factory()
        self._session.info["settings"] = self._client.app.state.settings
        return self._session

    def __exit__(self, *exc) -> None:
        self._session.close()


def _session_scope(client):
    return _SessionScope(client)
