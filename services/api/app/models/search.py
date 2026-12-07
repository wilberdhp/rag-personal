"""Historial de búsquedas (Fase 3, endpoint GET /api/v1/search/history)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.document import utcnow


class SearchHistory(Base):
    """Consulta de búsqueda registrada para el historial de la interfaz."""

    __tablename__ = "search_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    query: Mapped[str] = mapped_column(Text)
    mode_used: Mapped[str | None] = mapped_column(String(16))  # hybrid|semantic|lexical
    filters: Mapped[str | None] = mapped_column(Text)  # JSON con los filtros aplicados
    results_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
