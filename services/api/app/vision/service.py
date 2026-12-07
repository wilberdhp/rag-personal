"""Servicio de visión con Ollama (Fase 6, §12: servicio independiente).

Analiza imágenes con un modelo de visión (``PKAI_VISION_MODEL``, p. ej.
``gemma3:4b`` o ``llava``) mediante ``POST /api/generate`` con la imagen en
base64 y una pregunta (descripción general, diagrama, gráfico o tabla).

Incluye ``probe_multimodal`` (§12 "verificar la compatibilidad real"): consulta
la versión de Ollama, los modelos instalados y prueba una llamada real de
embeddings para informar de dimensiones y modalidades admitidas — sin asumir
que existe un espacio vectorial común texto-imagen. Si no es compatible, la
estrategia funcional queda en OCR + descripciones textuales (§12).

Todos los fallos se traducen a ``VisionUnavailableError``: la aplicación sigue
funcionando con OCR y metadatos cuando Ollama no está accesible.
"""

from __future__ import annotations

import base64
import io
import logging

import httpx
from pydantic import BaseModel

from app.core.config import Settings

logger = logging.getLogger(__name__)


class VisionUnavailableError(Exception):
    """Ollama no accesible, el modelo de visión no existe o falló."""


# Prompts por tipo de análisis (§12: imágenes, diagramas, gráficos, tablas)
PROMPTS: dict[str, str] = {
    "describe": (
        "Describe esta imagen de forma fiel y concisa. Si contiene texto, "
        "transcríbelo literalmente. Si es un diagrama, explica sus elementos "
        "y relaciones. Si es un gráfico, indica qué representa y sus valores "
        "aproximados. Si es una tabla, transcribe su contenido en Markdown. "
        "No inventes información que no esté en la imagen. Responde en español."
    ),
    "diagram": (
        "Analiza este diagrama: ¿qué estructuras aparecen y qué relación existe "
        "entre sus elementos? Enumera los componentes y las flechas o conexiones "
        "que los unen. No inventes nada. Responde en español."
    ),
    "chart": (
        "Explícame este gráfico: tipo, ejes, series, valores aproximados y la "
        "conclusión principal que se puede extraer. No inventes datos. "
        "Responde en español."
    ),
    "table": (
        "¿Qué información aporta esta tabla? Transcríbela en formato Markdown "
        "y resume su contenido en dos frases. No inventes celdas. Responde en español."
    ),
}


def prepare_image_payload(path, *, max_side: int = 1024, quality: int = 80) -> str:
    """Carga la imagen, la reduce (límite de RAM/ancho de banda) y la codifica."""
    from PIL import Image

    with Image.open(path) as image:
        image = image.convert("RGB")
        if max(image.size) > max_side:
            image.thumbnail((max_side, max_side))
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=quality)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


class VisionService:
    """Análisis de imágenes vía Ollama ``/api/generate`` (independiente del chat)."""

    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        self._settings = settings
        self._client = client or httpx.Client(timeout=120.0)

    def analyze(self, image_path, *, kind: str = "describe", question: str | None = None) -> str:
        """Analiza la imagen; devuelve el texto del modelo o lanza VisionUnavailableError."""
        model = self._settings.vision_model
        if not model:
            raise VisionUnavailableError(
                "No hay modelo de visión configurado (ajuste «vision_model» en Configuración)."
            )
        prompt = question.strip() if question and question.strip() else PROMPTS.get(kind, PROMPTS["describe"])
        try:
            payload = prepare_image_payload(image_path)
        except Exception as exc:
            raise VisionUnavailableError(f"No se pudo leer la imagen: {type(exc).__name__}") from exc
        try:
            response = self._client.post(
                f"{self._settings.ollama_url}/api/generate",
                json={
                    "model": model,
                    "prompt": prompt,
                    "images": [payload],
                    "stream": False,
                    "options": {"temperature": 0.2},
                },
            )
            response.raise_for_status()
            text = str(response.json().get("response", "")).strip()
        except Exception as exc:
            raise VisionUnavailableError(
                f"El modelo de visión «{model}» no está disponible ({type(exc).__name__})."
            ) from exc
        if not text:
            raise VisionUnavailableError("El modelo de visión devolvió una respuesta vacía.")
        return text


class MultimodalProbe(BaseModel):
    """Informe real de compatibilidad multimodal (§12); nada inventado."""

    ollama_version: str | None = None
    vision_models: list[str] = []
    vision_model_configured: str | None = None
    embedding_models: list[str] = []
    embed_test_ok: bool = False
    embed_dimensions: int | None = None
    shared_text_image_space: bool = False
    fallback_strategy: str = "OCR + descripciones textuales indexadas con embeddings de texto"
    notes: list[str] = []


def probe_multimodal(settings: Settings, client: httpx.Client | None = None) -> MultimodalProbe:
    """Comprueba versión, modelos y API de embeddings de Ollama realmente (§12)."""
    probe = MultimodalProbe(vision_model_configured=settings.vision_model)
    http = client or httpx.Client(timeout=10.0)
    try:
        version = http.get(f"{settings.ollama_url}/api/version")
        version.raise_for_status()
        probe.ollama_version = str(version.json().get("version"))
    except Exception as exc:
        probe.notes.append(f"Ollama no accesible: {type(exc).__name__}")
        return probe

    try:
        tags = http.get(f"{settings.ollama_url}/api/tags")
        tags.raise_for_status()
        models = [m.get("name", "") for m in tags.json().get("models", [])]
        probe.vision_models = [m for m in models if any(k in m for k in ("llava", "vision", "gemma3", "moondream", "bakllava", "minicpm"))]
        probe.embedding_models = [m for m in models if "embed" in m.lower()]
        if settings.vision_model and settings.vision_model not in models:
            for name in models:
                if name.split(":")[0] == settings.vision_model.split(":")[0]:
                    probe.notes.append(
                        f"El modelo configurado «{settings.vision_model}» no está instalado; "
                        f"sí lo está «{name}»."
                    )
                    break
            else:
                probe.notes.append(f"El modelo de visión «{settings.vision_model}» no está instalado.")
    except Exception as exc:  # pragma: no cover - depende del entorno
        probe.notes.append(f"No se pudo listar modelos: {type(exc).__name__}")

    if probe.embedding_models:
        try:
            embed = http.post(
                f"{settings.ollama_url}/api/embed",
                json={"model": probe.embedding_models[0], "input": "prueba de compatibilidad"},
            )
            embed.raise_for_status()
            vectors = embed.json().get("embeddings") or []
            if vectors and isinstance(vectors[0], list):
                probe.embed_test_ok = True
                probe.embed_dimensions = len(vectors[0])
        except Exception as exc:  # pragma: no cover - depende del entorno
            probe.notes.append(f"Prueba de embeddings fallida: {type(exc).__name__}")

    if not probe.embed_test_ok:
        probe.notes.append(
            "Sin embeddings verificados: la búsqueda conjunto texto-imagen no está "
            "garantizada; se usa la estrategia de reserva (§12)."
        )
    return probe
