"""Endpoints de configuración (Fase 4, §16/§20): GET y PUT /api/v1/settings.

- GET devuelve los valores efectivos (base del .env + overrides persistidos)
  con los metadatos para pintar el formulario.
- PUT valida el parche contra las restricciones de ``Settings`` (mismos
  mínimos/máximos que por entorno, URLs solo locales, solapamiento < tamaño),
  persiste en ``user_settings``, aplica los cambios al ``RuntimeConfig`` y
  reconstruye los servicios RAG cuando cambia un modelo o una URL.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Request

from app.core.runtime import EDITABLE_KEYS, RuntimeConfig, SettingsValidationError
from app.schemas.settings import SettingFieldMeta, SettingsPatch, SettingsResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/settings", tags=["settings"])

_TYPE_NAMES: dict[type, str] = {str: "str", int: "int", float: "float", bool: "bool"}


def _settings_response(runtime: RuntimeConfig) -> SettingsResponse:
    meta: dict[str, SettingFieldMeta] = {}
    for key, info in EDITABLE_KEYS.items():
        annotation = type(runtime.effective_values()[key])
        meta[key] = SettingFieldMeta(
            section=info["section"],
            type=_TYPE_NAMES.get(annotation, "str"),
            rebuild=info["rebuild"],
        )
    return SettingsResponse(values=runtime.effective_values(), meta=meta)


@router.get(
    "",
    response_model=SettingsResponse,
    summary="Configuración editable con valores efectivos (base + overrides)",
)
def read_settings(request: Request) -> SettingsResponse:
    runtime: RuntimeConfig = request.app.state.settings
    return _settings_response(runtime)


@router.put(
    "",
    response_model=SettingsResponse,
    summary="Valida, aplica y persiste cambios de configuración",
)
def update_settings(request: Request, body: SettingsPatch) -> SettingsResponse:
    runtime: RuntimeConfig = request.app.state.settings
    try:
        changed = runtime.apply_patch(body.values)
    except SettingsValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        runtime.persist(request.app.state.session_factory)
    except Exception as exc:  # pragma: no cover - fallo de disco
        raise HTTPException(
            status_code=500, detail=f"No se pudo persistir la configuración: {type(exc).__name__}"
        ) from exc

    if any(EDITABLE_KEYS[key]["rebuild"] for key in changed):
        logger.info("Configuración cambiada (%s): reconstruyendo servicios RAG", ", ".join(changed))
        request.app.state.rebuild_rag_services()

    return _settings_response(runtime)
