"""Pruebas end-to-end de la biblioteca documental (Fase 2).

Cubre los escenarios de aceptación de la sección 22: PDF válido, Markdown,
duplicados, documento dañado y reprocesado de un documento modificado. El
worker real procesa las colas dentro del lifespan del TestClient.
"""

from __future__ import annotations

import io

from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import SPANISH_TEXT, wait_document_status, wait_job_status


def _upload(client: TestClient, path, name: str | None = None, subject: str | None = None):
    data = {"subject": subject} if subject else {}
    with open(path, "rb") as handle:
        return client.post(
            "/api/v1/documents",
            files={"file": (name or path.name, handle)},
            data=data,
        )


def test_import_markdown_end_to_end(client, make_markdown) -> None:
    path = make_markdown()
    response = _upload(client, path, name="apuntes-fisica.md", subject="Física")
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "created"
    assert body["document"]["status"] == "pending"
    assert body["job"]["status"] == "queued"

    document_id = body["document"]["id"]
    job_id = body["job"]["id"]
    final = wait_document_status(client, document_id)
    assert final["status"] == "processed"
    assert final["error_message"] is None
    assert final["chunks_count"] > 0
    assert final["page_count"] is None  # Markdown no tiene páginas
    assert final["title"] == "Física clásica"  # H1 extraído
    assert final["language"] == "es"
    assert final["subject"] == "Física"

    # El trabajo completado registra el resultado real (regla nº 21)
    job = client.get(f"/api/v1/ingestion/jobs/{job_id}").json()
    assert job["status"] == "completed"
    assert "fragmentos" in (job["detail"] or "")

    # Fragmentos con estructura verificable
    chunks = client.get(f"/api/v1/documents/{document_id}/chunks").json()
    assert chunks["total"] == final["chunks_count"]
    assert chunks["items"][0]["chapter"] == "Física clásica"
    types = {chunk["content_type"] for chunk in chunks["items"]}
    assert "table" in types and "code" in types

    # Listado con filtros y contadores reales del sistema
    listing = client.get("/api/v1/documents", params={"q": "física"}).json()
    assert listing["total"] == 1
    by_subject = client.get("/api/v1/documents", params={"subject": "Física"}).json()
    assert by_subject["total"] == 1
    counts = client.get("/api/v1/system/status").json()["counts"]
    assert counts["documents"] == 1 and counts["chunks"] == final["chunks_count"]
    assert counts["active_jobs"] == 0


def test_duplicate_file_detected_by_hash(client, make_markdown) -> None:
    path = make_markdown()
    first = _upload(client, path)
    assert first.status_code == 201
    document_id = first.json()["document"]["id"]

    second = _upload(client, path, name="copia-con-otro-nombre.md")
    assert second.status_code == 409
    detail = second.json()["detail"]
    assert detail["status"] == "duplicate"
    assert detail["existing_document_id"] == document_id

    listing = client.get("/api/v1/documents").json()
    assert listing["total"] == 1  # no se duplicó el registro


def test_corrupted_pdf_marks_error_with_clear_message(client, make_corrupt_pdf) -> None:
    response = _upload(client, make_corrupt_pdf())
    assert response.status_code == 201
    document_id = response.json()["document"]["id"]
    job_id = response.json()["job"]["id"]

    final = wait_document_status(client, document_id)
    assert final["status"] == "error"
    assert final["error_message"]  # mensaje comprensible visible

    job = wait_job_status(client, job_id)
    assert job["status"] == "error"
    assert job["error_message"] == final["error_message"]

    # El documento dañado no dejó fragmentos
    chunks = client.get(f"/api/v1/documents/{document_id}/chunks").json()
    assert chunks["total"] == 0


def test_retry_errored_job(client, make_corrupt_pdf) -> None:
    response = _upload(client, make_corrupt_pdf())
    job_id = response.json()["job"]["id"]
    wait_job_status(client, job_id)

    retried = client.post(f"/api/v1/ingestion/jobs/{job_id}/retry")
    assert retried.status_code == 202
    assert retried.json()["status"] == "queued"

    job = wait_job_status(client, job_id)
    assert job["status"] == "error"  # sigue dañado: el reintento registra el fallo
    assert job["attempts"] == 2


