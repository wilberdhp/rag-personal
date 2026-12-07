"""Pruebas de la integración con Obsidian (Fase 5, §11/§16)."""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.obsidian.scanner import (
    find_broken_links,
    parse_frontmatter,
    parse_headings,
    parse_wikilinks,
    scan_vault,
)
from app.obsidian.service import ObsidianSync, VaultError, read_note_content
from tests.test_indexing import indexed_mocks  # noqa: F401 (fixture de pytest)

OSMOSIS_MD = """---
title: "Ósmosis celular"
tags:
  - biología
  - células
subject: Biología
---

# Ósmosis celular

La ósmosis es el paso del agua a través de una membrana semipermeable.
Ver también [[Presión osmótica]] y [[Nota inexistente]].
#membranas
"""

PRESION_MD = """---
title: "Presión osmótica"
---

# Presión osmótica

La presión osmótica detiene el flujo de agua. Relacionada con [[Ósmosis celular]].
"""

EXCLUDED_MD = "# Descartada\n\nNota dentro de una carpeta excluida.\n"


@pytest.fixture()
def no_worker(monkeypatch):
    """Mantiene el worker inerte para procesar los trabajos de forma determinista.

    El sync real avisa al worker vía callback (Fase 5); en pruebas neutralizamos
    tanto la recuperación inicial como ``enqueue`` para que los trabajos queden
    en SQLite y los procese el propio test con ``process_job``.
    """
    monkeypatch.setattr(
        "app.main.IngestionWorker.recover_and_start", lambda self: [], raising=True
    )
    monkeypatch.setattr(
        "app.ingestion.worker.IngestionWorker.enqueue",
        lambda self, job_id, document_id=None: None,
        raising=True,
    )


@pytest.fixture()
def vault_dir(tmp_path: Path) -> Path:
    """Bóveda de ejemplo con la estructura del §11."""
    vault = tmp_path / "MiConocimiento"
    (vault / "01-Conceptos").mkdir(parents=True)
    (vault / "03-Resúmenes").mkdir(parents=True)
    (vault / ".obsidian").mkdir(parents=True)
    (vault / "attachments").mkdir(parents=True)
    (vault / "01-Conceptos" / "Osmosis.md").write_text(OSMOSIS_MD, encoding="utf-8")
    (vault / "01-Conceptos" / "Presion-osmotica.md").write_text(PRESION_MD, encoding="utf-8")
    (vault / "03-Resúmenes" / "Resumen-tema-1.md").write_text(
        "# Resumen tema 1\n\nSíntesis del tema con enlace a [[Osmosis]].\n", encoding="utf-8"
    )
    (vault / ".obsidian" / "workspace.md").write_text("# interna\n", encoding="utf-8")
    (vault / "attachments" / "diagrama.md").write_text(EXCLUDED_MD, encoding="utf-8")
    return vault


def _configure(client: TestClient, vault_dir: Path, **overrides) -> dict:
    body = {"path": str(vault_dir)}
    body.update(overrides)
    response = client.post("/api/v1/obsidian/configure", json=body)
    assert response.status_code == 200
    return response.json()


def _queued_jobs(app) -> list[str]:
    from sqlalchemy import select

    from app.models import IngestionJob

    with app.state.session_factory() as session:
        jobs = session.execute(
            select(IngestionJob).where(IngestionJob.status == "queued")
        ).scalars().all()
        return [job.id for job in jobs]


# --- escáner ---------------------------------------------------------------


def test_scan_vault_respects_exclusions_and_titles(vault_dir: Path) -> None:
    notes = scan_vault(vault_dir, exclude_dirs=["attachments"])
    rels = [note.rel_path for note in notes]
    assert rels == [
        "01-Conceptos/Osmosis.md",
        "01-Conceptos/Presion-osmotica.md",
        "03-Resúmenes/Resumen-tema-1.md",
    ]  # .obsidian siempre fuera; attachments por configuración (§11)
    osmosis = notes[0]
    assert osmosis.title == "Ósmosis celular"  # frontmatter > encabezado > archivo
    assert osmosis.tags == ["biología", "células", "membranas"]  # frontmatter + cuerpo
    assert osmosis.links == ["Presión osmótica", "Nota inexistente"]
    assert osmosis.headings[0] == "Ósmosis celular"


