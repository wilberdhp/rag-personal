"""Gestión de archivos visuales: extracción de PDF, subidas y miniaturas (Fase 6).

- ``extract_images_from_pdf``: extrae las imágenes incrustadas con PyMuPDF,
  conserva el archivo original y registra página + coordenadas del rectángulo
  cuando están disponibles (§12). Descarta iconos diminutos y duplicados por
  hash de píxeles, con límite por documento (§997).
- ``import_image_file``: valida y copia una imagen subida tal cual (los
  originales jamás se modifican).
- ``ensure_thumbnail``: miniatura JPEG generada bajo demanda.
"""

from __future__ import annotations

import hashlib
import logging
import shutil
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

MIN_IMAGE_DIMENSION = 120  # descarta iconos/bullets de los PDF


@dataclass
class ExtractedImage:
    """Imagen extraída lista para persistirse como ImageAsset."""

    abs_path: Path
    rel_path: str  # relativo a data_dir
    page: int | None  # 1-based
    location: str | None  # "x0,y0,x1,y1" en puntos PDF
    width: int
    height: int
    source: str = "pdf-embedded"


class ImageError(Exception):
    """Imagen inválida o ilegible."""


IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff"}


def image_dimensions(path: Path) -> tuple[int, int]:
    from PIL import Image

    try:
        with Image.open(path) as image:
            return int(image.width), int(image.height)
    except Exception as exc:
        raise ImageError(f"El archivo no es una imagen válida: {type(exc).__name__}") from exc


def import_image_file(source: Path, doc_dir: Path, filename: str, data_dir: Path) -> ExtractedImage:
    """Valida y copia la imagen subida a la carpeta del documento (sin alterarla)."""
    suffix = Path(filename).suffix.lower()
    if suffix not in IMAGE_SUFFIXES:
        raise ImageError(f"Formato de imagen no soportado: «{suffix}».")
    width, height = image_dimensions(source)
    dest = doc_dir / f"original{suffix}"
    shutil.copyfile(source, dest)
    return ExtractedImage(
        abs_path=dest,
        rel_path=dest.relative_to(data_dir).as_posix(),
        page=None,
        location=None,
        width=width,
        height=height,
        source="upload",
    )


def _pixhash(pix) -> str:
    return hashlib.sha256(pix.samples).hexdigest()[:16]


def extract_images_from_pdf(
    pdf_path: Path, images_dir: Path, *, max_images: int = 60, data_dir: Path
) -> list[ExtractedImage]:
    """Extrae imágenes incrustadas del PDF con página y coordenadas (§12).

    ``images_dir`` se crea si falta. El límite ``max_images`` protege la RAM
    (§997); los archivos originales se conservan íntegros.
    """
    import pymupdf

    images_dir.mkdir(parents=True, exist_ok=True)
    results: list[ExtractedImage] = []
    seen_hashes: set[str] = set()
    try:
        with pymupdf.open(pdf_path) as pdf:
            for page_index, page in enumerate(pdf):
                if len(results) >= max_images:
                    logger.info("Límite de %d imágenes alcanzado en %s", max_images, pdf_path.name)
                    break
                for info in page.get_images(full=True):
                    if len(results) >= max_images:
                        break
                    xref = info[0]
                    try:
                        pix = pymupdf.Pixmap(pdf, xref)
                        if pix.colorspace and pix.colorspace.n > 3:
                            pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
                    except Exception:  # imagen corrupta o espacio no soportado
                        continue
                    if pix.width < MIN_IMAGE_DIMENSION or pix.height < MIN_IMAGE_DIMENSION:
                        continue
                    digest = _pixhash(pix)
                    if digest in seen_hashes:
                        continue
                    seen_hashes.add(digest)
                    out = images_dir / f"p{page_index + 1:03d}-x{xref}.png"
                    try:
                        pix.save(out)
                    except Exception:
                        continue
                    coords = ""
                    try:
                        rects = page.get_image_rects(xref)
                        if rects:
                            rect = rects[0]
                            coords = f"{rect.x0:.0f},{rect.y0:.0f},{rect.x1:.0f},{rect.y1:.0f}"
                    except Exception:  # coordenadas opcionales (§12.6)
                        coords = ""
                    base = data_dir
                    results.append(
                        ExtractedImage(
                            abs_path=out,
                            rel_path=out.relative_to(base).as_posix(),
                            page=page_index + 1,
                            location=coords or None,
                            width=pix.width,
                            height=pix.height,
                        )
                    )
    except ImageError:
        raise
    except Exception as exc:
        logger.warning("Extracción de imágenes falló en %s: %s", pdf_path.name, type(exc).__name__)
    return results


def ensure_thumbnail(original: Path, thumbnail_path: Path, *, side: int = 320) -> Path | None:
    """Genera (una vez) la miniatura JPEG de una imagen; None si falla."""
    from PIL import Image

    if thumbnail_path.exists():
        return thumbnail_path
    try:
        with Image.open(original) as image:
            image = image.convert("RGB")
            image.thumbnail((side, side))
            thumbnail_path.parent.mkdir(parents=True, exist_ok=True)
            image.save(thumbnail_path, format="JPEG", quality=80)
    except Exception as exc:
        logger.warning("Miniatura falló para %s: %s", original.name, type(exc).__name__)
        return None
    return thumbnail_path
