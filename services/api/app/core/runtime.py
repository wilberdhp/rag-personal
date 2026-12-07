"""Configuración en tiempo de ejecución (Fase 4, §20).

``RuntimeConfig`` envuelve el ``Settings`` del ``.env`` y le superpone las
sobrescrituras persistidas en la tabla ``user_settings``. Los servicios leen
los valores escalares en cada llamada (top_k, temperatura, tamaños...), así que
un cambio de ajuste surte efecto de inmediato; los cambios de modelo o de URL
reconstruyen los servicios RAG vía ``app.state.rebuild_rag_services``.

Las claves protegidas (``data_dir``, ``db_url``, worker...) no son editables:
solo la lista blanca ``EDITABLE_KEYS``, validada contra las restricciones del
propio ``Settings`` (mismos mínimos/máximos que por entorno).
"""

from __future__ import annotations

import json
import logging
from typing import Any

from pydantic import ValidationError, create_model
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.models import UserSettings

logger = logging.getLogger(__name__)


class SettingsValidationError(Exception):
    """Petición de ajustes inválida (clave desconocida, valor fuera de rango)."""


def _meta(section: str, rebuild: bool = False) -> dict[str, Any]:
    return {"section": section, "rebuild": rebuild}


#: Claves editables desde la interfaz (§20), agrupadas por sección.
EDITABLE_KEYS: dict[str, dict[str, Any]] = {
    # --- Modelos ---
    "chat_model": _meta("modelos", rebuild=True),
    "advanced_chat_model": _meta("modelos", rebuild=True),
    "embedding_model": _meta("modelos", rebuild=True),
    "vision_model": _meta("modelos", rebuild=True),
    "chat_temperature": _meta("modelos"),
    "chat_num_ctx": _meta("modelos"),
    # --- Multimodal (Fase 6, §12: límites para no saturar RAM) ---
    "ocr_enabled": _meta("multimodal"),
    "ocr_language": _meta("multimodal"),
    "ocr_max_pages": _meta("multimodal"),
    "images_max_per_document": _meta("multimodal"),
    "vision_max_images_analyzed": _meta("multimodal"),
    # --- RAG ---
    "chunk_size_tokens": _meta("rag"),
    "chunk_overlap_tokens": _meta("rag"),
    "retrieval_top_k": _meta("rag"),
    "similarity_threshold": _meta("rag"),
    "hybrid_search": _meta("rag"),
    "rrf_k": _meta("rag"),
    "context_max_chars": _meta("rag"),
    "embed_batch_size": _meta("rag"),
    "embed_query_prefix": _meta("rag"),
    "search_dedup": _meta("rag"),
    # --- Sistema (servicios locales; §19: solo localhost) ---
    "ollama_url": _meta("sistema", rebuild=True),
    "qdrant_url": _meta("sistema", rebuild=True),
    # --- Privacidad (§20) ---
    "external_search_enabled": _meta("privacidad"),
    "confirm_destructive": _meta("privacidad"),
}

_LOCAL_PREFIXES = ("http://127.0.0.1", "http://localhost", "https://127.0.0.1", "https://localhost")


def validate_patch(patch: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    """Valida un parche de ajustes contra las restricciones de ``Settings``.

    - Rechaza claves desconocidas o protegidas.
    - Aplica los mismos mínimos/máximos/literales que la configuración por entorno
      (se reutilizan los ``FieldInfo`` del modelo).
    - URLs: solo servicios locales (regla de privacidad §19).
    - Validez cruzada: solapamiento < tamaño de fragmento.
    """
    unknown = sorted(set(patch) - set(EDITABLE_KEYS))
    if unknown:
        raise SettingsValidationError(f"Claves no editables o desconocidas: {', '.join(unknown)}")

    fields = {key: (Settings.model_fields[key].annotation, Settings.model_fields[key]) for key in patch}
    model = create_model("SettingsPatch", **fields)
    try:
        validated = model(**patch).model_dump()
    except ValidationError as exc:
        first = exc.errors()[0]
        raise SettingsValidationError(
            f"Valor inválido para «{first['loc'][0]}»: {first['msg']}"
        ) from exc

    for key in ("ollama_url", "qdrant_url"):
        if key in validated and not str(validated[key]).startswith(_LOCAL_PREFIXES):
            raise SettingsValidationError(
                f"«{key}» debe apuntar a un servicio local (127.0.0.1 o localhost): "
                "la aplicación no envía datos a servicios remotos (§19)."
            )

    merged = {**current, **validated}
    if merged["chunk_overlap_tokens"] >= merged["chunk_size_tokens"]:
        raise SettingsValidationError(
            "El solapamiento (PKAI_CHUNK_OVERLAP_TOKENS) debe ser menor que el tamaño "
            f"de fragmento ({merged['chunk_size_tokens']})."
        )
    return validated


class RuntimeConfig:
    """Configuración efectiva: overrides de la UI sobre el ``Settings`` base."""

    def __init__(self, base: Settings) -> None:
        self._base = base
        self.overrides: dict[str, Any] = {}

    def __getattr__(self, name: str) -> Any:
        # solo se invoca para atributos ausentes: delega en overrides → base
        base = object.__getattribute__(self, "_base")
        overrides = object.__getattribute__(self, "overrides")
        if name in overrides:
            return overrides[name]
        return getattr(base, name)

    # --- gestión de overrides -------------------------------------------

    def load_overrides(self, session_factory: sessionmaker[Session]) -> None:
        """Carga las sobrescrituras persistidas (al arrancar la aplicación)."""
        session = session_factory()
        try:
            rows = session.query(UserSettings).all()
        finally:
            session.close()
        loaded: dict[str, Any] = {}
        for row in rows:
            try:
                loaded[row.key] = json.loads(row.value)
            except ValueError:  # pragma: no cover - JSON corrupto
                logger.warning("Ajuste corrupto ignorado: %s", row.key)
        self.overrides = loaded

    def effective_values(self) -> dict[str, Any]:
        """Valores efectivos (base + overrides) de todas las claves editables."""
        return {key: getattr(self, key) for key in EDITABLE_KEYS}

    def apply_patch(self, patch: dict[str, Any]) -> dict[str, Any]:
        """Valida y aplica un parche; devuelve las claves realmente cambiadas."""
        validated = validate_patch(patch, self.effective_values())
        changed = {
            key: value for key, value in validated.items() if getattr(self, key) != value
        }
        self.overrides.update(validated)
        return changed

    def persist(self, session_factory: sessionmaker[Session]) -> None:
        """Guarda todas las sobrescrituras actuales en ``user_settings``."""
        session = session_factory()
        try:
            for key in EDITABLE_KEYS:
                if key in self.overrides:
                    row = session.get(UserSettings, key)
                    if row is None:
                        session.add(
                            UserSettings(key=key, value=json.dumps(self.overrides[key]))
                        )
                    else:
                        row.value = json.dumps(self.overrides[key])
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()