def test_scan_vault_excludes_obsidian_by_default(vault_dir: Path) -> None:
    notes = scan_vault(vault_dir)
    assert all(not note.rel_path.startswith(".obsidian/") for note in notes)
    # sin exclusiones configuradas, el resto de carpetas se escanea
    assert any(note.rel_path.startswith("attachments/") for note in notes)


def test_scan_vault_include_dirs_filter(vault_dir: Path) -> None:
    notes = scan_vault(vault_dir, include_dirs=["01-Conceptos"], exclude_dirs=[".obsidian"])
    assert {note.rel_path for note in notes} == {
        "01-Conceptos/Osmosis.md",
        "01-Conceptos/Presion-osmotica.md",
    }


def test_scan_vault_reuses_hash_when_unchanged(vault_dir: Path) -> None:
    notes = scan_vault(vault_dir, exclude_dirs=["attachments"])
    previous = {n.rel_path: (n.mtime, n.size, "f" * 64) for n in notes}
    rescanned = scan_vault(vault_dir, exclude_dirs=["attachments"], previous=previous)
    assert {n.sha256 for n in rescanned} == {"f" * 64}  # sin releer: sync incremental barato (§11)


def test_frontmatter_wikilinks_and_headings_parsing() -> None:
    frontmatter, body = parse_frontmatter(OSMOSIS_MD)
    assert frontmatter["title"] == "Ósmosis celular"
    assert frontmatter["subject"] == "Biología"
    assert parse_wikilinks(body) == ["Presión osmótica", "Nota inexistente"]
    assert parse_wikilinks("[[A|alias]] [[A#Sección]] [[B]]") == ["A", "B"]
    assert parse_headings("## Una\n### Dos") == ["Una", "Dos"]
    fm2, raw2 = parse_frontmatter("sin frontmatter")
    assert fm2 == {} and raw2 == "sin frontmatter"


def test_find_broken_links(vault_dir: Path) -> None:
    notes = scan_vault(vault_dir)
    broken = find_broken_links(notes)
    assert broken == {"01-Conceptos/Osmosis.md": ["Nota inexistente"]}


def test_read_note_content_rejects_traversal(vault_dir: Path) -> None:
    with pytest.raises(VaultError):
        read_note_content(vault_dir, "../../fuera.md")


# --- API: estado y configuración ------------------------------------------


def test_status_unconfigured(test_settings) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        assert client.get("/api/v1/obsidian/status").json()["configured"] is False


def test_configure_validates_path(test_settings, tmp_path: Path) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/obsidian/configure", json={"path": str(tmp_path / "no-existe")}
        )
        assert response.status_code == 400
        assert "no existe" in response.json()["detail"]


def test_configure_creates_drafts_dir_and_reports_status(test_settings, vault_dir: Path) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        status = _configure(client, vault_dir)
        assert status["configured"] is True
        assert status["name"] == "MiConocimiento"
        assert status["drafts_dir"] == "04-Notas-IA"
        assert status["drafts_dir_exists"] is True
        assert status["exclude_dirs"] == [".obsidian", "attachments"]
        assert (vault_dir / "04-Notas-IA").is_dir()
        assert status["note_counts"] == {}


# --- sincronización --------------------------------------------------------


def test_sync_imports_notes_and_queues_jobs(test_settings, vault_dir: Path, no_worker) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        _configure(client, vault_dir)
        result = client.post("/api/v1/obsidian/sync").json()
        assert result["added"] == [
            "01-Conceptos/Osmosis.md",
            "01-Conceptos/Presion-osmotica.md",
            "03-Resúmenes/Resumen-tema-1.md",
        ]
        assert result["jobs_queued"] == 3 and result["notes_total"] == 3
        assert result["removed"] == [] and result["skipped_duplicates"] == []

        documents = client.get("/api/v1/documents", params={"limit": 50}).json()["items"]
        assert {d["title"] for d in documents} == {
            "Ósmosis celular",
            "Presión osmótica",
            "Resumen tema 1",
        }


