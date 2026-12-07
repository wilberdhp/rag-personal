"""OCR local con tesseract (Fase 6, §12: "realizar OCR", "extraer texto visual").

Funciona sobre imágenes sueltas y sobre páginas de PDF sin capa de texto
(documentos escaneados): se rasteriza la página con PyMuPDF y se pasa
tesseract. Los límites de RAM (§997) se aplican fuera, en el pipeline.

Sin tesseract o sin el idioma configurado, ``ocr_available`` devuelve ``False``
y el resto del pipeline continúa sin OCR (degradación honesta, nunca inventa).
"""

from __future__ import annotations

import logging
import re
import shutil
from pathlib import Path

from app.core.config import Settings

logger = logging.getLogger(__name__)

_LANG_RE = re.compile(r"[^a-zA-Z_+]")


def _tesseract_binary() -> str | None:
    return shutil.which("tesseract")


def available_languages() -> set[str]:
    """Idiomas realmente instalados en tesseract (verificación real, §12)."""
    binary = _tesseract_binary()
    if binary is None:
        return set()
    import pytesseract

    try:
        return set(pytesseract.get_languages(config=""))
    except Exception:  # pragma: no cover - depende del entorno
        return set()


def ocr_available(settings: Settings) -> bool:
    """True si el binario existe, OCR está activado y algún idioma sirve."""
    if not settings.ocr_enabled or _tesseract_binary() is None:
        return False
    langs = available_languages()
    wanted = [part for part in _LANG_RE.split(settings.ocr_language) if part]
    return bool(langs & set(wanted)) if wanted else bool(langs)


def _language_arg(settings: Settings) -> str:
    """Idioma efectivo: mantiene solo los instalados; si ninguno, 'eng'."""
    installed = available_languages()
    requested = [part for part in _LANG_RE.split(settings.ocr_language) if part]
    usable = [lang for lang in requested if lang in installed]
    if not usable and "eng" in installed:
        usable = ["eng"]
    return "+".join(usable) if usable else settings.ocr_language


def ocr_image_file(path: Path, settings: Settings) -> str:
    """Texto de una imagen suelta (PNG/JPG/WebP) con tesseract."""
    import pytesseract
    from PIL import Image

    image = Image.open(path)
    return pytesseract.image_to_string(image, lang=_language_arg(settings)).strip()


def ocr_pdf_page(pdf_path: Path, page_index: int, settings: Settings) -> str:
    """OCR de una página del PDF (índice 0-based) rasterizada a 200 ppp."""
    import io

    import pytesseract
    from PIL import Image

    import pymupdf

    with pymupdf.open(pdf_path) as pdf:
        pix = pdf[page_index].get_pixmap(dpi=200)
        image = Image.open(io.BytesIO(pix.tobytes("png")))
    return pytesseract.image_to_string(image, lang=_language_arg(settings)).strip()


def clean_ocr_text(raw: str) -> str:
    """Normaliza el OCR: espacios por línea, sin líneas vacías repetidas."""
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in raw.splitlines()]
    return "\n".join(line for line in lines if line).strip()
