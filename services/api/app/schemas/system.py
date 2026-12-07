"""Esquemas del estado del sistema y de los modelos de Ollama."""

from __future__ import annotations

from pydantic import BaseModel


class DatabaseStatus(BaseModel):
    """Estado de la base de datos SQLite local."""

    url: str
    path: str
    ok: bool
    latency_ms: float | None = None
    detail: str | None = None


class OllamaStatus(BaseModel):
    """Estado de conexión con Ollama."""

    url: str
    reachable: bool
    latency_ms: float | None = None
    version: str | None = None
    models_count: int | None = None
    detail: str | None = None


class QdrantStatus(BaseModel):
    """Estado de conexión con Qdrant."""

    url: str
    reachable: bool
    latency_ms: float | None = None
    version: str | None = None
    detail: str | None = None


class ConfiguredModelStatus(BaseModel):
    """Estado de un modelo configurado.

    ``installed`` es True/False cuando Ollama respondió y None cuando no se
    pudo comprobar (Ollama inaccesible); así la interfaz nunca confunde
    "no instalado" con "no comprobable".
    """

    configured: str | None
    installed: bool | None


class ModelsStatus(BaseModel):
    """Estado de los modelos configurados y lista de disponibles."""

    chat: ConfiguredModelStatus
    advanced_chat: ConfiguredModelStatus
    embedding: ConfiguredModelStatus
    vision: ConfiguredModelStatus
    available: list[str]


class CountsStatus(BaseModel):
    """Contadores reales de la biblioteca (dashboard; nada inventado)."""

    documents: int
    chunks: int
    pages: int
    indexed: int = 0
    active_jobs: int


class SystemStatus(BaseModel):
    """Respuesta de ``GET /api/v1/system/status``."""

    status: str  # "ok" | "degraded"
    app_name: str
    app_version: str
    environment: str
    data_dir: str
    database: DatabaseStatus
    ollama: OllamaStatus
    qdrant: QdrantStatus
    models: ModelsStatus
    counts: CountsStatus


class InstalledModel(BaseModel):
    """Modelo instalado en Ollama, listo para mostrar en la interfaz."""

    name: str
    parameter_size: str | None = None
    quantization_level: str | None = None
    family: str | None = None
    size_mb: int | None = None
    modified_at: str | None = None


class SystemModelsResponse(BaseModel):
    """Respuesta de ``GET /api/v1/system/models``."""

    ollama_reachable: bool
    detail: str | None = None
    installed: list[InstalledModel]
    configured: ModelsStatus
