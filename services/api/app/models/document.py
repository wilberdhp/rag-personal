"""Modelos de la biblioteca documental: Document y Chunk (Fase 2).

Los estados y campos siguen la especificación (secciones 7 y 17):
un documento solo pasa a "processed" tras verificar extracción y
fragmentación; la indexación en Qdrant (qdrant_point_id) llega en la Fase 3.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


def utcnow() -> datetime:
    """Instante actual con zona horaria (columnas timestamp)."""
    return datetime.now(timezone.utc)


class Document(Base):
    """Documento importado a la biblioteca."""

    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # uuid4 hex
    title: Mapped[str] = mapped_column(String(512))
    original_name: Mapped[str] = mapped_column(String(512))
    format: Mapped[str] = mapped_column(String(16))  # "pdf" | "markdown"
    author: Mapped[str | None] = mapped_column(String(512))
    language: Mapped[str | None] = mapped_column(String(8))
    # Categoría simple en Fase 2; se migrará a FK Subject en la Fase 7
    subject: Mapped[str | None] = mapped_column(String(256), index=True)
    # Ruta relativa a data_dir (portable si se mueve PKAI_DATA_DIR)
    original_path: Mapped[str] = mapped_column(String(1024))
    sha256: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    size_bytes: Mapped[int] = mapped_column(Integer)
    page_count: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    error_message: Mapped[str | None] = mapped_column(Text)
    # Indexación (Fase 3): modelo y configuración usados para indexarlo
    embedding_model: Mapped[str | None] = mapped_column(String(128))
    indexing_config: Mapped[str | None] = mapped_column(String(512))

    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    file_modified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    chunks: Mapped[list["Chunk"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )
    jobs: Mapped[list["IngestionJob"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )


class Chunk(Base):
    """Fragmento estructural de un documento (fuente de verdad en SQLite).

    Qdrant guarda el vector (Fase 3); el texto, las páginas y la ruta de
    encabezados permanecen aquí para administración y citas verificables.
    """

    __tablename__ = "chunks"
    __table_args__ = (Index("ix_chunks_document_seq", "document_id", "seq"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    document_id: Mapped[str] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    seq: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    content_type: Mapped[str] = mapped_column(String(16), default="text")  # text|table|code
    token_count: Mapped[int] = mapped_column(Integer)
    page_start: Mapped[int | None] = mapped_column(Integer)
    page_end: Mapped[int | None] = mapped_column(Integer)
    chapter: Mapped[str | None] = mapped_column(String(512))
    section: Mapped[str | None] = mapped_column(String(512))
    heading_path: Mapped[str | None] = mapped_column(String(1024))
    qdrant_point_id: Mapped[str | None] = mapped_column(String(64), index=True)
    indexed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    embedding_model: Mapped[str | None] = mapped_column(String(128))

    document: Mapped[Document] = relationship(back_populates="chunks")


from app.models.ingestion import IngestionJob  # noqa: E402,F401  (necesario para relationships)
