"""Endpoints de la cola de importación (Fase 2, §16 + cancelación de §18)."""

from __future__ import annotations

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from sqlalchemy import func, select

from app.api.deps import DbSession, SessionFactoryDep, SettingsDep, WorkerDep
from app.db.base import session_scope
from app.ingestion.service import (
    InvalidFileError,
    JobStateError,
    retry_job,
    request_cancel,
)
from app.ingestion.upload import import_one
from app.models import IngestionJob
from app.schemas.documents import DocumentOut, ImportResponse, ImportResult
from app.schemas.ingestion import JobOut, PaginatedJobs

router = APIRouter(prefix="/ingestion", tags=["ingestion"])


@router.post(
    "",
    response_model=ImportResponse,
    summary="Importa uno o varios archivos (PDF/Markdown) en lote",
)
async def create_ingestion(
    settings: SettingsDep,
    session_factory: SessionFactoryDep,
    worker: WorkerDep,
    files: list[UploadFile] = File(...),
    subject: str | None = Form(None),
) -> ImportResponse:
    """Importación en lote: resultado por archivo sin abortar el resto."""
    if not files:
        raise HTTPException(status_code=400, detail="No se ha recibido ningún archivo.")
    results: list[ImportResult] = []
    for upload in files:
        outcome = import_one(
            settings,
            session_factory,
            worker,
            filename=upload.filename or "",
            fileobj=upload.file,
            subject=subject,
        )
        if outcome.status == "created":
            results.append(
                ImportResult(
                    status="created",
                    message=outcome.message,
                    document=DocumentOut.model_validate(outcome.document),
                    job=JobOut.model_validate(outcome.job),
                )
            )
        else:
            results.append(
                ImportResult(
                    status=outcome.status,
                    message=outcome.message,
                    existing_document_id=outcome.existing_document_id,
                )
            )
    return ImportResponse(results=results)


@router.get("/jobs", response_model=PaginatedJobs, summary="Lista trabajos de la cola")
def list_jobs(
    db: DbSession,
    status: str | None = Query(None),
    document_id: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> PaginatedJobs:
    stmt = select(IngestionJob)
    if status:
        stmt = stmt.where(IngestionJob.status == status)
    if document_id:
        stmt = stmt.where(IngestionJob.document_id == document_id)
    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    jobs = db.execute(
        stmt.order_by(IngestionJob.created_at.desc()).offset(offset).limit(limit)
    ).scalars().all()
    return PaginatedJobs(
        items=[JobOut.model_validate(job) for job in jobs],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/jobs/{job_id}", response_model=JobOut, summary="Detalle de un trabajo")
def get_job(db: DbSession, job_id: str) -> JobOut:
    job = db.get(IngestionJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="El trabajo no existe.")
    return JobOut.model_validate(job)


@router.post(
    "/jobs/{job_id}/retry",
    response_model=JobOut,
    status_code=202,
    summary="Reintenta un trabajo en error o cancelado",
)
def retry_job_endpoint(
    session_factory: SessionFactoryDep, worker: WorkerDep, job_id: str
) -> JobOut:
    try:
        with session_scope(session_factory) as session:
            job = retry_job(session, job_id)
            payload = JobOut.model_validate(job)
            document_id = job.document_id
    except JobStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except InvalidFileError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    worker.enqueue(payload.id, document_id)
    return payload


@router.post(
    "/jobs/{job_id}/cancel",
    response_model=JobOut,
    summary="Cancelación segura de un trabajo (ampliación documentada de §18)",
)
def cancel_job_endpoint(session_factory: SessionFactoryDep, job_id: str) -> JobOut:
    try:
        with session_scope(session_factory) as session:
            job = request_cancel(session, job_id)
            payload = JobOut.model_validate(job)
    except JobStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except InvalidFileError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return payload