def test_sync_processes_notes_and_enriches_metadata(
    test_settings, vault_dir: Path, no_worker, indexed_mocks
) -> None:
    from app.ingestion.service import process_job

    app = create_app(test_settings)
    with TestClient(app) as client:
        _configure(client, vault_dir)
        client.post("/api/v1/obsidian/sync")
        for job_id in _queued_jobs(app):
            with app.state.session_factory() as session:
                process_job(session, app.state.settings, job_id)
                session.commit()

        status = client.get("/api/v1/obsidian/status").json()
        assert status["note_counts"] == {"indexed": 3}
        assert status["last_sync_summary"]["added"] and status["last_sync_at"]

        notes = client.get("/api/v1/obsidian/notes").json()
        osmosis = next(n for n in notes if n["rel_path"].endswith("Osmosis.md"))
        assert osmosis["tags"] == ["biología", "células", "membranas"]
        assert osmosis["broken_links"] == ["Nota inexistente"]
        assert osmosis["document"]["status"] == "indexed"

        detail = client.get(f"/api/v1/obsidian/notes/{osmosis['document_id']}").json()
        assert "membrana semipermeable" in detail["content"]
        assert detail["obsidian_url"].startswith("obsidian://open?vault=MiConocimiento&file=")
        assert detail["broken_links"] == ["Nota inexistente"]


def test_sync_is_idempotent(test_settings, vault_dir: Path, no_worker) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        _configure(client, vault_dir)
        client.post("/api/v1/obsidian/sync")
        result = client.post("/api/v1/obsidian/sync").json()
        assert result["added"] == [] and result["updated"] == []
        assert result["jobs_queued"] == 0 and result["unchanged"] == 3


def test_sync_updates_modified_note(
    test_settings, vault_dir: Path, no_worker, indexed_mocks
) -> None:
    from app.ingestion.service import process_job

    app = create_app(test_settings)
    with TestClient(app) as client:
        _configure(client, vault_dir)
        client.post("/api/v1/obsidian/sync")
        for job_id in _queued_jobs(app):
            with app.state.session_factory() as session:
                process_job(session, app.state.settings, job_id)
                session.commit()

        note_path = vault_dir / "01-Conceptos" / "Osmosis.md"
        note_path.write_text(OSMOSIS_MD + "\nActualización: ejemplo de célula vegetal.\n", encoding="utf-8")
        st = os.stat(note_path)
        os.utime(note_path, (st.st_atime, st.st_mtime + 10))  # mtime nuevo garantizado
        result = client.post("/api/v1/obsidian/sync").json()
        assert result["updated"] == ["01-Conceptos/Osmosis.md"]
        assert result["jobs_queued"] == 1

        for job_id in _queued_jobs(app):
            with app.state.session_factory() as session:
                process_job(session, app.state.settings, job_id)
                session.commit()

        documents = client.get("/api/v1/documents", params={"limit": 50}).json()["items"]
        assert len(documents) == 3  # sigue habiendo 3: sin duplicados (§11.10)
        osmosis = next(d for d in documents if d["title"] == "Ósmosis celular")
        assert osmosis["status"] == "indexed"


def test_sync_removes_deleted_notes(
    test_settings, vault_dir: Path, no_worker, indexed_mocks
) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        _configure(client, vault_dir)
        client.post("/api/v1/obsidian/sync")
        (vault_dir / "03-Resúmenes" / "Resumen-tema-1.md").unlink()
        result = client.post("/api/v1/obsidian/sync").json()
        assert result["removed"] == ["03-Resúmenes/Resumen-tema-1.md"]

        documents = client.get("/api/v1/documents", params={"limit": 50}).json()["items"]
        assert len(documents) == 2
        status = client.get("/api/v1/obsidian/status").json()
        assert status["note_counts"] == {"pending": 2}


