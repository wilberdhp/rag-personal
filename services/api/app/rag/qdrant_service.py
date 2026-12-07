"""Servicio de acceso a Qdrant (127.0.0.1:6333).

Fase 1: conectividad y versión del servicio.
Fase 3: colección ``knowledge_chunks`` — creación con identidad del modelo de
embeddings, inserción/actualización/borrado, búsqueda con filtros por
metadatos y recuperación por documento, sobre la API REST (sin cliente extra).
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

import httpx
from pydantic import BaseModel

logger = logging.getLogger(__name__)


class QdrantError(Exception):
    """Error de operación contra Qdrant con mensaje comprensible."""


class CollectionMismatch(QdrantError):
    """La colección existe con dimensiones distintas (requiere reconstrucción)."""


class QdrantPing(BaseModel):
    """Resultado de la comprobación de conectividad con Qdrant."""

    reachable: bool
    latency_ms: float | None = None
    version: str | None = None
    detail: str | None = None


@dataclass
class QdrantPoint:
    """Punto a indexar: id UUID (string), vector y payload con metadatos."""

    id: str
    vector: list[float]
    payload: dict[str, object] = field(default_factory=dict)


@dataclass
class QdrantHit:
    """Resultado de búsqueda con su score y payload."""

    id: str
    score: float
    payload: dict[str, object]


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

    def _error(self, exc: Exception, operation: str) -> QdrantError:
        return QdrantError(f"Qdrant ({self._base_url}) falló en «{operation}»: {type(exc).__name__}")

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

    # --- colección (Fase 3) ---------------------------------------------

    async def collection_exists(self, name: str) -> bool:
        try:
            async with self._client() as client:
                resp = await client.get(f"/collections/{name}/exists")
                resp.raise_for_status()
                return bool(resp.json().get("exists"))
        except httpx.HTTPError as exc:
            raise self._error(exc, f"comprobar colección {name}") from exc

    async def collection_info(self, name: str) -> dict[str, object]:
        """Config y conteo de puntos de la colección (para validar dimensiones)."""
        try:
            async with self._client() as client:
                resp = await client.get(f"/collections/{name}")
                resp.raise_for_status()
                result = resp.json().get("result", {})
        except httpx.HTTPError as exc:
            raise self._error(exc, f"leer colección {name}") from exc
        config = (result.get("config") or {}).get("params") or {}
        vectors = config.get("vectors") or {}
        size = vectors.get("size") if isinstance(vectors, dict) else None
        return {
            "points_count": result.get("points_count"),
            "vector_size": size,
            "distance": vectors.get("distance") if isinstance(vectors, dict) else None,
        }

    async def ensure_collection(self, name: str, vector_size: int) -> None:
        """Crea la colección si no existe (Cosine); valida dimensiones si existe.

        Si la colección existe con otro tamaño de vector (modelo cambiado),
        lanza ``CollectionMismatch``: la reconstrucción es decisión del usuario
        (regla nº 20: no destruir el índice existente automáticamente).
        """
        try:
            if await self.collection_exists(name):
                info = await self.collection_info(name)
                existing = info.get("vector_size")
                if existing is not None and int(existing) != vector_size:
                    raise CollectionMismatch(
                        f"La colección «{name}» existe con vectores de {existing} dimensiones "
                        f"y el modelo actual produce {vector_size}. Reconstruye el índice "
                        "(cambia de modelo y usa Reprocesar, o elimina la colección)."
                    )
                return
            async with self._client() as client:
                resp = await client.put(
                    f"/collections/{name}",
                    json={"vectors": {"size": vector_size, "distance": "Cosine"}},
                )
                resp.raise_for_status()
        except CollectionMismatch:
            raise
        except httpx.HTTPError as exc:
            raise self._error(exc, f"crear colección {name}") from exc

    # --- puntos ----------------------------------------------------------

    async def upsert_points(self, name: str, points: list[QdrantPoint]) -> int:
        """Inserta/actualiza puntos (espera confirmación) y devuelve el nº insertado."""
        if not points:
            return 0
        body = {
            "points": [
                {"id": point.id, "vector": point.vector, "payload": point.payload}
                for point in points
            ]
        }
        try:
            async with self._client() as client:
                resp = await client.put(f"/collections/{name}/points?wait=true", json=body)
                resp.raise_for_status()
                result = resp.json().get("result", {})
                return int(result.get("operation_id") is not None or len(points))
        except httpx.HTTPError as exc:
            raise self._error(exc, f"indexar {len(points)} puntos") from exc

    async def delete_points_by_document(self, name: str, document_id: str) -> int:
        """Elimina todos los puntos de un documento por filtro de payload."""
        body = {"filter": {"must": [{"key": "document_id", "match": {"value": document_id}}]}}
        try:
            async with self._client() as client:
                resp = await client.post(f"/collections/{name}/points/delete?wait=true", json=body)
                resp.raise_for_status()
                return 1
        except httpx.HTTPError as exc:
            raise self._error(exc, f"eliminar puntos del documento {document_id}") from exc

    # --- búsqueda ---------------------------------------------------------

    @staticmethod
    def build_filter(filters: dict[str, str | None]) -> dict[str, object] | None:
        """Convierte filtros de metadatos al formato de filtro de Qdrant."""
        must = []
        for key, value in filters.items():
            if value:
                must.append({"key": key, "match": {"value": value}})
        return {"must": must} if must else None

    async def search(
        self,
        name: str,
        vector: list[float],
        limit: int = 10,
        filters: dict[str, str | None] | None = None,
        score_threshold: float | None = None,
    ) -> list[QdrantHit]:
        """Búsqueda por similitud con filtros de payload opcionales."""
        body: dict[str, object] = {"vector": vector, "limit": limit, "with_payload": True}
        qdrant_filter = self.build_filter(filters or {})
        if qdrant_filter:
            body["filter"] = qdrant_filter
        if score_threshold is not None:
            body["score_threshold"] = score_threshold
        try:
            async with self._client() as client:
                resp = await client.post(f"/collections/{name}/points/search", json=body)
                resp.raise_for_status()
                result = resp.json().get("result", [])
        except httpx.HTTPError as exc:
            raise self._error(exc, "búsqueda semántica") from exc

        hits: list[QdrantHit] = []
        for raw in result:
            hits.append(
                QdrantHit(
                    id=str(raw.get("id", "")),
                    score=float(raw.get("score", 0.0)),
                    payload=raw.get("payload") or {},
                )
            )
        return hits
