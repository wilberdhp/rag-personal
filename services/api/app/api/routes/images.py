"""Endpoints multimodales (Fase 6, §12): imágenes por documento, archivos,
miniaturas y análisis con el modelo de visión de Ollama.

Los archivos se sirven solo desde ``data_dir`` (rutas registradas en la tabla
``image_assets``, nunca aportadas por el cliente — §19). El análisis devuelve
503 con mensaje claro cuando el modelo de visión no está disponible: la app
nunca inventa descripciones.
"""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy import select

from app.models import ImageAsset
from app.schemas.images import ImageAnalyzeRequest, ImageAnalyzeResult, ImageAssetOut
from app.vision.images import ensure_thumbnail
from app.vision.service import VisionService, VisionUnavailableError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/images", tags=["images"])


def _asset_or_404(session, image_id: str) -> ImageAsset:
    asset = session.get(ImageAsset, image_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="La imagen no existe.")
    return asset


@router.get(
    "/documents/{document_id}",
    response_model=list[ImageAssetOut],
    summary="Imágenes del documento (originales conservados, OCR y descripciones)",
)
def list_document_images(request: Request, document_id: str) -> list[ImageAssetOut]:
    session = request.app.state.session_factory()
    try:
        rows = session.execute(
            select(ImageAsset)
            .where(ImageAsset.document_id == document_id)
            .order_by(ImageAsset.page.nulls_first(), ImageAsset.created_at)
        ).scalars().all()
        result = []
        for asset in rows:
            out = ImageAssetOut.model_validate(asset)
            out.analyzed_at = asset.analyzed_at.isoformat() if asset.analyzed_at else None
            result.append(out)
        return result
    finally:
        session.close()


def _data_file_or_404(request: Request, asset: ImageAsset, rel_path: str) -> Path:
    settings = request.app.state.settings
    base = Path(settings.data_dir).resolve()
    candidate = (base / rel_path).resolve()
    if not candidate.is_relative_to(base):  # pragma: no cover - rutas internas
        raise HTTPException(status_code=400, detail="Ruta fuera del directorio de datos.")
    if not candidate.exists():
        raise HTTPException(status_code=410, detail="El archivo de la imagen ya no existe.")
    return candidate


@router.get(
    "/{image_id}/file",
    summary="Archivo original de la imagen (nunca modificado, §12)",
)
def image_file(request: Request, image_id: str) -> FileResponse:
    session = request.app.state.session_factory()
    try:
        asset = _asset_or_404(session, image_id)
    finally:
        session.close()
    path = _data_file_or_404(request, asset, asset.rel_path)
    return FileResponse(path)


@router.get(
    "/{image_id}/thumbnail",
    summary="Miniatura JPEG (generada bajo demanda)",
)
def image_thumbnail(request: Request, image_id: str) -> FileResponse:
    session = request.app.state.session_factory()
    try:
        asset = _asset_or_404(session, image_id)
    finally:
        session.close()
    settings = request.app.state.settings
    original = _data_file_or_404(request, asset, asset.rel_path)
    thumb_rel = asset.thumbnail_path
    thumb_abs: Path | None = None
    if thumb_rel:
        thumb_abs = _data_file_or_404(request, asset, thumb_rel)
    else:
        generated = ensure_thumbnail(original, original.parent / "thumbs" / f"{asset.id}.jpg")
        if generated is not None:
            thumb_abs = generated
            session2 = request.app.state.session_factory()
            try:
                stored = session2.get(ImageAsset, asset.id)
                stored.thumbnail_path = generated.relative_to(
                    Path(settings.data_dir).resolve()
                ).as_posix()
                session2.commit()
            finally:
                session2.close()
    if thumb_abs is None:  # pragma: no cover - solo si PIL falla
        raise HTTPException(status_code=500, detail="No se pudo generar la miniatura.")
    return FileResponse(thumb_abs, media_type="image/jpeg")


@router.post(
    "/{image_id}/analyze",
    response_model=ImageAnalyzeResult,
    summary="Analiza la imagen con el modelo de visión (descripción, diagrama, gráfico o tabla)",
)
def analyze_image(request: Request, image_id: str, body: ImageAnalyzeRequest) -> ImageAnalyzeResult:
    settings = request.app.state.settings
    if not settings.vision_model:
        raise HTTPException(
            status_code=503,
            detail="No hay modelo de visión configurado (ajuste «vision_model» en Configuración).",
        )
    session = request.app.state.session_factory()
    try:
        asset = _asset_or_404(session, image_id)
        path = _data_file_or_404(request, asset, asset.rel_path)
        service = VisionService(settings)
        try:
            answer = service.analyze(path, kind="describe", question=body.question or None)
        except VisionUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        saved = False
        if not body.question.strip():  # descripción canónica: se conserva (§12.3)
            asset.description = answer
            asset.description_model = settings.vision_model
            from app.models import utcnow

            asset.analyzed_at = utcnow()
            session.commit()
            saved = True
        return ImageAnalyzeResult(
            image_id=image_id, model=settings.vision_model, answer=answer, saved_as_description=saved
        )
    finally:
        session.close()
