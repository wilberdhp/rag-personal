"""Esquemas de configuración (Fase 4, §16/§20)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class SettingFieldMeta(BaseModel):
    """Metadatos de una clave editable (para pintar el formulario en la UI)."""

    section: Literal["modelos", "rag", "sistema", "privacidad", "multimodal"]
    type: Literal["str", "int", "float", "bool"]
    rebuild: bool = False
    description: str = ""


class SettingsResponse(BaseModel):
    """Valores efectivos + metadatos de las claves editables."""

    values: dict[str, Any]
    meta: dict[str, SettingFieldMeta]


class SettingsPatch(BaseModel):
    """Cuerpo de ``PUT /api/v1/settings``: mapa clave → nuevo valor."""

    values: dict[str, Any] = Field(min_length=1, max_length=64)
