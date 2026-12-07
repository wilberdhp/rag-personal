"""Sincronización de la bóveda y borradores de IA (Fase 5, §11).

``ObsidianSync`` compara el escaneo actual de la bóveda con la biblioteca:

1. Nota nueva → ``Document`` (format ``markdown``, ruta absoluta de la bóveda)
   + ``ObsidianNote`` con sus metadatos + trabajo de ingesta en cola.
2. Nota modificada (SHA-256 distinto) → se actualizan sus metadatos, se
   reencola el reprocesado (el worker re-chunka y re-indexa; ``process_job``
   borra los fragmentos previos, así que no hay duplicados).
3. Nota eliminada de la bóveda → se elimina de la biblioteca (fragmentos y
   puntos de Qdrant incluidos; jamás se borra el archivo fuera de ``data/``).
4. Nota cuyo contenido coincide con un documento ya existente que no es ella
   misma → se omite (evita duplicados, §11.10).

Los borradores de la IA se escriben únicamente en la carpeta de borradores
configurada, con nombre colisionable sufijado: la IA nunca sobrescribe una
nota existente (§11 "integración bidireccional controlada").
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.models import Document, IngestionJob, ObsidianNote, ObsidianVault, utcnow
from app.obsidian.scanner import ScannedNote, file_modified_at, scan_vault

logger = logging.getLogger(__name__)

_SLUG_RE = re.compile(r"[^\wáéíóúüñ]+", re.UNICODE)


class VaultError(Exception):
    """Configuración de bóveda inválida o inaccesible."""


@dataclass
class SyncOutcome:
    """Resumen de una sincronización (se guarda en ``last_sync_summary``)."""

    added: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    skipped_duplicates: list[str] = field(default_factory=list)
    unchanged: int = 0
    jobs_queued: int = 0
    notes_total: int = 0
    synced_at: str = ""
    job_ids: list[str] = field(default_factory=list)  # interno: avisos post-commit

    def as_dict(self) -> dict:
        return {
            "added": self.added,
            "updated": self.updated,
            "removed": self.removed,
            "skipped_duplicates": self.skipped_duplicates,
            "unchanged": self.unchanged,
            "jobs_queued": self.jobs_queued,
            "notes_total": self.notes_total,
            "synced_at": self.synced_at,
        }


def get_vault(session: Session) -> ObsidianVault | None:
    """Bóveda configurada (fila única) o ``None``."""
    return session.execute(select(ObsidianVault).limit(1)).scalar_one_or_none()


def resolve_vault_path(raw: str) -> Path:
    """Valida la ruta de bóveda proporcionada por el usuario (§19)."""
    path = Path(raw).expanduser().resolve()
    if not path.exists() or not path.is_dir():
        raise VaultError(f"La ruta de la bóveda no existe o no es un directorio: {raw}")
    return path


def obsidian_url(vault: ObsidianVault, rel_path: str) -> str:
    """URI oficial ``obsidian://open`` para abrir la nota en el editor (§11)."""
    file_arg = quote(rel_path[: -len(".md")] if rel_path.endswith(".md") else rel_path, safe="/")
    return f"obsidian://open?vault={quote(vault.name)}&file={file_arg}"


def read_note_content(vault_path: Path, rel_path: str) -> str:
    """Lee el contenido de una nota garantizando que está dentro de la bóveda."""
    candidate = (vault_path / rel_path).resolve()
    if not candidate.is_relative_to(vault_path.resolve()):
        raise VaultError("La nota no pertenece a la bóveda configurada.")
    if not candidate.exists():
        raise VaultError("La nota ya no existe en la bóveda.")
    return candidate.read_text(encoding="utf-8", errors="replace")


def write_draft(vault: ObsidianVault, vault_path: Path, title: str, content: str) -> dict:
    """Escribe un borrador de IA en la carpeta de borradores (sin sobrescribir).

    Devuelve ruta relativa, nombre de archivo y URI ``obsidian://`` del borrador.
    """
    clean_title = title.strip() or "Borrador IA"
    slug = _SLUG_RE.sub("-", clean_title)[:60].strip("-") or "borrador"
    drafts = vault_path / vault.drafts_dir
    drafts.mkdir(parents=True, exist_ok=True)

    candidate = drafts / f"{slug}.md"
    suffix = 1
    while candidate.exists():  # la IA no sobrescribe notas existentes (§11)
        suffix += 1
        candidate = drafts / f"{slug}-{suffix}.md"

    created = datetime.now().strftime("%Y-%m-%d %H:%M")
    frontmatter = "---\n"
    frontmatter += f'title: "{clean_title}"\n'
    frontmatter += f'created: "{created}"\n'
    frontmatter += "tags:\n  - ia/borrador\n"
    frontmatter += "source: ia\n---\n\n"
    body = content.strip() or "_(borrador vacío)_"
    candidate.write_text(frontmatter + body + "\n", encoding="utf-8")

    rel = candidate.relative_to(vault_path).as_posix()
    return {
        "title": clean_title,
        "filename": candidate.name,
        "rel_path": rel,
        "obsidian_url": obsidian_url(vault, rel),
        "path": str(candidate),
    }


