"""Esquemas de activos visuales multimodales (Fase 6, §12)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class ImageAssetOut(BaseModel):
    """Imagen con su contexto de origen y resultados disponibles (real)."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    rel_path: str
    source: str
    page: int | None
    location: str | None
    width: int
    height: int
    ocr_text: str | None
    description: str | None
    description_model: str | None
    analyzed_at: str | None = None


class ImageAnalyzeRequest(BaseModel):
    """Pregunta libre sobre la imagen (§12: Gemma 4 Vision)."""

    question: str = Field(default="", max_length=2000)


class ImageAnalyzeResult(BaseModel):
    """Texto devuelto por el modelo de visión (o error honesto en la API)."""

    image_id: str
    model: str
    answer: str
    saved_as_description: bool = False
