"""Configuración central de la aplicación (pydantic-settings + archivo .env).

- Todas las variables usan el prefijo ``PKAI_`` y se leen de ``services/api/.env``.
- Los valores por defecto apuntan a servicios locales (127.0.0.1) según la
  especificación del proyecto.
- Ver plantilla completa en ``services/api/.env.example``.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# services/api/app/core/config.py → [0]=core, [1]=app, [2]=api,
# [3]=services/api, [4]=raíz del repositorio
_REPO_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    """Valores de configuración cargados de variables de entorno y de .env."""

    model_config = SettingsConfigDict(
        env_prefix="PKAI_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Aplicación ---
    app_name: str = "Personal Knowledge AI"
    app_version: str = "0.1.0"
    environment: Literal["dev", "prod"] = "dev"
    log_level: str = "INFO"
    host: str = "127.0.0.1"
    port: int = 8000
    cors_origins: str = "http://127.0.0.1:5173,http://localhost:5173"

    # --- Almacenamiento ---
    data_dir: Path = _REPO_ROOT / "data"
    db_url: str | None = None

    # --- Servicios locales ---
    ollama_url: str = "http://127.0.0.1:11434"
    qdrant_url: str = "http://127.0.0.1:6333"
    service_timeout_seconds: float = Field(default=2.5, gt=0, le=60)

    # --- Modelos Ollama (nombres configurables; nunca fijados en otros módulos) ---
    chat_model: str = "gemma4:12b"
    advanced_chat_model: str = "gemma4:26b"
    embedding_model: str = "embeddinggemma"
    vision_model: str | None = None

    # --- RAG (se aplican a partir de la Fase 3; ya configurables) ---
    chunk_size_tokens: int = Field(default=512, ge=128, le=4096)
    chunk_overlap_tokens: int = Field(default=80, ge=0, le=1024)
    retrieval_top_k: int = Field(default=6, ge=1, le=50)
    similarity_threshold: float = Field(default=0.35, ge=0.0, le=1.0)
    hybrid_search: bool = True
    hybrid_alpha: float = Field(default=0.6, ge=0.0, le=1.0)

    # --- Ingesta documental (Fase 2) ---
    # Workers concurrentes de procesamiento; limitar para no saturar la RAM.
    ingestion_workers: int = Field(default=1, ge=1, le=8)
    # Tamaño máximo de archivo al importar (MB).
    max_upload_mb: int = Field(default=100, ge=1, le=4096)

    @model_validator(mode="after")
    def _validate_relations(self) -> "Settings":
        if self.chunk_overlap_tokens >= self.chunk_size_tokens:
            raise ValueError(
                "PKAI_CHUNK_OVERLAP_TOKENS debe ser menor que PKAI_CHUNK_SIZE_TOKENS"
            )
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        """Orígenes CORS como lista limpia."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def database_url(self) -> str:
        """URL SQLAlchemy; por defecto SQLite en ``<data_dir>/metadata/app.db``."""
        if self.db_url:
            return self.db_url
        return f"sqlite:///{(self.data_dir / 'metadata' / 'app.db').as_posix()}"

    @property
    def database_path(self) -> Path:
        """Ruta del fichero SQLite derivada de la URL configurada."""
        if self.database_url.startswith("sqlite:///"):
            suffix = self.database_url.removeprefix("sqlite:///")
            return Path(suffix) if suffix else self.data_dir / "metadata" / "app.db"
        return self.data_dir / "metadata" / "app.db"


@lru_cache
def get_settings() -> Settings:
    """Devuelve la configuración cacheada (uso en tiempo de ejecución)."""
    return Settings()
