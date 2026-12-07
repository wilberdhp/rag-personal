"""Simuladores HTTP de Ollama y Qdrant para las pruebas del RAG (Fase 3).

- ``make_embed_transport``: Ollama con /api/tags y /api/embed deterministas.
- ``QdrantMemory``: colecciones y puntos en memoria (exists/create/info,
  upsert con espera, delete por filtro, search con filtros por payload).
- ``make_chat_transport``: Ollama con /api/chat en NDJSON streaming.
"""

from __future__ import annotations

import hashlib
import json

import httpx


def embedding_vector(text: str, dim: int = 8) -> list[float]:
    """Vector determinista por texto (misma entrada → mismo vector)."""
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    return [round((byte % 100) / 100.0, 3) for byte in digest[:dim]]


def make_embed_transport(
    *,
    dim: int = 8,
    installed: tuple[str, ...] = ("gemma4:12b", "embeddinggemma"),
    capture: list | None = None,
) -> httpx.MockTransport:
    """Ollama simulado: tags + embeddings (respuesta por lotes, como /api/embed)."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": name} for name in installed]})
        if request.url.path == "/api/embed":
            body = json.loads(request.content)
            if capture is not None:
                capture.append(body)
            texts = body["input"]
            vectors = [embedding_vector(text, dim) for text in texts]
            return httpx.Response(200, json={"embeddings": vectors})
        return httpx.Response(404, json={"error": "not found"})

    return httpx.MockTransport(handler)


def make_embed_mixed_dims_transport(dim: int = 8) -> httpx.MockTransport:
    """Embeddings con dimensiones inconsistentes (validación debe fallar)."""

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        texts = body["input"]
        vectors = [
            embedding_vector(text, dim + 1 if index % 2 else dim)
            for index, text in enumerate(texts)
        ]
        return httpx.Response(200, json={"embeddings": vectors})

    return httpx.MockTransport(handler)


def make_chat_transport(
    *,
    installed: tuple[str, ...] = ("gemma4:12b", "embeddinggemma"),
    chunks: tuple[str, ...] = ("Respuesta", " simulada"),
    capture: list | None = None,
    error: str | None = None,
) -> httpx.MockTransport:
    """Ollama simulado con /api/chat en streaming NDJSON."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": name} for name in installed]})
        if request.url.path == "/api/chat":
            body = json.loads(request.content)
            if capture is not None:
                capture.append(body)
            lines = []
            if error:
                return httpx.Response(200, json={"error": error})
            for chunk_text in chunks:
                lines.append(
                    json.dumps({"message": {"role": "assistant", "content": chunk_text}, "done": False})
                )
            lines.append(json.dumps({"message": {"role": "assistant", "content": ""}, "done": True}))
            return httpx.Response(
                200,
                content=("\n".join(lines) + "\n").encode("utf-8"),
                headers={"content-type": "application/x-ndjson"},
            )
        return httpx.Response(404, json={"error": "not found"})

    return httpx.MockTransport(handler)


class QdrantMemory:
    """Qdrant simulado con estado en memoria y soporte de filtros por payload."""

    def __init__(
        self,
        *,
        search_hits: list[dict] | None = None,
        version: str = "1.12.4",
        ignore_deletes: bool = False,
    ) -> None:
        self.collections: dict[str, dict] = {}
        self.search_hits = search_hits or []
        self.version = version
        self.ignore_deletes = ignore_deletes
        self.deleted_filters: list[dict] = []
        self.upserted: list[dict] = []
        self.created: list[str] = []
        self.last_search_body: dict | None = None

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)

    def handler(self, request: httpx.Request) -> httpx.Response:
        method, path = request.method, request.url.path

        if method == "GET" and path == "/":
            return httpx.Response(200, json={"title": "qdrant", "version": self.version})

        parts = [p for p in path.split("/") if p]
        if len(parts) >= 2 and parts[0] == "collections":
            name = parts[1]

            if method == "GET" and len(parts) == 3 and parts[2] == "exists":
                return httpx.Response(200, json={"exists": name in self.collections})

            if method == "GET" and len(parts) == 2:
                collection = self.collections.get(name)
                if collection is None:
                    return httpx.Response(404, json={"status": {"error": "Not found"}})
                return httpx.Response(
                    200,
                    json={
                        "result": {
                            "config": {
                                "params": {
                                    "vectors": {"size": collection["size"], "distance": "Cosine"}
                                }
                            },
                            "points_count": len(collection["points"]),
                        }
                    },
                )

            if method == "PUT" and len(parts) == 2:
                body = json.loads(request.content)
                vectors = body.get("vectors", {})
                self.collections[name] = {"size": vectors["size"], "points": {}}
                self.created.append(name)
                return httpx.Response(200, json={"result": "ok", "status": "ok"})

            if method == "PUT" and len(parts) == 3 and parts[2] == "points":
                body = json.loads(request.content)
                for point in body["points"]:
                    self.collections[name]["points"][point["id"]] = (
                        point["vector"],
                        point["payload"],
                    )
                    self.upserted.append(point)
                return httpx.Response(
                    200, json={"result": {"operation_id": 1, "status": "acknowledged"}}
                )

            if method == "POST" and len(parts) == 4 and parts[2] == "points" and parts[3] == "delete":
                body = json.loads(request.content)
                self.deleted_filters.append(body)
                if not self.ignore_deletes:
                    collection = self.collections.get(name, {"points": {}})
                    must = body.get("filter", {}).get("must", [])
                    doc_id = next(
                        (
                            m["match"]["value"]
                            for m in must
                            if m.get("key") == "document_id"
                        ),
                        None,
                    )
                    if doc_id is not None:
                        for point_id in [
                            pid
                            for pid, (_v, payload) in collection["points"].items()
                            if payload.get("document_id") == doc_id
                        ]:
                            del collection["points"][point_id]
                return httpx.Response(200, json={"result": {"status": "completed"}})

            if method == "POST" and len(parts) == 4 and parts[2] == "points" and parts[3] == "search":
                body = json.loads(request.content)
                self.last_search_body = body
                results = []
                for hit in self.search_hits:
                    if not self._matches_filters(hit.get("payload", {}), body.get("filter")):
                        continue
                    results.append(hit)
                return httpx.Response(200, json={"result": results})

        return httpx.Response(404, json={"error": "not found"})

    @staticmethod
    def _matches_filters(payload: dict, qdrant_filter: dict | None) -> bool:
        if not qdrant_filter:
            return True
        for condition in qdrant_filter.get("must", []):
            key = condition.get("key")
            expected = (condition.get("match") or {}).get("value")
            if payload.get(key) != expected:
                return False
        return True
