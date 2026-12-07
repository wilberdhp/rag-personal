"""Modelos de la integración con Obsidian (Fase 5, secciones 11/17).

``ObsidianVault`` guarda la configuración de la bóveda (una sola fila: la app
es de un solo propietario) y ``ObsidianNote`` los metadatos enriquecidos de
cada nota (frontmatter, etiquetas, enlaces internos) ligados a un ``Document``
de la biblioteca. Los archivos permanecen en la bóveda: nunca se copian ni se
modifican (la IA solo escribe borradores en su carpeta propia).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base
from app.models.document import utcnow


def new_vault_id() -> str:
    return uuid.uuid4().hex


class ObsidianVault(Base):
    """Bóveda configurada (fila única) con sus reglas de sincronización."""

    __tablename__ = "obsidian_vault"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_vault_id)
    path: Mapped[str] = mapped_column(String(1024))  # ruta absoluta de la bóveda
    name: Mapped[str] = mapped_column(String(256))  # nombre (basename) para obsidian://
    drafts_dir: Mapped[str] = mapped_column(String(512), default="04-Notas-IA")
    include_dirs: Mapped[list] = mapped_column(JSON, default=list)  # vacío = toda la bóveda
    exclude_dirs: Mapped[list] = mapped_column(JSON, default=list)
    auto_sync: Mapped[bool] = mapped_column(Boolean, default=False)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_sync_summary: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ObsidianNote(Base):
    """Metadatos de una nota de la bóveda asociada a un Document (1:1)."""

    __tablename__ = "obsidian_notes"
    __table_args__ = (UniqueConstraint("document_id", name="uq_obsidian_note_document"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_vault_id)
    document_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    rel_path: Mapped[str] = mapped_column(String(1024), index=True)  # ruta relativa en la bóveda
    title: Mapped[str | None] = mapped_column(String(512), nullable=True)
    tags: Mapped[list] = mapped_column(JSON, default=list)
    links: Mapped[list] = mapped_column(JSON, default=list)  # destinos [[...]] sin resolver
    headings: Mapped[list] = mapped_column(JSON, default=list)
    frontmatter: Mapped[dict] = mapped_column(JSON, default=dict)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    document: Mapped["Document"] = relationship()  # noqa: F821