class ObsidianSync:
    """Sincronización incremental bóveda ↔ biblioteca (usa la cola de trabajos).

    ``on_job_queued`` despierta al worker de ingesta por cada trabajo creado
    (la cola es dirigida por eventos; sin el aviso, los trabajos esperarían al
    siguiente reinicio). Si es ``None``, los trabajos quedan en SQLite y se
    recuperan al arrancar — comportamiento válido para pruebas.
    """

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        settings: Settings,
        on_job_queued: Callable[[str], None] | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._on_job_queued = on_job_queued

    def _previous_state(self, session: Session, vault_id: str) -> dict[str, tuple[float, int, str]]:
        """(mtime, size, sha) por nota conocida, para reescanear barato."""
        previous: dict[str, tuple[float, int, str]] = {}
        rows = session.execute(
            select(ObsidianNote, Document)
            .join(Document, Document.id == ObsidianNote.document_id)
        ).all()
        for note_row, document in rows:
            path = Path(document.original_path)
            if path.exists():
                previous[note_row.rel_path] = (
                    path.stat().st_mtime,
                    document.size_bytes,
                    document.sha256,
                )
        return previous

    def sync(self, *, enqueue: bool = True) -> SyncOutcome:
        """Ejecuta la sincronización completa y actualiza el resumen de la bóveda."""
        outcome = SyncOutcome()
        session = self._session_factory()
        try:
            vault = get_vault(session)
            if vault is None:
                raise VaultError("No hay ninguna bóveda configurada.")
            vault_path = Path(vault.path).expanduser().resolve()
            if not vault_path.is_dir():
                raise VaultError(f"La bóveda configurada ya no existe: {vault.path}")

            previous = self._previous_state(session, vault.id)
            notes = scan_vault(
                vault_path,
                include_dirs=list(vault.include_dirs or []),
                exclude_dirs=list(vault.exclude_dirs or []),
                previous=previous,
            )

            known_by_rel = {
                row.rel_path: row
                for row in session.execute(select(ObsidianNote)).scalars().all()
            }
            # hashes de documentos NO nacidos de la bóveda (para no duplicar contenido)
            external_shas = set(
                session.execute(
                    select(Document.sha256).where(
                        Document.id.notin_(
                            select(ObsidianNote.document_id).scalar_subquery()
                        )
                    )
                ).scalars().all()
            )

            seen_rel_paths: set[str] = set()
            for note in notes:
                seen_rel_paths.add(note.rel_path)
                existing = known_by_rel.get(note.rel_path)
                document = session.get(Document, existing.document_id) if existing else None
                if document is not None and document.sha256 == note.sha256:
                    # sin cambios: solo refresca metadatos enriquecidos si faltan
                    outcome.unchanged += 1
                    continue
                if existing is None and note.sha256 in external_shas:
                    outcome.skipped_duplicates.append(note.rel_path)
                    continue
                if document is None:
                    document = Document(
                        id=uuid.uuid4().hex,
                        title=note.title,
                        original_name=note.abs_path.name,
                        format="markdown",
                        author=self._frontmatter_str(note, ("author", "autor")),
                        language=self._frontmatter_str(note, ("language", "lang", "idioma")),
                        subject=self._frontmatter_str(note, ("subject", "asignatura")),
                        original_path=str(note.abs_path),
                        sha256=note.sha256,
                        size_bytes=note.size,
                        status="pending",
                        imported_at=utcnow(),
                        file_modified_at=file_modified_at(note),
                    )
                    session.add(document)
                    session.flush()
                    existing = ObsidianNote(document_id=document.id)
                    outcome.added.append(note.rel_path)
                else:
                    document.title = note.title
                    document.sha256 = note.sha256
                    document.size_bytes = note.size
                    document.file_modified_at = file_modified_at(note)
                    document.status = "pending"
                    document.processed_at = None
                    outcome.updated.append(note.rel_path)

                existing.rel_path = note.rel_path
                existing.title = note.title
                existing.tags = note.tags
                existing.links = note.links
                existing.headings = note.headings
                existing.frontmatter = self._jsonable_frontmatter(note)
                existing.synced_at = utcnow()
                session.add(existing)

                if enqueue:
                    job = IngestionJob(
                        id=uuid.uuid4().hex,
                        document=document,
                        job_type="import" if document in session.new else "reindex",
                        status="queued",
                        detail="Nota sincronizada desde la bóveda Obsidian",
                    )
                    session.add(job)
                    outcome.jobs_queued += 1
                    outcome.job_ids.append(job.id)

            # notas eliminadas de la bóveda → fuera de la biblioteca (y de Qdrant)
            for rel_path, note_row in known_by_rel.items():
                if rel_path not in seen_rel_paths:
                    from app.ingestion.service import delete_document  # evita ciclo de imports

                    delete_document(session, self._settings, note_row.document_id)
                    outcome.removed.append(rel_path)

            vault.last_sync_at = utcnow()
            outcome.notes_total = len(notes)
            outcome.synced_at = utcnow().isoformat()
            vault.last_sync_summary = outcome.as_dict()
            session.commit()
            # avisos al worker SOLO tras el commit: la cola es dirigida por
            # eventos y el worker debe poder leer las filas ya confirmadas
            if self._on_job_queued is not None:
                for job_id in outcome.job_ids:
                    try:
                        self._on_job_queued(job_id)
                    except Exception:  # pragma: no cover - el job queda en SQLite
                        logger.warning("No se pudo avisar al worker del trabajo %s", job_id)
            if outcome.added or outcome.updated or outcome.removed:
                logger.info(
                    "Bóveda sincronizada: +%d / ~%d / -%d notas",
                    len(outcome.added), len(outcome.updated), len(outcome.removed),
                )
            return outcome
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    @staticmethod
    def _frontmatter_str(note: ScannedNote, keys: tuple[str, ...]) -> str | None:
        for key in keys:
            value = note.frontmatter.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return None

    @staticmethod
    def _jsonable_frontmatter(note: ScannedNote) -> dict:
        clean: dict = {}
        for key, value in note.frontmatter.items():
            if isinstance(value, (str, int, float, bool)) or value is None:
                clean[key] = value
            elif isinstance(value, (list, tuple)):
                clean[key] = [str(item) for item in value]
            elif isinstance(value, dict):
                clean[key] = {str(k): str(v) for k, v in value.items()}
        return clean
