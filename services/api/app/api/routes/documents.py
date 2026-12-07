"""Endpoints de la biblioteca documental (Fase 2, §16).

Escrituras (importar, reindexar, eliminar) usan sesión con commit explícito
antes de encolar trabajo en el worker; lecturas usan la sesión por petición.
"""

from __future__ import annotations

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import DbSession, SessionFactoryDep, SettingsDep, WorkerDep
from app.db.base import session_scope
from app.ingestion.service import (
    DocumentBusyError,
    InvalidFileError,
    create_reindex_job,
    delete_document,
)
from app.ingestion.upload import import_one
from app.models import Chunk, Document
from app.schemas.documents import (
    ChunkOut,
    DeleteResult,
    DocumentDetail,
    DocumentOut,
    ImportResult,
    PaginatedChunks,
    PaginatedDocuments,
)
from app.schemas.ingestion import JobOut

router = APIRouter(prefix="/documents", tags=["documents"])


def _document_out(document: Document, counts: dict[str, int]) -> DocumentOut:
    out = DocumentOut.model_validate(document)
    out.chunks_count = counts.get(document.id, 0)
    return out


def _chunk_counts(session) -> dict[str, int]:
    rows = session.execute(
        select(Chunk.document_id, func.count(Chunk.id)).group_by(Chunk.document_id)
    ).all()
    return {document_id: int(count) for document_id, count in rows}


@router.post(
    "",
    response_model=ImportResult,
    status_code=201,
    summary="Importa un documento (PDF o Markdown) y encola su procesamiento",
)
async def create_document(
    settings: SettingsDep,
    session_factory: SessionFactoryDep,
    worker: WorkerDep,
    file: UploadFile = File(...),
    subject: str | None = Form(None),
) -> ImportResult:
    outcome = import_one(
        settings,
        session_factory,
        worker,
        filename=file.filename or "",
        fileobj=file.file,
        subject=subject,
    )
    if outcome.status == "duplicate":
        raise HTTPException(
            status_code=409,
            detail={
                "status": "duplicate",
                "message": outcome.message,
                "existing_document_id": outcome.existing_document_id,
            },
        )
    if outcome.status == "error":
        raise HTTPException(status_code=400, detail=outcome.message)
    return ImportResult(
        status="created",
        message=outcome.message,
        document=DocumentOut.model_validate(outcome.document),
        job=JobOut.model_validate(outcome.job),
    )


@router.get(
    "",
    response_model=PaginatedDocuments,
    summary="Lista documentos con filtros (estado, formato, categoría, texto)",
)
def list_documents(
    db: DbSession,
    status: str | None = Query(None),
    format: str | None = Query(None),
    subject: str | None = Query(None),
    q: str | None = Query(None, description="Búsqueda en título o nombre original"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> PaginatedDocuments:
    stmt = select(Document)
    if status:
        stmt = stmt.where(Document.status == status)
    if format:
        stmt = stmt.where(Document.format == format)
    if subject:
        stmt = stmt.where(Document.subject == subject)
    if q:
        pattern = f"%{q}%"
        stmt = stmt.where(
            Document.title.like(pattern) | Document.original_name.like(pattern)
        )
    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    documents = db.execute(
        stmt.order_by(Document.imported_at.desc()).offset(offset).limit(limit)
    ).scalars().all()
    counts = _chunk_counts(db)
    return PaginatedDocuments(
        items=[_document_out(document, counts) for document in documents],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{document_id}", response_model=DocumentDetail, summary="Detalle de un documento")
def get_document(db: DbSession, document_id: str) -> DocumentDetail:
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="El documento no existe.")
    out = DocumentDetail.model_validate(document)
    counts = _chunk_counts(db)
    out.chunks_count = counts.get(document.id, 0)
    out.total_tokens = int(
        db.execute(
            select(func.coalesce(func.sum(Chunk.token_count), 0)).where(
                Chunk.document_id == document.id
            )
        ).scalar_one()
    )
    return out


@router.get(
    "/{document_id}/chunks",
    response_model=PaginatedChunks,
    summary="Fragmentos del documento con su ubicación estructural",
)
def list_document_chunks(
    db: DbSession,
    document_id: str,
    limit: int = Query(20, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> PaginatedChunks:
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="El documento no existe.")
    base = select(Chunk).where(Chunk.document_id == document_id)
    total = int(db.execute(select(func.count()).select_from(base.subquery())).scalar_one())
    chunks = db.execute(base.order_by(Chunk.seq).offset(offset).limit(limit)).scalars().all()
    return PaginatedChunks(
        items=[ChunkOut.model_validate(chunk) for chunk in chunks],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.delete(
    "/{document_id}",
    response_model=DeleteResult,
    summary="Elimina el documento de la biblioteca (el original se conserva por defecto)",
)
def remove_document(
    settings: SettingsDep,
    session_factory: SessionFactoryDep,
    document_id: str,
    purge_file: bool = Query(False, description="Borrar también el archivo original"),
) -> DeleteResult:
    with session_scope(session_factory) as session:
        result = delete_document(session, settings, document_id, purge_file=purge_file)
    message = (
        "Documento eliminado de la biblioteca y archivo original borrado."
        if result["file_deleted"]
        else "Documento eliminado de la biblioteca. El archivo original se conserva en data/documents."
    )
    return DeleteResult(message=message, **result)


@router.post(
    "/{document_id}/reindex",
    response_model=JobOut,
    status_code=202,
    summary="Vuelve a procesar el documento (detecta modificaciones por hash)",
)
def reindex_document(
    settings: SettingsDep,
    session_factory: SessionFactoryDep,
    worker: WorkerDep,
    document_id: str,
) -> JobOut:
    try:
        with session_scope(session_factory) as session:
            job = create_reindex_job(session, settings, document_id)
            payload = JobOut.model_validate(job)
            document_id = job.document_id
    except DocumentBusyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except InvalidFileError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except IntegrityError as exc:
        raise HTTPException(
            status_code=409,
            detail="El contenido reprocesado coincide con otro documento de la biblioteca.",
        ) from exc
    worker.enqueue(payload.id, document_id)
    return payload
