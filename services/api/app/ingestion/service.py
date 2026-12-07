"""Operaciones de la biblioteca: importar, procesar, reindexar y eliminar (Fase 2).

Reglas aplicadas (especificación §7, §8, §18, §19):
- Validación estricta: extensión permitida, tamaño máximo, archivo no vacío.
- Duplicados por SHA-256 (índice único en SQLite).
- Un documento solo es "processed" tras verificar extracción + fragmentación.
- Protección contra path traversal en nombres y rutas; nunca se borra fuera
  de data/documents.
- Cancelación segura: se comprueba entre etapas, no a mitad de escritura.
"""

from __future__ import annotations

import hashlib
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.ingestion.chunking.chunker import StructuralChunker
from app.ingestion.extractors import PdfExtractionError, get_pdf_extractor
from app.ingestion.parsers.markdown_parser import MarkdownParser
from app.ingestion.structures import ParsedDocument
from app.models import Chunk, Document, IngestionJob, utcnow
from app.rag.indexing import index_document, remove_document_points

# Formatos de la Fase 2 (PDF y Markdown) y de la Fase 6 (imágenes, §12);
# cada familia se resuelve con su extractor/pipeline sin cambiar el resto.
FORMAT_BY_SUFFIX = {
    ".pdf": "pdf",
    ".md": "markdown",
    ".markdown": "markdown",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".webp": "image",
    ".gif": "image",
    ".bmp": "image",
    ".tif": "image",
    ".tiff": "image",
}


class IngestionError(Exception):
    """Error de ingesta con mensaje comprensible para el usuario."""


class UnsupportedFormatError(IngestionError):
    pass


class FileTooLargeError(IngestionError):
    pass


class InvalidFileError(IngestionError):
    pass


class DuplicateDocumentError(IngestionError):
    def __init__(self, existing_id: str, existing_title: str) -> None:
        self.existing_id = existing_id
        self.existing_title = existing_title
        super().__init__(
            f"El archivo es un duplicado de «{existing_title}» (mismo contenido SHA-256). "
            "Si modificaste el archivo, usa «Reprocesar» en la biblioteca."
        )


class DocumentBusyError(IngestionError):
    pass


class JobStateError(IngestionError):
    pass


def sanitize_filename(name: str) -> str:
    """Elimina cualquier componente de ruta (protección anti path traversal)."""
    clean = Path(name).name.strip()
    return clean or "archivo"


