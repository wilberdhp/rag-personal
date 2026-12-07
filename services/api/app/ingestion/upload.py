"""Guardado temporal y flujo de importación compartido (Fase 2).

``import_one`` encapsula el flujo completo por archivo: validación y guardado
temporal con límite de tamaño, creación de Document+Job dentro de una sesión
confirmada y encolado en el worker. Lo usan ``POST /documents`` y
``POST /ingestion`` para no duplicar lógica.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Literal

from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.db.base import session_scope
from app.ingestion.service import (
    FORMAT_BY_SUFFIX,
    DuplicateDocumentError,
    FileTooLargeError,
    IngestionError,
    InvalidFileError,
    UnsupportedFormatError,
    import_file,
    sanitize_filename,
)
from app.ingestion.worker import IngestionWorker
from app.models import Document, IngestionJob

_READ_BLOCK = 1 << 20


@dataclass
class ImportOutcome:
    """Resultado por archivo, independiente de la capa HTTP."""

    status: Literal["created", "duplicate", "error"]
    message: str
    document: Document | None = field(default=None)
    job: IngestionJob | None = field(default=None)
    existing_document_id: str | None = field(default=None)


def save_upload_to_temp(settings: Settings, filename: str, fileobj: IO[bytes]) -> Path:
    """Guarda el archivo subido en data/temporary con validaciones estrictas.

    - Extensión permitida (anti path traversal: solo el basename).
    - Límite de tamaño comprobado al vuelo (no confía en cabeceras).
    - Rechaza archivos vacíos.
    """
    clean = sanitize_filename(filename)
    suffix = Path(clean).suffix.lower()
    if suffix not in FORMAT_BY_SUFFIX:
        raise UnsupportedFormatError(
            f"Formato no soportado en la Fase 2: «{suffix or 'sin extensión'}». "
            "Formatos admitidos: PDF y Markdown (.md, .markdown)."
        )

    max_bytes = settings.max_upload_mb * 1024 * 1024
    temp_dir = settings.data_dir / "temporary"
    temp_dir.mkdir(parents=True, exist_ok=True)
    temp = temp_dir / f"{uuid.uuid4().hex}{suffix}"

    size = 0
    try:
        with temp.open("wb") as out:
            while chunk := fileobj.read(_READ_BLOCK):
                size += len(chunk)
                if size > max_bytes:
                    raise FileTooLargeError(
                        f"El archivo supera el límite de {settings.max_upload_mb} MB "
                        "(configurable con PKAI_MAX_UPLOAD_MB)."
                    )
                out.write(chunk)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise

    if size == 0:
        temp.unlink(missing_ok=True)
        raise InvalidFileError("El archivo está vacío.")
    return temp


def import_one(
    settings: Settings,
    session_factory: sessionmaker[Session],
    worker: IngestionWorker,
    *,
    filename: str,
    fileobj: IO[bytes],
    subject: str | None = None,
) -> ImportOutcome:
    """Importa un archivo completo y encola su procesamiento."""
    temp: Path | None = None
    try:
        temp = save_upload_to_temp(settings, filename, fileobj)
        with session_scope(session_factory) as session:
            document, job = import_file(
                session, settings, filename=filename, source=temp, subject=subject
            )
        worker.enqueue(job.id, document.id)
        return ImportOutcome(
            status="created",
            message="Documento importado y encolado para procesamiento.",
            document=document,
            job=job,
        )
    except DuplicateDocumentError as exc:
        return ImportOutcome("duplicate", str(exc), existing_document_id=exc.existing_id)
    except IngestionError as exc:
        return ImportOutcome("error", str(exc))
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
