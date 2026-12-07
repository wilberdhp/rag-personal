"""Pruebas de /api/v1/system/status y /api/v1/system/models."""

from __future__ import annotations


def test_system_status_degraded_when_services_down(client) -> None:
    resp = client.get("/api/v1/system/status")
    assert resp.status_code == 200
    body = resp.json()

    assert body["status"] == "degraded"  # Ollama y Qdrant caídos
    assert body["database"]["ok"] is True
    assert body["ollama"]["reachable"] is False
    assert body["qdrant"]["reachable"] is False


def test_model_status_is_unknown_when_ollama_unreachable(client) -> None:
    body = client.get("/api/v1/system/status").json()

    # "installed" es None (desconocido), nunca False: no se pudo comprobar
    assert body["models"]["chat"]["installed"] is None
    assert body["models"]["chat"]["configured"]  # modelo por defecto configurado
    assert body["models"]["available"] == []


def test_vision_model_without_configuration(client) -> None:
    body = client.get("/api/v1/system/status").json()
    vision = body["models"]["vision"]
    assert vision["configured"] is None
    assert vision["installed"] is None


def test_system_models_without_ollama(client) -> None:
    resp = client.get("/api/v1/system/models")
    assert resp.status_code == 200
    body = resp.json()
    assert body["ollama_reachable"] is False
    assert body["installed"] == []
    assert body["detail"]  # mensaje comprensible del motivo
