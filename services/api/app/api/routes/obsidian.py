"""Endpoints de Obsidian (Fase 5, §16): estado, configuración, sync y notas.

La integración es de solo lectura sobre la bóveda salvo en la carpeta de
borradores (``POST /notes``), donde la IA escribe notas nuevas con nombre
colisionable sin sobrescribir nunca una nota existente (§11). Las rutas se
validan anti path traversal (§19) y ``delete_document`` jamás borra archivos
fuera de ``data/documents``, así que la bóveda está protegida.
"""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import func, select

from app.models import Document, ObsidianNote, ObsidianVault
from app.obsidian.service import (
    ObsidianSync,
    VaultError,
    get_vault,
    obsidian_url,
    read_note_content,
    resolve_vault_path,
    write_draft,
)
from app.schemas.documents import DocumentOut
from app.schemas.obsidian import (
    DraftCreateRequest,
    DraftCreated,
    ObsidianNoteDetail,
    ObsidianNoteOut,
    SyncResult,
    VaultConfigureRequest,
    VaultStatus,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/obsidian", tags=["obsidian"])


def _link_keys(notes: list[ObsidianNote]) -> set[str]:
    """Claves de resolución de wikilinks entre las notas conocidas."""
    keys: set[str] = set()
    for note in notes:
        stem = note.rel_path.rsplit("/", 1)[-1]
        if stem.endswith(".md"):
            stem = stem[: -len(".md")]
        keys.add(stem.lower())
        keys.add(note.rel_path[: -len(".md")].lower())
        if note.title:
            keys.add(note.title.strip().lower())
    return keys


def _broken_for(note: ObsidianNote, keys: set[str]) -> list[str]:
    return [link for link in (note.links or []) if link.strip().lower() not in keys]


def _build_status(session, vault: ObsidianVault | None) -> VaultStatus:
    if vault is None:
        return VaultStatus(configured=False)
    counts: dict[str, int] = {}
    rows = session.execute(
        select(Document.status, func.count())
        .join(ObsidianNote, ObsidianNote.document_id == Document.id)
        .group_by(Document.status)
    ).all()
    counts = {status: int(count) for status, count in rows}
    drafts_path = Path(vault.path) / vault.drafts_dir
    return VaultStatus(
        configured=True,
        path=vault.path,
        name=vault.name,
        drafts_dir=vault.drafts_dir,
        include_dirs=list(vault.include_dirs or []),
        exclude_dirs=list(vault.exclude_dirs or []),
        auto_sync=bool(vault.auto_sync),
        drafts_dir_exists=drafts_path.is_dir(),
        last_sync_at=vault.last_sync_at.isoformat() if vault.last_sync_at else None,
        last_sync_summary=vault.last_sync_summary,
        note_counts=counts,
    )


@router.get(
    "/status",
    response_model=VaultStatus,
    summary="Estado de la bóveda configurada (o configured=false)",
)
def obsidian_status(request: Request) -> VaultStatus:
    session = request.app.state.session_factory()
    try:
        return _build_status(session, get_vault(session))
    finally:
        session.close()


@router.post(
    "/configure",
    response_model=VaultStatus,
    summary="Configura (o reconfigura) la bóveda: valida la ruta y crea la carpeta de borradores",
)
def obsidian_configure(request: Request, body: VaultConfigureRequest) -> VaultStatus:
    settings = request.app.state.settings
    try:
        vault_path = resolve_vault_path(body.path)
    except VaultError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    drafts = body.drafts_dir.strip("/")
    if not drafts or Path(drafts).is_absolute() or ".." in Path(drafts).parts:
        raise HTTPException(
            status_code=400, detail="La carpeta de borradores debe ser relativa a la bóveda."
        )

    (vault_path / drafts).mkdir(parents=True, exist_ok=True)

    session = request.app.state.session_factory()
    try:
        vault = get_vault(session)
        if vault is None:
            vault = ObsidianVault()
            session.add(vault)
        vault.path = str(vault_path)
        vault.name = vault_path.name
        vault.drafts_dir = drafts
        vault.include_dirs = [d.strip("/") for d in body.include_dirs if d.strip()]
        vault.exclude_dirs = [d.strip("/") for d in body.exclude_dirs if d.strip()]
        vault.auto_sync = body.auto_sync
        vault.last_sync_summary = None
        session.commit()
        session.refresh(vault)
        return _build_status(session, vault)
    finally:
        session.close()


@router.post(
    "/sync",
    response_model=SyncResult,
    summary="Sincroniza la bóveda con la biblioteca (altas, cambios y bajas)",
)
def obsidian_sync(request: Request) -> SyncResult:
    sync = ObsidianSync(
        request.app.state.session_factory,
        request.app.state.settings,
        on_job_queued=request.app.state.worker.enqueue,
    )
    try:
        outcome = sync.sync()
    except VaultError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return SyncResult(**outcome.as_dict())


@router.get(
    "/notes",
    response_model=list[ObsidianNoteOut],
    summary="Notas de la bóveda con etiquetas, enlaces y detección de enlaces rotos",
)
def list_notes(request: Request, limit: int = 500, offset: int = 0) -> list[ObsidianNoteOut]:
    limit = max(1, min(limit, 1000))
    session = request.app.state.session_factory()
    try:
        notes = session.execute(
            select(ObsidianNote)
            .order_by(ObsidianNote.rel_path)
            .offset(offset)
            .limit(limit)
        ).scalars().all()
        keys = _link_keys(notes)
        result: list[ObsidianNoteOut] = []
        for note in notes:
            document = session.get(Document, note.document_id)
            if document is None:  # pragma: no cover - integridad garantizada por FK
                continue
            result.append(
                ObsidianNoteOut(
                    document_id=note.document_id,
                    rel_path=note.rel_path,
                    title=note.title,
                    tags=list(note.tags or []),
                    links=list(note.links or []),
                    headings=list(note.headings or []),
                    broken_links=_broken_for(note, keys),
                    document=DocumentOut.model_validate(document),
                )
            )
        return result
    finally:
        session.close()


@router.get(
    "/notes/{document_id}",
    response_model=ObsidianNoteDetail,
    summary="Contenido completo de la nota, URI obsidian:// y enlaces rotos",
)
def note_detail(request: Request, document_id: str) -> ObsidianNoteDetail:
    session = request.app.state.session_factory()
    try:
        note = session.execute(
            select(ObsidianNote).where(ObsidianNote.document_id == document_id)
        ).scalar_one_or_none()
        if note is None:
            raise HTTPException(status_code=404, detail="La nota no existe en la bóveda configurada.")
        document = session.get(Document, note.document_id)
        if document is None:  # pragma: no cover
            raise HTTPException(status_code=404, detail="La nota no existe.")
        vault = get_vault(session)
        if vault is None:  # pragma: no cover - sin bóveda no hay notas
            raise HTTPException(status_code=404, detail="No hay bóveda configurada.")
        try:
            content = read_note_content(Path(vault.path), note.rel_path)
        except VaultError as exc:
            raise HTTPException(status_code=410, detail=str(exc)) from exc
        # los enlaces se resuelven contra todas las notas conocidas de la bóveda
        all_notes = session.execute(select(ObsidianNote)).scalars().all()
        keys = _link_keys(all_notes)
        return ObsidianNoteDetail(
            document_id=note.document_id,
            rel_path=note.rel_path,
            title=note.title,
            tags=list(note.tags or []),
            links=list(note.links or []),
            headings=list(note.headings or []),
            broken_links=_broken_for(note, keys),
            document=DocumentOut.model_validate(document),
            content=content,
            obsidian_url=obsidian_url(vault, note.rel_path),
        )
    finally:
        session.close()


@router.post(
    "/notes",
    response_model=DraftCreated,
    summary="Crea un borrador de IA en la carpeta de borradores (sin sobrescribir notas)",
)
def create_draft(request: Request, body: DraftCreateRequest) -> DraftCreated:
    session = request.app.state.session_factory()
    try:
        vault = get_vault(session)
        if vault is None:
            raise HTTPException(
                status_code=400,
                detail="Configura primero la bóveda en la página Wiki y conocimientos.",
            )
        try:
            draft = write_draft(vault, Path(vault.path), body.title, body.content)
        except OSError as exc:
            raise HTTPException(
                status_code=500, detail=f"No se pudo escribir el borrador: {type(exc).__name__}"
            ) from exc
        logger.info("Borrador de IA creado: %s", draft["rel_path"])
        return DraftCreated(**draft)
    finally:
        session.close()
