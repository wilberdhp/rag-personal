"""Pruebas del health check y de la inicialización de la app."""

from __future__ import annotations

from app.db.init_db import DATA_SUBDIRS
from app.main import create_app


def test_health_ok_even_without_external_services(client) -> None:
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.json()

    # La app funciona aunque Ollama/Qdrant estén caídos (degradación, no fallo)
    assert body["status"] == "ok"
    assert body["checks"]["database"]["ok"] is True
    assert body["checks"]["ollama"]["ok"] is False
    assert body["checks"]["qdrant"]["ok"] is False
    assert body["checks"]["ollama"]["detail"]  # mensaje comprensible
    assert body["app_version"]


def test_root_and_docs_available(client) -> None:
    root = client.get("/")
    assert root.status_code == 200
    assert "name" in root.json()

    assert client.get("/docs").status_code == 200


def test_data_dirs_created_on_startup(test_settings) -> None:
    create_app(test_settings)
    for sub in DATA_SUBDIRS:
        assert (test_settings.data_dir / sub).is_dir(), f"falta {sub}"


def test_database_file_created_on_startup(test_settings) -> None:
    create_app(test_settings)
    assert test_settings.database_path.exists()
