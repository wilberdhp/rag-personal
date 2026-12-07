"""Estado del sistema, detección de modelos instalados en Ollama y biblioteca (Fases 1-2)."""

from __future__ import annotations

import logging

import httpx
from fastapi import APIRouter
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.api.deps import EngineDep, SessionFactoryDep, SettingsDep
from app.core.config import Settings
from app.db.base import ping_database
from app.ingestion.service import library_counts
from app.llm.ollama_client import OllamaClient, OllamaModel, model_matches
from app.vision.service import probe_multimodal
from app.rag.qdrant_service import QdrantService
from app.schemas.system import (
    ConfiguredModelStatus,
    CountsStatus,
    DatabaseStatus,
    InstalledModel,
    ModelsStatus,
    OllamaStatus,
    QdrantStatus,
    SystemModelsResponse,
    SystemStatus,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/system", tags=["system"])


def _configured_status(
    configured: str | None, tags: list[str] | None
) -> ConfiguredModelStatus:
    """Estado de un modelo configurado (tres estados).

    - ``tags is None`` → Ollama inaccesible: ``installed`` queda desconocido.
    - Sin modelo configurado → ``installed`` es None.
    - En caso contrario → comparación por tag (``model_matches``).
    """
    value = (configured or "").strip() or None
    if tags is None or value is None:
        return ConfiguredModelStatus(configured=value, installed=None)
    return ConfiguredModelStatus(
        configured=value, installed=any(model_matches(value, tag) for tag in tags)
    )


async def _collect_status(
    settings: Settings, engine: Engine, session_factory: sessionmaker[Session]
) -> tuple[SystemStatus, list[OllamaModel]]:
    """Reúne el estado de base de datos, Ollama, Qdrant, modelos y biblioteca."""
    # --- Base de datos SQLite ---
    db_ok, db_latency, db_detail = True, None, None
    try:
        db_latency = round(ping_database(engine), 1)
    except Exception as exc:  # pragma: no cover - depende del entorno
        db_ok, db_detail = False, f"Error de base de datos: {type(exc).__name__}"

    # --- Ollama ---
    client = OllamaClient(settings.ollama_url, settings.service_timeout_seconds)
    ping = await client.ping()
    models: list[OllamaModel] = []
    reachable = ping.reachable
    if reachable:
        try:
            models = await client.list_models()
        except httpx.HTTPError as exc:
            reachable = False
            ping.detail = f"No se pudo listar los modelos de Ollama: {type(exc).__name__}"

    tags: list[str] | None = [m.name for m in models] if reachable else None
    models_status = ModelsStatus(
        chat=_configured_status(settings.chat_model, tags),
        advanced_chat=_configured_status(settings.advanced_chat_model, tags),
        embedding=_configured_status(settings.embedding_model, tags),
        vision=_configured_status(settings.vision_model, tags),
        available=tags or [],
    )

    # --- Qdrant ---
    qdrant = await QdrantService(
        settings.qdrant_url, settings.service_timeout_seconds
    ).ping()

    # --- Contadores reales de la biblioteca (Fase 2) ---
    session = session_factory()
    try:
        counts = CountsStatus(**library_counts(session))
    except Exception as exc:  # pragma: no cover - depende del entorno
        logger.warning("No se pudieron calcular los contadores: %s", type(exc).__name__)
        counts = CountsStatus(documents=0, chunks=0, pages=0, active_jobs=0)
    finally:
        session.close()

    status = SystemStatus(
        status="ok" if (db_ok and reachable and qdrant.reachable) else "degraded",
        app_name=settings.app_name,
        app_version=settings.app_version,
        environment=settings.environment,
        data_dir=str(settings.data_dir),
        database=DatabaseStatus(
            url=settings.database_url,
            path=str(settings.database_path),
            ok=db_ok,
            latency_ms=db_latency,
            detail=db_detail,
        ),
        ollama=OllamaStatus(
            url=settings.ollama_url,
            reachable=reachable,
            latency_ms=ping.latency_ms,
            version=ping.version,
            models_count=len(models) if reachable else None,
            detail=ping.detail,
        ),
        qdrant=QdrantStatus(
            url=settings.qdrant_url,
            reachable=qdrant.reachable,
            latency_ms=qdrant.latency_ms,
            version=qdrant.version,
            detail=qdrant.detail,
        ),
        models=models_status,
        counts=counts,
    )
    return status, models


@router.get(
    "/status",
    response_model=SystemStatus,
    summary="Estado global del sistema (base de datos, Ollama, Qdrant y modelos)",
)
async def read_system_status(
    settings: SettingsDep, engine: EngineDep, session_factory: SessionFactoryDep
) -> SystemStatus:
    status, _ = await _collect_status(settings, engine, session_factory)
    return status


@router.get(
    "/models",
    response_model=SystemModelsResponse,
    summary="Modelos instalados en Ollama y estado de los configurados",
)
async def read_system_models(
    settings: SettingsDep, engine: EngineDep, session_factory: SessionFactoryDep
) -> SystemModelsResponse:
    status, models = await _collect_status(settings, engine, session_factory)
    installed = [
        InstalledModel(
            name=m.name,
            parameter_size=m.parameter_size,
            quantization_level=m.quantization_level,
            family=m.family,
            size_mb=round(m.size / (1024 * 1024)) if m.size else None,
            modified_at=m.modified_at,
        )
        for m in models
    ]
    return SystemModelsResponse(
        ollama_reachable=status.ollama.reachable,
        detail=status.ollama.detail,
        installed=installed,
        configured=status.models,
    )


@router.get(
    "/multimodal",
    summary="Compatibilidad multimodal real: versión de Ollama, modelos de visión y prueba de embeddings (§12)",
)
def multimodal_probe(settings: SettingsDep) -> dict:
    probe = probe_multimodal(settings)
    return probe.model_dump()
