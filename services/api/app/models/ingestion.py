"""Modelo IngestionJob: cola de trabajos persistente en SQLite (Fase 2).

Requisitos de la especificación (sección 18): progreso consultable, errores
registrados, reintentos, cancelación segura, recuperación tras reinicio y
ningún procesamiento concurrente del mismo documento.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base
from app.models.document import utcnow


class IngestionJob(Base):
    """Trabajo de procesamiento documental (import o reindex)."""

    __tablename__ = "ingestion_jobs"
    __table_args__ = (Index("ix_jobs_status", "status"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # uuid4 hex
    document_id: Mapped[str] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    job_type: Mapped[str] = mapped_column(String(16), default="import")  # import|reindex
    status: Mapped[str] = mapped_column(String(16), default="queued")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    # Notas del proceso (extractor usado, archivo modificado, recuperación...)
    detail: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)
    # Cancelación segura: se comprueba entre etapas, nunca interrumpe a mitad
    # de escritura; el trabajo marca el estado en el punto seguro más cercano.
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    document: Mapped["Document"] = relationship(back_populates="jobs")  # type: ignore[name-defined]  # noqa: F821
