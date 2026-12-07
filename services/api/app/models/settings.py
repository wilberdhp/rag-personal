"""Configuración de usuario persistente (Fase 4, secciones 16/17/20).

Tabla clave-valor: cada fila guarda una sobrescritura de ``Settings`` en JSON.
El ``RuntimeConfig`` las carga al arrancar y las aplica sobre los valores base
del ``.env``; ``PUT /api/v1/settings`` las valida y persiste.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.document import utcnow


class UserSettings(Base):
    """Sobrescritura persistente de un ajuste editable desde la interfaz."""

    __tablename__ = "user_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)  # JSON del valor (bool/int/float/str)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
