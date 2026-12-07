"""Integración con Ollama: detección de modelos, salud, embeddings vía /api/embed
en su propio servicio, y generación de chat en streaming (Fase 3).

El cliente no fija ningún modelo concreto: los nombres llegan por configuración
(``Settings``) y la interfaz pública se mantiene estable entre fases.
"""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator

import httpx
from pydantic import BaseModel


class OllamaModel(BaseModel):
    """Modelo instalado en Ollama (según ``/api/tags``)."""

    name: str
    size: int | None = None
    parameter_size: str | None = None
    quantization_level: str | None = None
    family: str | None = None
    modified_at: str | None = None


class OllamaPing(BaseModel):
    """Resultado de la comprobación de conectividad con Ollama."""

    reachable: bool
    latency_ms: float | None = None
    version: str | None = None
    detail: str | None = None


class OllamaGenerationError(Exception):
    """Fallo durante la generación (mensaje comprensible para la UI)."""


def model_matches(configured: str, installed_name: str) -> bool:
    """Comprueba si un modelo configurado corresponde a un tag instalado.

    - Coincidencia exacta: ``gemma4:12b`` == ``gemma4:12b``.
    - Sin tag explícito: ``embeddinggemma`` coincide con ``embeddinggemma:latest``.
    """
    configured = configured.strip()
    if not configured:
        return False
    if configured == installed_name:
        return True
    if ":" not in configured:
        return installed_name.split(":", 1)[0] == configured
    return False


class OllamaClient:
    """Cliente asíncrono ligero sobre la API HTTP de Ollama.

    Crea un ``httpx.AsyncClient`` por operación (frecuencia baja en Fase 1);
    en la Fase 3 la generación reutilizará una sesión persistente.
    """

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

    async def ping(self) -> OllamaPing:
        """Comprueba conectividad con ``/api/version`` midiendo la latencia."""
        start = time.perf_counter()
        try:
            async with self._client() as client:
                resp = await client.get("/api/version")
                resp.raise_for_status()
                latency = (time.perf_counter() - start) * 1000
                version = resp.json().get("version")
                return OllamaPing(reachable=True, latency_ms=round(latency, 1), version=version)
        except (httpx.HTTPError, ValueError) as exc:
            return OllamaPing(
                reachable=False,
                detail=f"Ollama no está accesible en {self._base_url}: {type(exc).__name__}",
            )

    async def list_models(self) -> list[OllamaModel]:
        """Devuelve los modelos instalados según ``/api/tags``.

        Lanza ``httpx.HTTPError`` si Ollama no responde; el llamante decide
        cómo degradar el comportamiento.
        """
        async with self._client() as client:
            resp = await client.get("/api/tags")
            resp.raise_for_status()
            payload = resp.json()
        models: list[OllamaModel] = []
        for raw in payload.get("models", []):
            details = raw.get("details") or {}
            models.append(
                OllamaModel(
                    name=raw.get("name") or raw.get("model") or "",
                    size=raw.get("size"),
                    parameter_size=details.get("parameter_size"),
                    quantization_level=details.get("quantization_level"),
                    family=details.get("family"),
                    modified_at=raw.get("modified_at"),
                )
            )
        return models

    def check_installed(self, configured: str | None, tags: list[str]) -> bool | None:
        """True/False si hay modelo configurado; None si no se configuró ninguno."""
        if not configured:
            return None
        return any(model_matches(configured, tag) for tag in tags)

    async def chat_stream(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        options: dict[str, object] | None = None,
    ) -> AsyncIterator[tuple[str, bool, dict]]:
        """Genera la respuesta con ``POST /api/chat`` en streaming (NDJSON).

        Produces ``(fragmento_texto, done, payload_en_bruto)`` por línea.
        Lanza ``OllamaGenerationError`` con mensaje comprensible en fallos.
        """
        body: dict[str, object] = {"model": model, "messages": messages, "stream": True}
        if options:
            body["options"] = options
        try:
            async with self._client() as client:
                async with client.stream("POST", "/api/chat", json=body) as resp:
                    resp.raise_for_status()
                    async for line in resp.aiter_lines():
                        if not line.strip():
                            continue
                        payload = json.loads(line)
                        if payload.get("error"):
                            raise OllamaGenerationError(
                                f"Ollama devolvió un error: {payload['error']}"
                            )
                        message = payload.get("message") or {}
                        yield str(message.get("content", "")), bool(payload.get("done")), payload
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                raise OllamaGenerationError(
                    f"El modelo «{model}» no está disponible en Ollama (404). "
                    "Revisa `ollama list` y ajusta PKAI_CHAT_MODEL."
                ) from exc
            raise OllamaGenerationError(
                f"Ollama respondió {exc.response.status_code} durante la generación."
            ) from exc
        except json.JSONDecodeError as exc:
            raise OllamaGenerationError(
                "Ollama envió una respuesta que no se pudo interpretar durante la generación."
            ) from exc
        except httpx.HTTPError as exc:
            raise OllamaGenerationError(
                f"Conexión con Ollama interrumpida durante la generación: {type(exc).__name__}. "
                "El modelo puede estar cargándose; reintenta."
            ) from exc
