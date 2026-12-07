"""Pruebas de recuperación de la cola y cancelación segura (Fase 2, §18 y §22)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.ingestion.service import (
    JobStateError,
    import_file,
    process_job,
    request_cancel,
    retry_job,
)
from app.main import create_app
from tests.conftest import wait_document_status


def test_recover_interrupted_job_after_restart(app, make_markdown) -> None:
    """Un trabajo interrumpido en 'running' se recupera al reiniciar (§22)."""
    path = make_markdown(name="interrumpido.md")
    with app.state.session_factory() as session:
        document, job = import_file(
            session, app.state.settings, filename="interrumpido.md", source=path
        )
        job.status = "running"  # simula un proceso muerto a mitad de trabajo
        job.attempts = 1
        session.commit()
        document_id, job_id = document.id, job.id

    with TestClient(app) as client:
        final = wait_document_status(client, document_id)
        assert final["status"] == "processed"
        job = client.get(f"/api/v1/ingestion/jobs/{job_id}").json()
        assert job["status"] == "completed"
        assert job["attempts"] == 2  # recuperación cuenta como intento


def test_queued_jobs_survive_restart(app, make_markdown) -> None:
    """Los trabajos en cola pendientes se retoman tras reiniciar."""
    path = make_markdown(name="pendiente.md")
    with app.state.session_factory() as session:
        document, job = import_file(
            session, app.state.settings, filename="pendiente.md", source=path
        )
        session.commit()
        document_id = document.id

    with TestClient(app) as client:
        final = wait_document_status(client, document_id)
        assert final["status"] == "processed"


def test_cancel_queued_job(app, make_markdown) -> None:
    """Cancelación de un trabajo en cola: no llega a procesarse (§18)."""
    path = make_markdown(name="cancelable.md")
    with app.state.session_factory() as session:
        document, job = import_file(
            session, app.state.settings, filename="cancelable.md", source=path
        )
        cancelled = request_cancel(session, job.id)
        assert cancelled.status == "cancelled"
        assert cancelled.finished_at is not None

        # process_job sobre un trabajo cancelado es un no-op
        process_job(session, app.state.settings, job.id)
        assert cancelled.status == "cancelled"
        assert document.status == "pending"


def test_cancel_running_job_sets_flag(app, make_markdown) -> None:
    """Un trabajo en proceso recibe la petición de cancelación (se comprueba entre etapas)."""
    path = make_markdown(name="encurso.md")
    with app.state.session_factory() as session:
        document, job = import_file(
            session, app.state.settings, filename="encurso.md", source=path
        )
        job.status = "running"
        requested = request_cancel(session, job.id)
        assert requested.cancel_requested is True
        assert requested.status == "running"
        # al ejecutarlo, se cancela en el punto seguro y no procesa
        process_job(session, app.state.settings, job.id)
        assert requested.status == "cancelled"
        assert document.status == "pending"


def test_retry_only_for_error_or_cancelled(app, make_markdown) -> None:
    """Solo se reintentan trabajos en error o cancelados (contrato de la API)."""
    path = make_markdown(name="estado.md")
    with app.state.session_factory() as session:
        document, job = import_file(
            session, app.state.settings, filename="estado.md", source=path
        )
        job.status = "completed"
        session.flush()
        with pytest.raises(JobStateError):
            retry_job(session, job.id)
        with pytest.raises(JobStateError):
            request_cancel(session, job.id)  # completado: nada que cancelar


def test_reindex_allowed_after_completion(app, make_markdown) -> None:
    """Terminado el primer trabajo, un reindex sobre el mismo documento se permite."""
    path = make_markdown(name="serie.md")
    with app.state.session_factory() as session:
        document, _job = import_file(
            session, app.state.settings, filename="serie.md", source=path
        )
        session.commit()
        document_id = document.id

    with TestClient(app) as client:
        wait_document_status(client, document_id)
        response = client.post(f"/api/v1/documents/{document_id}/reindex")
        assert response.status_code == 202
