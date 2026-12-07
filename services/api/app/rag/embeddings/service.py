"""Servicio de embeddings vía Ollama (Fase 3, sección 9 de la especificación).

- Calcula embeddings de documentos y de preguntas (con prefijo de instrucción
  configurable: p. ej. embeddinggemma recomienda ``task: search result | query:``).
- Procesa por lotes para limitar el uso de RAM.
- No asume dimensiones fijas: las obtiene del propio vector y las valida.
- Evita cálculos duplicados con una caché en memoria por (modelo, texto).
- Errores con mensajes comprensibles (modelos no instalados, servicio caído).
"""

from __future__ import annotations

import hashlib
import logging

import httpx

logger = logging.getLogger(__name__)

# Tamaño interno de sub-lote por petición HTTP (aún menor que embed_batch_size
# si el usuario configura lotes grandes; 32 documentos por llamada es seguro)
_HTTP_BATCH = 32


class EmbeddingError(Exception):
    """No se pudo calcular el embedding (mensaje comprensible para la UI)."""


class EmbeddingService:
    """Cliente asíncrono de embeddings sobre ``POST /api/embed`` de Ollama."""

    def __init__(
        self,
        base_url: str,
        model: str,
        timeout: float = 30.0,
        query_prefix: str = "",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self.model = model
        self._timeout = timeout
        self.query_prefix = query_prefix
        self._transport = transport
        self._cache: dict[tuple[str, str], list[float]] = {}

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self._base_url, timeout=self._timeout, transport=self._transport
        )

    # --- núcleo ---------------------------------------------------------

    async def _embed_batch(self, texts: list[str]) -> list[list[float]]:
        """Llama a ``/api/embed`` con un lote y valida la respuesta."""
        try:
            async with self._client() as client:
                resp = await client.post("/api/embed", json={"model": self.model, "input": texts})
                resp.raise_for_status()
                payload = resp.json()
        except httpx.HTTPStatusError as exc:
            raise EmbeddingError(
                f"Ollama rechazó el cálculo de embeddings ({exc.response.status_code}). "
                f"Comprueba que el modelo «{self.model}» esté instalado (`ollama list`)."
            ) from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise EmbeddingError(
                f"Ollama no está accesible en {self._base_url}: {type(exc).__name__}"
            ) from exc

        embeddings = payload.get("embeddings")
        if not isinstance(embeddings, list) or len(embeddings) != len(texts):
            raise EmbeddingError(
                "Respuesta de embeddings incompleta: Ollama no devolvió un vector por texto."
            )
        vectors: list[list[float]] = []
        for vector in embeddings:
            if not isinstance(vector, list) or not vector:
                raise EmbeddingError("Ollama devolvió un vector vacío.")
            vectors.append([float(x) for x in vector])
        return vectors

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Embeddings de una lista de textos (lotes + caché + validación de dims)."""
        results: list[list[float] | None] = [None] * len(texts)
        pending: list[tuple[int, str]] = []
        for index, text in enumerate(texts):
            key = self._cache_key(text)
            cached = self._cache.get(key)
            if cached is not None:
                results[index] = cached
            else:
                pending.append((index, text))

        for start in range(0, len(pending), _HTTP_BATCH):
            batch = pending[start : start + _HTTP_BATCH]
            vectors = await self._embed_batch([text for _, text in batch])
            dimensions = {len(v) for v in vectors}
            if len(dimensions) != 1:
                raise EmbeddingError(
                    "Ollama devolvió vectores de dimensiones distintas en el mismo lote."
                )
            for (index, text), vector in zip(batch, vectors):
                results[index] = vector
                self._cache[self._cache_key(text)] = vector

        if any(v is None for v in results):  # pragma: no cover - defensivo
            raise EmbeddingError("Faltaron vectores en el cálculo de embeddings.")
        return [v for v in results if v is not None]

    async def embed_query(self, text: str) -> list[float]:
        """Embedding de una consulta con el prefijo de instrucción configurado."""
        prepared = f"{self.query_prefix}{text}" if self.query_prefix else text
        vectors = await self.embed_texts([prepared])
        return vectors[0]

    def dimension(self, vectors: list[list[float]]) -> int:
        """Dimensión común de un conjunto de vectores; valida consistencia."""
        dims = {len(v) for v in vectors}
        if len(dims) != 1:
            raise EmbeddingError(f"Vectores con dimensiones inconsistentes: {sorted(dims)}")
        return dims.pop()

    def _cache_key(self, text: str) -> tuple[str, str]:
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        return (self.model, digest)

    async def check_model_installed(self, installed_names: list[str] | None = None) -> None:
        """Valida que el modelo de embeddings esté instalado.

        Lanza ``EmbeddingError`` con la lista de modelos disponibles si no lo está.
        ``installed_names`` permite pasar los tags ya obtenidos (evita otra llamada).
        """
        from app.llm.ollama_client import model_matches

        if installed_names is None:
            try:
                async with self._client() as client:
                    resp = await client.get("/api/tags")
                    resp.raise_for_status()
                    installed_names = [
                        raw.get("name") or raw.get("model") or ""
                        for raw in resp.json().get("models", [])
                    ]
            except (httpx.HTTPError, ValueError) as exc:
                raise EmbeddingError(
                    f"Ollama no está accesible en {self._base_url}: {type(exc).__name__}"
                ) from exc

        if not any(model_matches(self.model, name) for name in installed_names):
            available = ", ".join(installed_names) if installed_names else "ninguno"
            raise EmbeddingError(
                f"El modelo de embeddings «{self.model}» no está instalado en Ollama. "
                f"Modelos disponibles: {available}. Instálalo con "
                f"`ollama pull {self.model}` o cambia PKAI_EMBEDDING_MODEL."
            )
