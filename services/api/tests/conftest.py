"""Configuración común de pruebas: settings aislados, app con worker y ficheros de prueba.

Los tests apuntan a puertos cerrados para verificar el comportamiento de
degradación cuando Ollama/Qdrant no están disponibles. Las respuestas reales
de Ollama/Qdrant se simulan con ``httpx.MockTransport``.

La Fase 2 añade generadores de documentos de prueba: Markdown nativo y PDF
creado con reportlab (dev-dependency). El `client` ejecuta el lifespan, así
que el worker de ingesta real procesa los trabajos encolados.
"""

from __future__ import annotations

import time
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

SPANISH_TEXT = (
    "La física estudia la materia, la energía y sus interacciones. "
    "Este tema es muy importante para el examen y sobre todo para la práctica. "
    "Los conceptos de este capítulo se apoyan en la teoría vista en clase. "
    "Por ejemplo, la energía cinética depende de la masa y de la velocidad al cuadrado. "
    "En resumen, con estos ejemplos y ejercicios el estudiante puede practicar los conceptos. "
    "Donde la materia se organiza, aparecen las propiedades de los sistemas físicos. "
)


@pytest.fixture()
def test_settings(tmp_path) -> Settings:
    """Configuración aislada: datos en tmp_path y servicios no disponibles."""
    return Settings(
        environment="dev",
        data_dir=tmp_path / "data",
        ollama_url="http://127.0.0.1:59991",
        qdrant_url="http://127.0.0.1:59992",
        service_timeout_seconds=0.3,
        _env_file=None,  # no leer el .env real durante las pruebas
    )


@pytest.fixture()
def app(test_settings):
    """App con configuración aislada (sin lifespan; úsalo para tocar el estado)."""
    return create_app(test_settings)


@pytest.fixture()
def client(app) -> TestClient:
    """Cliente de pruebas con lifespan: arranca y para el worker de ingesta."""
    with TestClient(app) as test_client:
        yield test_client


# --- Generadores de documentos de prueba (Fase 2) --------------------------


@pytest.fixture()
def make_markdown(tmp_path) -> Callable[..., object]:
    """Crea un .md con encabezados, párrafos, tabla y código."""

    def _make(name: str = "apuntes.md", content: str | None = None) -> object:
        path = tmp_path / name
        if content is None:
            content = (
                "# Física clásica\n\n"
                + SPANISH_TEXT * 2
                + "\n\n## Cinemática\n\n"
                + SPANISH_TEXT * 3
                + "\n\n| Magnitud | Símbolo | Unidad |\n|---|---|---|\n"
                "| Velocidad | v | m/s |\n| Aceleración | a | m/s² |\n\n"
                "```python\nv = dx / dt\n```\n\n"
                + SPANISH_TEXT
            )
        path.write_text(content, encoding="utf-8")
        return path

    return _make


@pytest.fixture()
def make_pdf(tmp_path) -> Callable[..., object]:
    """Crea un PDF válido con reportlab: título, autor, encabezado y texto español."""

    def _make(name: str = "libro.pdf", pages: int = 2) -> object:
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas

        path = tmp_path / name
        pdf = canvas.Canvas(str(path), pagesize=A4)
        pdf.setTitle("Guía de física")
        pdf.setAuthor("Prof. García")
        for page in range(pages):
            pdf.setFont("Helvetica-Bold", 16)
            pdf.drawString(60, 780, "La energía y la materia" if page == 0 else "Ejercicios")
            pdf.setFont("Helvetica", 11)
            y = 750
            for _ in range(18):
                pdf.drawString(60, y, SPANISH_TEXT)
                y -= 16
            pdf.showPage()
        pdf.save()
        return path

    return _make


@pytest.fixture()
def make_corrupt_pdf(tmp_path) -> Callable[[], object]:
    """Crea un archivo .pdf que no es un PDF válido (dañado)."""

    def _make(name: str = "roto.pdf") -> object:
        path = tmp_path / name
        path.write_bytes(b"esto no es un pdf, solo bytes arbitrarios " * 50)
        return path

    return _make


# --- Utilidades de espera (worker asíncrono) --------------------------------


def wait_document_status(client: TestClient, document_id: str, timeout: float = 15.0) -> dict:
    """Espera a que el documento termine de procesarse (processed o error)."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        response = client.get(f"/api/v1/documents/{document_id}")
        if response.status_code == 200 and response.json()["status"] in ("processed", "error"):
            return response.json()
        time.sleep(0.05)
    raise AssertionError(f"Timeout esperando el procesamiento de {document_id}")


def wait_job_status(client: TestClient, job_id: str, timeout: float = 15.0) -> dict:
    """Espera a que un trabajo termine (completed, error o cancelled)."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        response = client.get(f"/api/v1/ingestion/jobs/{job_id}")
        if response.status_code == 200 and response.json()["status"] in (
            "completed",
            "error",
            "cancelled",
        ):
            return response.json()
        time.sleep(0.05)
    raise AssertionError(f"Timeout esperando el trabajo {job_id}")
