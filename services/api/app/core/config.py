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
    hybrid_alpha: float = Field(default=0.6, ge=0.0, le=1.0)  # reservado para fusión ponderada
    rrf_k: int = Field(default=60, ge=1, le=1000)
    # Colección principal de Qdrant (sección 9 de la especificación)
    qdrant_collection: str = "knowledge_chunks"
    # Tamaño de lote para calcular embeddings (limita RAM en documentos grandes)
    embed_batch_size: int = Field(default=16, ge=1, le=256)
    # Prefijo de instrucción para las consultas de embeddings (p. ej. embeddinggemma
    # recomienda "task: search result | query: "). Vacío = sin prefijo.
    embed_query_prefix: str = ""
    # Límite de caracteres del contexto construido para el modelo (§9: respeta
    # el límite configurado del modelo; num_ctx viene en chat_num_ctx)
    context_max_chars: int = Field(default=6000, ge=500, le=100_000)
    # Eliminación de resultados redundantes (solapamiento entre fragmentos)
    search_dedup: bool = True
    # Tamaño del historial de búsquedas guardado
    search_history_limit: int = Field(default=100, ge=1, le=1000)

    # --- Generación con Ollama (Fase 3) ---
    chat_temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    chat_num_ctx: int = Field(default=8192, ge=512, le=131_072)
    chat_timeout_seconds: float = Field(default=120.0, gt=0, le=600)
    # Timeout para calcular embeddings (CPU local puede tardar en lotes grandes)
    embed_timeout_seconds: float = Field(default=60.0, gt=0, le=600)
    # Indexar automáticamente tras procesar cada documento (Fase 3)
    index_on_ingest: bool = True

    # --- Ingesta documental (Fase 2) ---
    # Workers concurrentes de procesamiento; limitar para no saturar la RAM.
    ingestion_workers: int = Field(default=1, ge=1, le=8)
    # Tamaño máximo de archivo al importar (MB).
    max_upload_mb: int = Field(default=100, ge=1, le=4096)

    # --- Privacidad (Fase 4, §20) ---
    # Búsqueda externa: opcional y desactivada por defecto (§10); sin efecto
    # hasta que exista el proveedor de búsqueda web
    external_search_enabled: bool = False
    # Confirmación antes de operaciones destructivas (borrar documentos, etc.)
    confirm_destructive: bool = True

    # --- Obsidian (Fase 5, §11/§20) ---
    # La ruta de la bóveda, las carpetas incluir/excluir y la sincronización
    # automática se gestionan por POST /api/v1/obsidian/configure (validan que
    # existan) y viven en la tabla obsidian_vault: una única fuente de verdad.
    # Carpeta de borradores generados por IA (relativa a la bóveda)
    obsidian_drafts_dir: str = Field(default="04-Notas-IA", max_length=512)
    # Vigilancia: segundos entre sondeos de la bóveda
    obsidian_sync_interval_seconds: int = Field(default=30, ge=5, le=3600)

    # --- Multimodal (Fase 6, §12/§997) ---
    # vision_model ya existía (None = análisis visual desactivado: la app no
    # inventa descripciones; OCR y metadatos siguen funcionando).
    # OCR local con tesseract (requiere el binario; idiomas instalados)
    ocr_enabled: bool = True
    # Idiomas tesseract, p. ej. "eng" o "spa+eng" si tesseract-ocr-spa está instalado
    ocr_language: str = Field(default="eng", max_length=32)
    # Límites para no saturar RAM (§18/§997): páginas OCR por PDF escaneado,
    # imágenes extraídas por PDF y análisis visuales por documento.
    ocr_max_pages: int = Field(default=50, ge=0, le=2000)
    images_max_per_document: int = Field(default=60, ge=0, le=2000)
    vision_max_images_analyzed: int = Field(default=12, ge=0, le=500)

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
