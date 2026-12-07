"""Pruebas del servicio Qdrant con transporte HTTP simulado."""

from __future__ import annotations

import asyncio

import httpx

from app.rag.qdrant_service import QdrantService


def _handler(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/" and request.method == "GET":
        return httpx.Response(200, json={"title": "qdrant", "version": "1.12.4"})
    return httpx.Response(404, json={"error": "not found"})


def test_ping_returns_version() -> None:
    service = QdrantService("http://qdrant.test", transport=httpx.MockTransport(_handler))
    ping = asyncio.run(service.ping())
    assert ping.reachable is True
    assert ping.version == "1.12.4"
    assert ping.latency_ms is not None


def test_unreachable_qdrant_reports_not_reachable() -> None:
    service = QdrantService("http://127.0.0.1:59994", timeout=0.2)
    ping = asyncio.run(service.ping())
    assert ping.reachable is False
    assert ping.detail
