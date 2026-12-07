"""Activos visuales multimodales (Fase 6, §12).

``ImageAsset`` conserva, para cada imagen: el archivo original (nunca se
elimina), la miniatura generada bajo demanda, el texto OCR si existe, la
descripción generada por el modelo de visión (si está disponible), y la
referencia al documento de origen con página y coordenadas cuando están
disponibles (imágenes incrustadas en PDF).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base
from app.models.document import utcnow


def new_image_id() -> str:
    return uuid.uuid4().hex


class ImageAsset(Base):
    """Imagen asociada a un documento, con OCR y descripción de visión."""

    __tablename__ = "image_assets"
    __table_args__ = (
        UniqueConstraint("document_id", "rel_path", name="uq_image_asset_path"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_image_id)
    document_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    rel_path: Mapped[str] = mapped_column(String(1024))  # original, relativo a data_dir
    thumbnail_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    source: Mapped[str] = mapped_column(String(32), default="upload")  # upload | pdf-embedded
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 1-based si hay página
    location: Mapped[str | None] = mapped_column(String(128), nullable=True)  # "x0,y0,x1,y1"
    width: Mapped[int] = mapped_column(Integer, default=0)
    height: Mapped[int] = mapped_column(Integer, default=0)
    ocr_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    description_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    analyzed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    document: Mapped["Document"] = relationship()  # noqa: F821