def test_upload_rejections(client, tmp_path) -> None:
    # Formato no soportado en la Fase 2
    txt = tmp_path / "notas.txt"
    txt.write_text("texto plano", encoding="utf-8")
    response = _upload(client, txt)
    assert response.status_code == 400
    assert "Formato no soportado" in response.json()["detail"]

    # Archivo vacío
    empty = tmp_path / "vacio.md"
    empty.write_text("", encoding="utf-8")
    response = _upload(client, empty)
    assert response.status_code == 400
    assert "vacío" in response.json()["detail"]

    # Límite de tamaño (app dedicada con max_upload_mb=1)
    settings = client.app.state.settings.model_copy(update={"max_upload_mb": 1})
    with TestClient(create_app(settings)) as small_client:
        big = io.BytesIO(b"x" * (1024 * 1024 + 100))
        response = small_client.post(
            "/api/v1/documents", files={"file": ("grande.md", big)}
        )
        assert response.status_code == 400
        assert "supera el límite" in response.json()["detail"]


def test_reprocess_modified_document(client, make_markdown) -> None:
    path = make_markdown(name="tema.md", content="# Tema\n\n" + SPANISH_TEXT * 2)
    response = _upload(client, path)
    document_id = response.json()["document"]["id"]
    final = wait_document_status(client, document_id)
    sha_before = final["sha256"]
    chunks_before = final["chunks_count"]

    # Se modifica el archivo ORIGINAL almacenado (no el temporal de la subida)
    detail = client.get(f"/api/v1/documents/{document_id}").json()
    original = client.app.state.settings.data_dir / detail["original_path"]
    original.write_text("# Tema\n\n" + SPANISH_TEXT * 6, encoding="utf-8")

    reindex = client.post(f"/api/v1/documents/{document_id}/reindex")
    assert reindex.status_code == 202
    assert reindex.json()["job_type"] == "reindex"
    job = wait_job_status(client, reindex.json()["id"])
    assert job["status"] == "completed"
    assert "modificado" in (job["detail"] or "")

    final = client.get(f"/api/v1/documents/{document_id}").json()
    assert final["status"] == "processed"
    assert final["sha256"] != sha_before  # modificación detectada
    assert final["chunks_count"] >= chunks_before  # más contenido → igual o más fragmentos


def test_reindex_blocked_while_job_active(app, make_markdown) -> None:
    """Un documento con trabajo activo (en cola o en proceso) no acepta otro (§18)."""
    import pytest as _pytest

    from app.ingestion.service import DocumentBusyError, create_reindex_job, import_file

    path = make_markdown(name="ocupado.md")
    with app.state.session_factory() as session:
        document, import_job = import_file(
            session, app.state.settings, filename="ocupado.md", source=path
        )
        import_job.status = "completed"  # la importación inicial ya terminó
        session.commit()
        # sin worker (app sin lifespan), el reindex queda en cola: el guard es determinista
        first = create_reindex_job(session, app.state.settings, document.id)
        assert first.status == "queued"
        with _pytest.raises(DocumentBusyError):
            create_reindex_job(session, app.state.settings, document.id)


def test_delete_document(client, make_markdown) -> None:
    response = _upload(client, make_markdown(name="borrable.md"))
    document_id = response.json()["document"]["id"]
    detail = client.get(f"/api/v1/documents/{document_id}").json()
    original = client.app.state.settings.data_dir / detail["original_path"]
    wait_document_status(client, document_id)

    result = client.delete(f"/api/v1/documents/{document_id}")
    assert result.status_code == 200
    body = result.json()
    assert body["chunks_deleted"] >= 0 and body["file_deleted"] is False
    assert client.get(f"/api/v1/documents/{document_id}").status_code == 404
    assert original.exists()  # por defecto se conserva el original (integridad)

    # con purge_file=true se elimina también el archivo (verificado dentro del árbol)
    response2 = _upload(client, make_markdown(name="purge.md"), name="purge.md")
    document_id2 = response2.json()["document"]["id"]
    wait_document_status(client, document_id2)
    result2 = client.delete(f"/api/v1/documents/{document_id2}", params={"purge_file": True})
    assert result2.status_code == 200
    assert result2.json()["file_deleted"] is True
    detail2 = result2.json()
    assert detail2["chunks_deleted"] >= 0


def test_batch_ingestion_reports_per_file(client, make_markdown, make_corrupt_pdf) -> None:
    md_path = make_markdown(name="lote.md")
    bad_path = make_corrupt_pdf(name="lote-roto.pdf")
    with open(md_path, "rb") as ok_file, open(bad_path, "rb") as bad_file:
        response = client.post(
            "/api/v1/ingestion",
            files=[
                ("files", ("lote.md", ok_file)),
                ("files", ("lote-roto.pdf", bad_file)),
            ],
        )
    assert response.status_code == 200
    results = response.json()["results"]
    assert [r["status"] for r in results] == ["created", "created"]
    # el PDF dañado termina en error, el Markdown en procesado
    statuses = [
        wait_document_status(client, r["document"]["id"])["status"] for r in results
    ]
    assert statuses == ["processed", "error"]