def test_sync_skips_content_duplicated_in_library(
    test_settings, vault_dir: Path, no_worker, make_markdown
) -> None:
    from app.ingestion.service import import_file

    app = create_app(test_settings)
    # documento externo (biblioteca) con el MISMO contenido que una nota
    path = make_markdown(name="igual.md", content=OSMOSIS_MD)
    with app.state.session_factory() as session:
        import_file(session, app.state.settings, filename="igual.md", source=path)
        session.commit()

    with TestClient(app) as client:
        _configure(client, vault_dir)
        result = client.post("/api/v1/obsidian/sync").json()
        assert result["skipped_duplicates"] == ["01-Conceptos/Osmosis.md"]
        assert "01-Conceptos/Osmosis.md" not in result["added"]


def test_sync_respects_include_dirs(test_settings, vault_dir: Path, no_worker) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        _configure(client, vault_dir, include_dirs=["03-Resúmenes"])
        result = client.post("/api/v1/obsidian/sync").json()
        assert result["added"] == ["03-Resúmenes/Resumen-tema-1.md"]
        assert result["notes_total"] == 1


def test_note_detail_404_for_library_document(
    test_settings, vault_dir: Path, no_worker, make_markdown
) -> None:
    from app.ingestion.service import import_file

    app = create_app(test_settings)
    path = make_markdown(name="externo.md", content="# Externo\n\nFuera de la bóveda.\n")
    with app.state.session_factory() as session:
        document, _ = import_file(session, app.state.settings, filename="externo.md", source=path)
        session.commit()
        external_id = document.id

    with TestClient(app) as client:
        assert client.get(f"/api/v1/obsidian/notes/{external_id}").status_code == 404


# --- borradores de IA ------------------------------------------------------


def test_create_draft_writes_frontmatter_and_never_overwrites(
    test_settings, vault_dir: Path
) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        _configure(client, vault_dir)
        body = {
            "title": "Resumen ósmosis",
            "content": "## Resumen\n\nLa ósmosis es un transporte pasivo...",
        }
        first = client.post("/api/v1/obsidian/notes", json=body).json()
        second = client.post("/api/v1/obsidian/notes", json=body).json()

        assert first["filename"] == "Resumen-ósmosis.md"
        assert second["filename"] == "Resumen-ósmosis-2.md"  # nunca sobrescribe (§11)
        drafts = list((vault_dir / "04-Notas-IA").glob("*.md"))
        assert len(drafts) == 2
        content = (vault_dir / "04-Notas-IA" / first["filename"]).read_text(encoding="utf-8")
        assert "tags:\n  - ia/borrador" in content and "source: ia" in content
        assert first["obsidian_url"].startswith("obsidian://open?vault=MiConocimiento&file=04-Notas-IA/")


def test_create_draft_requires_vault(test_settings) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/obsidian/notes", json={"title": "X", "content": "Y"}
        )
        assert response.status_code == 400
        assert "bóveda" in response.json()["detail"]


def test_sync_service_via_direct_session(test_settings, vault_dir: Path, no_worker) -> None:
    """El servicio también funciona sin HTTP (lo usa la vigilancia automática)."""
    app = create_app(test_settings)
    with TestClient(app) as client:
        _configure(client, vault_dir)
    sync = ObsidianSync(app.state.session_factory, app.state.settings)
    outcome = sync.sync()
    assert len(outcome.added) == 3 and outcome.jobs_queued == 3
    # nota modificada y detectada por el vigilante
    (vault_dir / "01-Conceptos" / "Osmosis.md").write_text(
        OSMOSIS_MD + "\nEditada por el usuario en Obsidian.\n", encoding="utf-8"
    )
    outcome2 = sync.sync()
    assert outcome2.updated == ["01-Conceptos/Osmosis.md"]
