"""Servicio de acceso a Qdrant (127.0.0.1:6333).

Fase 1: conectividad y versión del servicio.
Fase 3: colección ``knowledge_chunks``, inserción/actualización/borrado,
búsqueda con filtros por metadatos y reconstrucción del índice, construidas
sobre este mismo módulo para mantener el contrato estable.
"""

from __future__ import annotations

import time

import httpx
from pydantic import BaseModel


class QdrantPing(BaseModel):
    """Resultado de la comprobación de conectividad con Qdrant."""

    reachable: bool
    latency_ms: float | None = None
    version: str | None = None
    detail: str | None = None


class QdrantService:
    """Cliente asíncrono ligero sobre la API REST de Qdrant."""

    def __init__(
        self,
        base_url: str,
        timeout: float = 2.5,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._transport = transport

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self._base_url,
            timeout=self._timeout,
            transport=self._transport,
        )

    async def ping(self) -> QdrantPing:
        """Comprueba conectividad con ``GET /`` (devuelve título y versión)."""
        start = time.perf_counter()
        try:
            async with self._client() as client:
                resp = await client.get("/")
                resp.raise_for_status()
                latency = (time.perf_counter() - start) * 1000
                payload = resp.json()
                return QdrantPing(
                    reachable=True, latency_ms=round(latency, 1), version=payload.get("version")
                )
        except (httpx.HTTPError, ValueError) as exc:
            return QdrantPing(
                reachable=False,
                detail=f"Qdrant no está accesible en {self._base_url}: {type(exc).__name__}",
            )
