"""Worker de ingesta: cola persistente en SQLite sin servicios externos (§18).

- ThreadPoolExecutor con ``PKAI_INGESTION_WORKERS`` workers (por defecto 1).
- Recuperación al arrancar: trabajos "running" interrumpidos vuelven a "queued".
- Nunca dos procesos concurrentes del mismo documento (cola por documento).
- Cancelación segura entre etapas; reintento manual desde la API.
- Al parar: los trabajos en cola quedan en SQLite y se retoman al reiniciar.
"""

from __future__ import annotations

import logging
import threading
from collections import deque
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.db.base import session_scope
from app.ingestion.service import process_job
from app.models import IngestionJob, utcnow

logger = logging.getLogger(__name__)


class IngestionWorker:
    """Ejecutor en segundo plano de la cola de trabajos de ingesta."""

    def __init__(self, settings: Settings, session_factory: sessionmaker[Session]) -> None:
        self._settings = settings
        self._session_factory = session_factory
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self._inflight_documents: set[str] = set()
        # trabajos aplazados porque su documento ya está en proceso
        self._deferred: dict[str, deque[str]] = {}

    # --- ciclo de vida -------------------------------------------------

    def recover_and_start(self) -> list[str]:
        """Recupera trabajos pendientes tras un reinicio y arranca su procesado.

        Devuelve los ids de trabajo recuperados (útil para logs y pruebas).
        Los "running" interrumpidos vuelven a "queued" (§18: recuperación).
        """
        recovered: list[str] = []
        with session_scope(self._session_factory) as session:
            jobs = session.execute(
                select(IngestionJob).where(IngestionJob.status.in_(("queued", "running")))
            ).scalars().all()
            for job in jobs:
                if job.status == "running":
                    job.status = "queued"
                    job.detail = "Recuperado tras reinicio: el proceso anterior se interrumpió."
                recovered.append(job.id)
        for job_id in recovered:
            self.enqueue(job_id)
        if recovered:
            logger.info("Worker: %d trabajo(s) recuperado(s) de la cola", len(recovered))
        return recovered

    def stop(self) -> None:
        """Solicita la parada; los trabajos en cola quedan en SQLite."""
        self._stop_event.set()

    def shutdown(self) -> None:
        """Parada completa (usada al cerrar la aplicación)."""
        self.stop()
        self._executor.shutdown(wait=False, cancel_futures=True)

    # --- cola -----------------------------------------------------------

    @property
    def _executor(self) -> ThreadPoolExecutor:
        # creado perezosamente para que las pruebas sin lifespan no levanten hilos
        if not hasattr(self, "_executor_instance"):
            self._executor_instance = ThreadPoolExecutor(
                max_workers=self._settings.ingestion_workers,
                thread_name_prefix="pkai-ingest",
            )
        return self._executor_instance

    def enqueue(self, job_id: str, document_id: str | None = None) -> None:
        """Encola un trabajo; si su documento está en proceso, lo aplaza."""
        if document_id is None:
            with session_scope(self._session_factory) as session:
                job = session.get(IngestionJob, job_id)
                document_id = job.document_id if job else None
        if document_id is None:
            logger.warning("Trabajo %s sin documento asociado; se ignora", job_id)
            return
        with self._lock:
            if self._stop_event.is_set():
                return  # queda en SQLite; se recupera al reiniciar
            if document_id in self._inflight_documents:
                self._deferred.setdefault(document_id, deque()).append(job_id)
                return
            self._inflight_documents.add(document_id)
        self._executor.submit(self._run, job_id, document_id)

    # --- ejecución -------------------------------------------------------

    def _finish_document(self, document_id: str) -> None:
        """Libera el documento y relanza los trabajos aplazados que le esperan."""
        with self._lock:
            self._inflight_documents.discard(document_id)
            deferred = self._deferred.pop(document_id, None)
        if deferred:
            for job_id in deferred:
                self.enqueue(job_id, document_id)

    def _run(self, job_id: str, document_id: str) -> None:
        try:
            if self._stop_event.is_set():
                return
            self._mark_running(job_id)
            try:
                with session_scope(self._session_factory) as session:
                    process_job(session, self._settings, job_id)
            except Exception:
                logger.exception("Trabajo %s falló de forma inesperada", job_id)
                self._mark_error(job_id, "Error inesperado del worker; consulta el log del servidor.")
        finally:
            self._finish_document(document_id)

    def _mark_running(self, job_id: str) -> None:
        with session_scope(self._session_factory) as session:
            job = session.get(IngestionJob, job_id)
            if job is None or job.status != "queued":
                return
            job.status = "running"
            job.started_at = utcnow()
            job.attempts = (job.attempts or 0) + 1

    def _mark_error(self, job_id: str, message: str) -> None:
        with session_scope(self._session_factory) as session:
            job = session.get(IngestionJob, job_id)
            if job is None or job.status == "completed":
                return
            job.status = "error"
            job.error_message = message
            job.finished_at = utcnow()
            document = job.document
            if document is not None:
                document.status = "error"
                document.error_message = message
