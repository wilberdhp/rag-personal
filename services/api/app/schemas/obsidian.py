"""Esquemas de la integración con Obsidian (Fase 5, §16)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.documents import DocumentOut


class VaultStatus(BaseModel):
    """Estado de la bóveda para la página Wiki (nada inventado)."""

    configured: bool
    path: str | None = None
    name: str | None = None
    drafts_dir: str | None = None
    include_dirs: list[str] = []
    exclude_dirs: list[str] = []
    auto_sync: bool = False
    drafts_dir_exists: bool = False
    last_sync_at: str | None = None
    last_sync_summary: dict | None = None
    note_counts: dict[str, int] = {}  # por estado: pending/processed/indexed


class VaultConfigureRequest(BaseModel):
    """Cuerpo de ``POST /obsidian/configure`` (la ruta debe existir)."""

    path: str = Field(min_length=1, max_length=1024)
    include_dirs: list[str] = []
    exclude_dirs: list[str] = [".obsidian", "attachments"]
    drafts_dir: str = Field(default="04-Notas-IA", max_length=512)
    auto_sync: bool = False


class SyncResult(BaseModel):
    """Resumen real de la sincronización ejecutada."""

    added: list[str]
    updated: list[str]
    removed: list[str]
    skipped_duplicates: list[str]
    unchanged: int
    jobs_queued: int
    notes_total: int
    synced_at: str


class ObsidianNoteOut(BaseModel):
    """Nota de la bóveda enriquecida con sus metadatos (wiki)."""

    model_config = ConfigDict(from_attributes=True)

    document_id: str
    rel_path: str
    title: str | None
    tags: list[str]
    links: list[str]
    headings: list[str]
    broken_links: list[str] = []
    document: DocumentOut


class ObsidianNoteDetail(ObsidianNoteOut):
    """Nota completa: contenido real del archivo y URI obsidian://."""

    content: str
    obsidian_url: str
    broken_links: list[str]


class DraftCreateRequest(BaseModel):
    """Cuerpo de ``POST /obsidian/notes``: borrador de IA (nunca sobrescribe)."""

    title: str = Field(min_length=1, max_length=200)
    content: str = Field(default="", max_length=100_000)


class DraftCreated(BaseModel):
    """Resultado de la creación del borrador."""

    title: str
    filename: str
    rel_path: str
    obsidian_url: str
    path: str
