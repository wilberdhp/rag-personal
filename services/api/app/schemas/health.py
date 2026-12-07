"""Esquemas de los endpoints de salud."""

from __future__ import annotations

from pydantic import BaseModel


class CheckResult(BaseModel):
    """Resultado de una comprobación individual (base de datos, Ollama, Qdrant)."""

    ok: bool
    latency_ms: float | None = None
    detail: str | None = None


class HealthResponse(BaseModel):
    """Respuesta de ``GET /api/v1/health``."""

    status: str  # "ok" | "degraded"
    app_version: str
    environment: str
    checks: dict[str, CheckResult]