def compute_sha256(path: Path) -> str:
    """Hash SHA-256 del archivo leído por bloques."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def import_file(
    session: Session,
    settings: Settings,
    *,
    filename: str,
    source: Path,
    subject: str | None = None,
) -> tuple[Document, IngestionJob]:
    """Valida el archivo, lo guarda en data/documents y crea Document + Job.

    Lanza ``DuplicateDocumentError`` si el SHA-256 ya existe en la biblioteca.
    """
    clean = sanitize_filename(filename)
    suffix = Path(clean).suffix.lower()
    fmt = FORMAT_BY_SUFFIX.get(suffix)
    if fmt is None:
        raise UnsupportedFormatError(
            f"Formato no soportado: «{suffix or 'sin extensión'}». "
            "Formatos admitidos: PDF, Markdown (.md) e imágenes "
            "(.png, .jpg, .jpeg, .webp, .gif, .bmp, .tif)."
        )
    if fmt == "image":
        try:
            from app.vision.images import image_dimensions

            image_dimensions(source)
        except Exception as exc:
            raise InvalidFileError(f"El archivo no es una imagen válida: {type(exc).__name__}") from exc

    max_bytes = settings.max_upload_mb * 1024 * 1024
    size = source.stat().st_size
    if size == 0:
        raise InvalidFileError("El archivo está vacío.")
    if size > max_bytes:
        raise FileTooLargeError(
            f"El archivo supera el límite de {settings.max_upload_mb} MB "
            "(configurable con PKAI_MAX_UPLOAD_MB)."
        )

    sha = compute_sha256(source)
    existing = session.execute(
        select(Document).where(Document.sha256 == sha)
    ).scalar_one_or_none()
    if existing is not None:
        raise DuplicateDocumentError(existing.id, existing.title)

    doc_id = uuid.uuid4().hex
    doc_dir = settings.data_dir / "documents" / doc_id
    doc_dir.mkdir(parents=True, exist_ok=True)
    dest = doc_dir / f"original{suffix}"
    shutil.copyfile(source, dest)

    title = Path(clean).stem.replace("_", " ").replace("-", " ").strip() or clean
    document = Document(
        id=doc_id,
        title=title[:512],
        original_name=clean,
        format=fmt,
        subject=subject,
        original_path=str(dest.relative_to(settings.data_dir)),
        sha256=sha,
        size_bytes=size,
        status="pending",
        file_modified_at=datetime.fromtimestamp(dest.stat().st_mtime, tz=timezone.utc),
    )
    job = IngestionJob(id=uuid.uuid4().hex, document=document, job_type="import", status="queued")
    session.add(document)
    session.add(job)
    session.flush()
    return document, job


def extract_parsed(settings: Settings, document: Document) -> ParsedDocument:
    """Extrae la estructura del documento según su formato."""
    source = settings.data_dir / document.original_path
    if not source.exists():
        raise InvalidFileError("El archivo original no se encuentra en el directorio de datos.")
    if document.format == "pdf":
        return get_pdf_extractor().parse(source)
    if document.format == "markdown":
        return MarkdownParser().parse(source.read_text(encoding="utf-8", errors="replace"))
    if document.format == "image":
        # el enriquecimiento (OCR + descripción) ocurrió antes en process_job
        from app.vision.pipeline import build_image_document

        return build_image_document(document.title, None, None)
    raise UnsupportedFormatError(f"Formato no soportado: {document.format}")


def _prepare_image_document(
    session: Session, settings: Settings, document: Document
) -> tuple[ParsedDocument, list[str]]:
    """OCR + descripción de visión para una imagen subida (§12.1-§12.6).

    Crea (o recrea en reprocesado) su ImageAsset con archivo original, texto
    OCR y descripción; devuelve el ParsedDocument sintético y notas.
    """
    from app.models import ImageAsset
    from app.vision.images import ExtractedImage
    from app.vision.pipeline import build_image_document, describe_images, ocr_extracted_image

    notes: list[str] = []
    source = settings.data_dir / document.original_path

    session.query(ImageAsset).filter(ImageAsset.document_id == document.id).delete()
    # el original ya vive en data/documents/<id>/: la imagen del activo ES ese
    # archivo (nunca se duplica ni se modifica, §12 "conservar originales")
    asset = ImageAsset(
        document_id=document.id,
        rel_path=document.original_path,
        source="upload",
    )
    try:
        from PIL import Image

        with Image.open(source) as img:
            asset.width, asset.height = int(img.width), int(img.height)
    except Exception:  # pragma: no cover - validado en import_file
        asset.width, asset.height = 0, 0
    session.add(asset)
    session.flush()

    image = ExtractedImage(
        abs_path=source,
        rel_path=document.original_path,
        page=None,
        location=None,
        width=asset.width,
        height=asset.height,
        source="upload",
    )
    ocr_text = ocr_extracted_image(settings, image)
    description = None
    if settings.vision_model and settings.vision_max_images_analyzed > 0:
        described = describe_images(settings, [(asset, image.abs_path)])
        description = described.get(0)
    if description:
        asset.description = description
        asset.description_model = settings.vision_model
        from app.models import utcnow as _utcnow

        asset.analyzed_at = _utcnow()
    asset.ocr_text = ocr_text
    session.flush()

    if ocr_text:
        notes.append("texto OCR extraído")
    if description:
        notes.append("descripción generada con visión")
    if not ocr_text and not description:
        notes.append("sin OCR ni visión disponibles; se indexa solo el título")
    return build_image_document(document.title, ocr_text, description), notes


def _enrich_pdf_multimodal(
    session: Session, settings: Settings, document: Document, parsed: ParsedDocument
) -> list[str]:
    """OCR de páginas escaneadas + imágenes incrustadas de un PDF (§12)."""
    from app.models import ImageAsset, utcnow as _utcnow
    from app.vision.pipeline import (
        collect_pdf_images,
        describe_images,
        enrich_pdf_with_ocr,
        ocr_extracted_image,
    )

    notes: list[str] = []
    source = settings.data_dir / document.original_path
    images_dir = source.parent / "images"

    notes.extend(enrich_pdf_with_ocr(settings, source, parsed))

    if settings.images_max_per_document == 0:
        return notes
    drafts = collect_pdf_images(settings, source, images_dir)
    if not drafts:
        return notes

    assets: list[tuple[ImageAsset, str | None]] = []
    ocr_budget = settings.ocr_max_pages
    for draft in drafts:
        asset = ImageAsset(
            document_id=document.id,
            rel_path=draft.rel_path,
            source="pdf-embedded",
            page=draft.page,
            location=draft.location,
            width=draft.width,
            height=draft.height,
        )
        if ocr_budget > 0:
            text = ocr_extracted_image(settings, draft)
            if text:
                asset.ocr_text = text
                ocr_budget -= 1
        assets.append((asset, draft.abs_path))
        session.add(asset)
    session.flush()

    described: dict[int, str] = {}
    if settings.vision_model and settings.vision_max_images_analyzed > 0:
        described = describe_images(settings, assets)
        for index, text in described.items():
            assets[index][0].description = text
            assets[index][0].description_model = settings.vision_model
            assets[index][0].analyzed_at = _utcnow()

    notes.append(
        f"{len(drafts)} imagen(es) extraída(s) del PDF"
        + (f"; {len(described)} descrita(s) con visión" if described else "")
        + "."
    )
    return notes


def _cancel_requested(session: Session, job: IngestionJob) -> bool:
    """Relee cancel_requested desde la base (puede cambiar en otra sesión)."""
    session.expire(job, ["cancel_requested"])
    return bool(job.cancel_requested)


def process_job(session: Session, settings: Settings, job_id: str) -> None:
    """Ejecuta un trabajo de importación o reindexado (llamado por el worker).

    Verifica el resultado real (bloques + fragmentos creados) antes de marcar
    el documento como "processed" (regla de desarrollo nº 21).
    """
    job = session.get(IngestionJob, job_id)
    if job is None:
        return
    if job.status not in ("queued", "running"):
        # completado, cancelado o en error: no se reprocesa aquí (se usa retry)
        return
    document = job.document
    if document is None:
        job.status = "error"
        job.error_message = "El documento asociado al trabajo no existe."
        job.finished_at = utcnow()
        return

    if _cancel_requested(session, job):
        job.status = "cancelled"
        job.finished_at = utcnow()
        return

    document.status = "processing"
    document.error_message = None
    session.flush()

    if _cancel_requested(session, job):
        job.status = "cancelled"
        job.finished_at = utcnow()
        document.status = "pending"
        return

    try:
        multimodal_notes: list[str] = []
        if job.job_type == "reindex":
            # los fragmentos previos se recalculan desde cero
            session.query(Chunk).filter(Chunk.document_id == document.id).delete()
            # Fase 6: los activos visuales también se regeneran (hash/re-OCR)
            from app.models import ImageAsset

            session.query(ImageAsset).filter(ImageAsset.document_id == document.id).delete()

        if document.format == "image":
            parsed, image_notes = _prepare_image_document(session, settings, document)
            multimodal_notes += image_notes
        else:
            parsed = extract_parsed(settings, document)
            if document.format == "pdf":
                multimodal_notes += _enrich_pdf_multimodal(session, settings, document, parsed)
        session.flush()

        if _cancel_requested(session, job):
            job.status = "cancelled"
            job.finished_at = utcnow()
            document.status = "error"
            document.error_message = "Procesamiento cancelado por el usuario."
            return

        drafts = StructuralChunker(
            settings.chunk_size_tokens, settings.chunk_overlap_tokens
        ).chunk(parsed)
        for index, draft in enumerate(drafts):
            session.add(
                Chunk(
                    id=uuid.uuid4().hex,
                    document_id=document.id,
                    seq=index,
                    content=draft.content,
                    content_type=draft.content_type,
                    token_count=draft.token_count,
                    page_start=draft.page_start,
                    page_end=draft.page_end,
                    chapter=draft.chapter,
                    section=draft.section,
                    heading_path=draft.heading_path,
                )
            )

        # Metadatos (sección 7): el título extraído prevalece si existe
        document.title = (parsed.title or document.title)[:512]
        if parsed.author:
            document.author = parsed.author[:512]
        document.language = parsed.language
        document.page_count = parsed.page_count
        document.status = "processed"
        document.processed_at = utcnow()

        notes = []
        if job.detail:
            # se conserva la nota previa: modificación de archivo, recuperación, etc.
            notes.append(job.detail)
        notes += [f"{len(drafts)} fragmentos", f"extractor: {parsed.extractor or 'desconocido'}"]
        if document.format == "pdf" and not drafts:
            notes.append("sin texto extraíble (PDF escaneado sin OCR disponible)")
        notes += multimodal_notes

        # Fase 3: indexación (embeddings + Qdrant) tras verificar extracción y
        # fragmentación. Si Ollama/Qdrant no están disponibles, el documento
        # queda "processed" y el trabajo registra la indexación como pendiente.
        if settings.index_on_ingest:
            indexed, index_note = index_document(session, settings, document)
            notes.append(index_note)
            if not indexed and drafts:
                notes.append("puedes indexarlo después con «Reprocesar»")

        job.detail = "; ".join(notes)
        job.status = "completed"
        job.finished_at = utcnow()

    except (IngestionError, PdfExtractionError) as exc:
        message = str(exc)
        job.status = "error"
        job.error_message = message
        job.finished_at = utcnow()
        document.status = "error"
        document.error_message = message
    except Exception as exc:  # error inesperado: mensaje comprensible (regla nº 14)
        message = f"Error inesperado durante el procesamiento: {type(exc).__name__}"
        job.status = "error"
        job.error_message = message
        job.finished_at = utcnow()
        document.status = "error"
        document.error_message = message


def create_reindex_job(session: Session, settings: Settings, document_id: str) -> IngestionJob:
    """Crea un trabajo de reprocesado; detecta modificaciones del archivo (§7.10)."""
    document = session.get(Document, document_id)
    if document is None:
        raise InvalidFileError("El documento no existe.")
    active = session.execute(
        select(IngestionJob).where(
            IngestionJob.document_id == document.id,
            IngestionJob.status.in_(("queued", "running")),
        )
    ).scalar_one_or_none()
    if active is not None:
        raise DocumentBusyError("Ya existe un trabajo activo para este documento.")

    source = settings.data_dir / document.original_path
    if not source.exists():
        raise InvalidFileError(
            "El archivo original no existe; no se puede reprocesar. Importa el archivo de nuevo."
        )

    sha = compute_sha256(source)
    detail = None
    if sha != document.sha256:
        document.sha256 = sha
        document.size_bytes = source.stat().st_size
        document.file_modified_at = datetime.fromtimestamp(source.stat().st_mtime, tz=timezone.utc)
        detail = "Archivo modificado desde la última importación: hash y tamaño actualizados."

    job = IngestionJob(
        id=uuid.uuid4().hex, document=document, job_type="reindex", status="queued", detail=detail
    )
    session.add(job)
    session.flush()
    return job


def retry_job(session: Session, job_id: str) -> IngestionJob:
    """Reencola un trabajo en error o cancelado."""
    job = session.get(IngestionJob, job_id)
    if job is None:
        raise InvalidFileError("El trabajo no existe.")
    if job.status not in ("error", "cancelled"):
        raise JobStateError("Solo se pueden reintentar trabajos en error o cancelados.")
    job.status = "queued"
    job.error_message = None
    job.finished_at = None
    job.cancel_requested = False
    session.flush()
    return job


def request_cancel(session: Session, job_id: str) -> IngestionJob:
    """Cancelación segura: inmediata si está en cola; solicitada si está en proceso."""
    job = session.get(IngestionJob, job_id)
    if job is None:
        raise InvalidFileError("El trabajo no existe.")
    if job.status == "queued":
        job.status = "cancelled"
        job.finished_at = utcnow()
    elif job.status == "running":
        job.cancel_requested = True
    else:
        raise JobStateError("Solo se pueden cancelar trabajos en cola o en proceso.")
    session.flush()
    return job


def delete_document(
    session: Session, settings: Settings, document_id: str, *, purge_file: bool = False
) -> dict[str, object]:
    """Elimina el documento de la biblioteca (fragmentos y trabajos incluidos).

    Los originales se conservan por defecto (integridad, regla nº 4); con
    ``purge_file=True`` se borra también su carpeta en data/documents, tras
    verificar que está dentro del árbol permitido (anti path traversal, §19).
    """
    document = session.get(Document, document_id)
    if document is None:
        raise InvalidFileError("El documento no existe.")

    chunks_deleted = session.execute(
        select(func.count()).select_from(Chunk).where(Chunk.document_id == document.id)
    ).scalar_one()

    # Fase 3 (criterio §22): elimina también los puntos del índice vectorial
    index_cleared, index_note = remove_document_points(settings, document_id)

    file_deleted = False
    if purge_file:
        doc_dir = (settings.data_dir / document.original_path).resolve().parent
        allowed_root = (settings.data_dir / "documents").resolve()
        if doc_dir.is_relative_to(allowed_root) and doc_dir.exists():
            shutil.rmtree(doc_dir)
            file_deleted = True

    session.delete(document)
    session.flush()
    return {
        "document_id": document_id,
        "chunks_deleted": int(chunks_deleted),
        "file_deleted": file_deleted,
        "index_cleared": index_cleared,
        "index_note": index_note,
    }


def library_counts(session: Session) -> dict[str, int]:
    """Contadores reales de la biblioteca (dashboard; nunca inventados)."""
    documents = session.execute(
        select(func.count()).select_from(Document)
    ).scalar_one()
    chunks = session.execute(select(func.count()).select_from(Chunk)).scalar_one()
    pages = session.execute(
        select(func.coalesce(func.sum(Document.page_count), 0)).where(
            Document.status.in_(("processed", "indexed"))
        )
    ).scalar_one()
    active_jobs = session.execute(
        select(func.count())
        .select_from(IngestionJob)
        .where(IngestionJob.status.in_(("queued", "running")))
    ).scalar_one()
    indexed = session.execute(
        select(func.count())
        .select_from(Document)
        .where(Document.status == "indexed")
    ).scalar_one()
    return {
        "documents": int(documents),
        "chunks": int(chunks),
        "pages": int(pages or 0),
        "indexed": int(indexed),
        "active_jobs": int(active_jobs),
    }
