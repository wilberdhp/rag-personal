"""Endpoints de salud de la API (Fase 1)."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import EngineDep, SettingsDep
from app.db.base import ping_database
from app.llm.ollama_client import OllamaClient
from app.rag.qdrant_service import QdrantService
from app.schemas.health import CheckResult, HealthResponse

router = APIRouter(prefix="/health", tags=["health"])


@router.get(
    "",
    response_model=HealthResponse,
    summary="Salud de la API, base de datos y conectividad con Ollama/Qdrant",
)
async def read_health(settings: SettingsDep, engine: EngineDep) -> HealthResponse:
    """Comprobación rápida del sistema.

    ``status`` es "ok" mientras la API y su base de datos funcionan; el estado
    de Ollama y Qdrant se informa de forma independiente para que la interfaz
    pueda mostrar servicios degradados sin interpretarlo como un fallo total.
    """
    checks: dict[str, CheckResult] = {}

    try:
        latency = ping_database(engine)
        checks["database"] = CheckResult(ok=True, latency_ms=round(latency, 1))
    except Exception as exc:  # pragma: no cover - depende del entorno
        checks["database"] = CheckResult(
            ok=False, detail=f"Error de base de datos: {type(exc).__name__}"
        )

    ollama = await OllamaClient(
        settings.ollama_url, settings.service_timeout_seconds
    ).ping()
    checks["ollama"] = CheckResult(
        ok=ollama.reachable, latency_ms=ollama.latency_ms, detail=ollama.detail
    )

    qdrant = await QdrantService(
        settings.qdrant_url, settings.service_timeout_seconds
    ).ping()
    checks["qdrant"] = CheckResult(
        ok=qdrant.reachable, latency_ms=qdrant.latency_ms, detail=qdrant.detail
    )

    overall = "ok" if checks["database"].ok else "degraded"
    return HealthResponse(
        status=overall,
        app_version=settings.app_version,
        environment=settings.environment,
        checks=checks,
    )
