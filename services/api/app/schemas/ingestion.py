"""Esquemas de la cola de trabajos de ingesta (Fase 2)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class JobOut(BaseModel):
    """Trabajo de la cola persistente (sección 18 de la especificación)."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    job_type: str
    status: str
    attempts: int
    detail: str | None = None
    error_message: str | None = None
    cancel_requested: bool
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None


class PaginatedJobs(BaseModel):
    items: list[JobOut]
    total: int
    limit: int
    offset: int
