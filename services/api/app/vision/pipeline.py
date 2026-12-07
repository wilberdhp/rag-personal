"""Pipeline multimodal de ingesta (Fase 6, §12).

Conecta OCR, extracción de imágenes y análisis de visión con el resto del
pipeline de ``process_job``:

- ``enrich_pdf_with_ocr``: detecta páginas sin capa de texto (PDF escaneado),
  las rasteriza y les aplica OCR, añadiendo bloques de texto con página real
  al ``ParsedDocument`` — el chunker y el RAG funcionan igual (§7.8: "OCR
  cuando sea necesario").
- ``collect_pdf_images``: extrae las imágenes incrustadas (originales
  conservados, página y coordenadas).
- ``describe_images``: genera descripciones con el modelo de visión hasta el
  límite configurado; si Ollama no está accesible se omite sin fallar.
- ``build_image_document``: para imágenes subidas, produce un
  ``ParsedDocument`` de un bloque que combina título, OCR y descripción, de
  modo que la indexación y las citas funcionen igual que en el texto.
"""

from __future__ import annotations

import logging
from pathlib import Path

from app.core.config import Settings
from app.ingestion.structures import Block, ParsedDocument
from app.vision.images import ExtractedImage, extract_images_from_pdf
from app.vision.ocr import clean_ocr_text, ocr_available, ocr_image_file, ocr_pdf_page
from app.vision.service import VisionService, VisionUnavailableError

logger = logging.getLogger(__name__)

# Páginas con menos caracteres que estos se consideran "sin capa de texto"
SCANNED_PAGE_THRESHOLD = 20
# Solo se analiza visualmente una imagen razonablemente grande
MIN_ANALYSIS_DIMENSION = 200


def enrich_pdf_with_ocr(settings: Settings, pdf_path: Path, parsed: ParsedDocument) -> list[str]:
    """OCR de páginas escaneadas; devuelve notas para el detalle del trabajo."""
    if not ocr_available(settings):
        if not parsed.blocks and parsed.page_count:
            return [
                "PDF sin texto extraíble y OCR no disponible "
                "(instala tesseract o desactiva PKAI_OCR_ENABLED=False)."
            ]
        return []
    import pymupdf

    notes: list[str] = []
    ocr_pages = 0
    try:
        with pymupdf.open(pdf_path) as pdf:
            total = pdf.page_count
            for page_index, page in enumerate(pdf):
                if ocr_pages >= settings.ocr_max_pages:
                    notes.append(
                        f"Límite de OCR alcanzado ({settings.ocr_max_pages} páginas); "
                        f"el resto del PDF escaneado quedó sin OCR."
                    )
                    break
                text = page.get_text().strip()
                if len(text) >= SCANNED_PAGE_THRESHOLD:
                    continue
                raw = ocr_pdf_page(pdf_path, page_index, settings)
                ocr_pages += 1
                cleaned = clean_ocr_text(raw)
                if cleaned:
                    parsed.blocks.append(
                        Block(type="paragraph", text=cleaned, page=page_index + 1)
                    )
        if ocr_pages:
            notes.append(f"OCR aplicado a {ocr_pages} página(s) escaneada(s) de {total}.")
            # recalcula el total por si las páginas escaneadas lo duplicaban
            if not parsed.page_count:
                parsed.page_count = total
    except Exception as exc:
        logger.warning("OCR de %s falló: %s", pdf_path.name, type(exc).__name__)
        notes.append(f"OCR interrumpido: {type(exc).__name__}.")
    return notes


def collect_pdf_images(
    settings: Settings, pdf_path: Path, images_dir: Path
) -> list[ExtractedImage]:
    """Imágenes incrustadas del PDF (limitadas por configuración, §997)."""
    if settings.images_max_per_document == 0:
        return []
    return extract_images_from_pdf(
        pdf_path, images_dir, max_images=settings.images_max_per_document, data_dir=settings.data_dir
    )


def ocr_extracted_image(settings: Settings, image: ExtractedImage) -> str | None:
    """Texto OCR de una imagen extraída/subida (solo si razonablemente grande)."""
    if not ocr_available(settings):
        return None
    if min(image.width, image.height) < MIN_ANALYSIS_DIMENSION:
        return None
    try:
        return clean_ocr_text(ocr_image_file(image.abs_path, settings)) or None
    except Exception as exc:
        logger.warning("OCR de imagen falló: %s", type(exc).__name__)
        return None


def describe_images(
    settings: Settings,
    jobs: list[tuple[object, str | None]],
) -> dict[int, str]:
    """Descripciones de visión para imágenes grandes, hasta el límite configurado.

    ``jobs`` son pares (ImageAsset, ruta absoluta). Devuelve {índice: texto}.
    Los fallos de visión se omiten sin interrumpir (degradación honesta).
    """
    if not settings.vision_model or settings.vision_max_images_analyzed == 0:
        return {}
    service = VisionService(settings)
    described: dict[int, str] = {}
    used = 0
    for index, (_asset, path) in enumerate(jobs):
        if path is None or used >= settings.vision_max_images_analyzed:
            break
        try:
            described[index] = service.analyze(path, kind="describe")
            used += 1
        except VisionUnavailableError as exc:
            logger.info("Análisis visual omitido: %s", exc)
            break
        except Exception as exc:  # pragma: no cover - imagen ilegible
            logger.warning("Análisis visual falló: %s", type(exc).__name__)
    return described


def build_image_document(
    title: str, ocr_text: str | None, description: str | None, page_note: str | None = None
) -> ParsedDocument:
    """ParsedDocument sintético para una imagen: OCR + descripción indexables."""
    parts: list[str] = [f"Imagen: {title}"]
    if page_note:
        parts.append(page_note)
    if ocr_text:
        parts.append(f"Texto en la imagen (OCR):\n{ocr_text}")
    if description:
        parts.append(f"Descripción del modelo de visión:\n{description}")
    if len(parts) == 1:
        parts.append("(sin OCR ni descripción disponibles)")
    return ParsedDocument(
        title=title,
        blocks=[Block(type="paragraph", text="\n\n".join(parts))],
        extractor="multimodal-imagen",
    )
