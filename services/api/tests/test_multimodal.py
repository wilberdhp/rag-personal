"""Pruebas del análisis multimodal (Fase 6, §12): OCR, imágenes, visión y límites."""

from __future__ import annotations

import io
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from app.ingestion.service import create_reindex_job, import_file, process_job
from app.main import create_app
from app.vision.images import ImageError, extract_images_from_pdf, import_image_file
from app.vision.ocr import clean_ocr_text, ocr_available, ocr_image_file
from app.vision.service import VisionService, VisionUnavailableError, probe_multimodal
from tests.test_indexing import indexed_mocks  # noqa: F401 (fixture de pytest)

OCR_SENTENCE = "QUANTUM PHYSICS PAGE 42"


def _text_png(path: Path, *, size: int = 640, label: str = OCR_SENTENCE) -> Path:
    """PNG blanco con texto negro grande (legible por tesseract)."""
    image = Image.new("RGB", (size, size // 2), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", max(24, size // 14)
    )
    draw.text((20, size // 4), label, fill="black", font=font)
    image.save(path, format="PNG")
    return path


def _image_pdf(path: Path, images: list[Path], *, text: bool = True) -> Path:
    """PDF con texto opcional y una imagen incrustada por página."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    pdf = canvas.Canvas(str(path), pagesize=A4)
    pdf.setTitle("Documento con imágenes")
    for index, image_path in enumerate(images):
        if text:
            pdf.setFont("Helvetica", 11)
            pdf.drawString(60, 800, "Texto de referencia del documento.")
        pdf.drawImage(str(image_path), 100, 300, width=300, height=200)
        pdf.showPage()
    pdf.save()
    return path


def _scanned_pdf(path: Path, png: Path) -> Path:
    """PDF 'escaneado': una única imagen a página completa, sin capa de texto."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    pdf = canvas.Canvas(str(path), pagesize=A4)
    pdf.setTitle("Escaneo")
    pdf.drawImage(str(png), 0, 0, width=A4[0], height=A4[1])
    pdf.showPage()
    pdf.save()
    return path


def _process_all(app) -> None:
    from sqlalchemy import select

    from app.models import IngestionJob

    with app.state.session_factory() as session:
        jobs = session.execute(
            select(IngestionJob).where(IngestionJob.status == "queued")
        ).scalars().all()
        ids = [job.id for job in jobs]
    for job_id in ids:
        with app.state.session_factory() as session:
            process_job(session, app.state.settings, job_id)
            session.commit()


@pytest.fixture()
def no_worker(monkeypatch):
    monkeypatch.setattr(
        "app.main.IngestionWorker.recover_and_start", lambda self: [], raising=True
    )
    monkeypatch.setattr(
        "app.ingestion.worker.IngestionWorker.enqueue",
        lambda self, job_id, document_id=None: None,
        raising=True,
    )


# --- OCR -------------------------------------------------------------------


def test_ocr_available_with_installed_language(test_settings) -> None:
    assert ocr_available(test_settings) is True
    from app.vision import ocr as ocr_module

    assert "eng" in ocr_module.available_languages()


def test_ocr_image_file_extracts_text(test_settings, tmp_path: Path) -> None:
    png = _text_png(tmp_path / "texto.png")
    text = ocr_image_file(png, test_settings)
    assert "quantum" in text.lower()


def test_clean_ocr_text_normalizes() -> None:
    assert clean_ocr_text("  Hola \n\n\n mundo  \n\n") == "Hola\nmundo"


def test_ocr_disabled_is_honest(test_settings) -> None:
    from app.core.config import Settings

    disabled = test_settings.model_copy(update={"ocr_enabled": False})
    assert ocr_available(disabled) is False


# --- imágenes: subida y extracción de PDF ----------------------------------


def test_import_image_file_copies_original(test_settings, tmp_path: Path) -> None:
    png = _text_png(tmp_path / "fig.png")
    doc_dir = test_settings.data_dir / "documents" / "doc1"
    doc_dir.mkdir(parents=True)
    image = import_image_file(png, doc_dir, "fig.png", test_settings.data_dir)
    assert image.source == "upload" and image.width == 640
    assert (test_settings.data_dir / image.rel_path).exists()
    assert image.rel_path.startswith("documents/doc1/")


def test_import_image_rejects_non_image(test_settings, tmp_path: Path) -> None:
    doc_dir = test_settings.data_dir / "documents" / "doc1"
    doc_dir.mkdir(parents=True)
    fake = tmp_path / "no.png"
    fake.write_text("no soy una imagen", encoding="utf-8")
    with pytest.raises(ImageError):
        import_image_file(fake, doc_dir, "no.png", test_settings.data_dir)


def test_extract_images_from_pdf_records_page_and_location(
    test_settings, tmp_path: Path
) -> None:
    png = _text_png(tmp_path / "img.png", size=320)
    pdf = _image_pdf(tmp_path / "doc.pdf", [png])
    images = extract_images_from_pdf(
        pdf, test_settings.data_dir / "documents" / "d" / "images",
        data_dir=test_settings.data_dir,
    )
    assert len(images) == 1
    assert images[0].page == 1
    assert images[0].location is not None  # coordenadas del rectángulo (§12.6)
    assert (test_settings.data_dir / images[0].rel_path).exists()


def test_extract_images_respects_limit(test_settings, tmp_path: Path) -> None:
    png_a = _text_png(tmp_path / "a.png", size=320)
    png_b = _text_png(tmp_path / "b.png", size=320, label="SEGUNDA IMAGEN")
    pdf = _image_pdf(tmp_path / "doc.pdf", [png_a, png_b])
    images = extract_images_from_pdf(
        pdf, test_settings.data_dir / "i", max_images=1, data_dir=test_settings.data_dir
    )
    assert len(images) == 1


def test_extract_images_skips_tiny_icons(test_settings, tmp_path: Path) -> None:
    big = _text_png(tmp_path / "big.png", size=320)
    icon = _text_png(tmp_path / "icon.png", size=60, label="x")
    pdf = _image_pdf(tmp_path / "doc.pdf", [big, icon])
    images = extract_images_from_pdf(
        pdf, test_settings.data_dir / "i", data_dir=test_settings.data_dir
    )
    assert len(images) == 1  # el icono de 60 px se descarta


def test_text_only_pdf_has_no_images(test_settings, tmp_path: Path) -> None:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    path = tmp_path / "texto.pdf"
    pdf = canvas.Canvas(str(path), pagesize=A4)
    pdf.setFont("Helvetica", 12)
    pdf.drawString(60, 700, "Solo texto, sin imágenes.")
    pdf.showPage()
    pdf.save()
    images = extract_images_from_pdf(
        path, test_settings.data_dir / "i", data_dir=test_settings.data_dir
    )
    assert images == []


# --- pipeline de ingesta multimodal ----------------------------------------


def test_scanned_pdf_gets_ocr_and_indexes(test_settings, tmp_path: Path, no_worker) -> None:
    png = _text_png(tmp_path / "scan.png")
    pdf = _scanned_pdf(tmp_path / "escaneado.pdf", png)
    app = create_app(test_settings)
    with app.state.session_factory() as session:
        document, _ = import_file(session, test_settings, filename="escaneado.pdf", source=pdf)
        session.commit()
        document_id = document.id
    _process_all(app)

    from sqlalchemy import select

    from app.models import Chunk, Document, IngestionJob

    with app.state.session_factory() as session:
        document = session.get(Document, document_id)
        assert document.status == "processed"
        chunks = session.execute(
            select(Chunk).where(Chunk.document_id == document_id)
        ).scalars().all()
        full = "\n".join(chunk.content for chunk in chunks)
        assert "quantum" in full.lower()  # el OCR alimenta el RAG (§12)
        job = session.execute(
            select(IngestionJob).where(IngestionJob.document_id == document_id)
        ).scalars().first()
        assert "OCR aplicado a 1" in (job.detail or "")


def test_uploaded_image_pipeline(test_settings, tmp_path: Path, no_worker, indexed_mocks) -> None:
    png = _text_png(tmp_path / "figura.png")
    app = create_app(test_settings)
    with app.state.session_factory() as session:
        document, _ = import_file(session, test_settings, filename="figura.png", source=png)
        assert document.format == "image"
        session.commit()
        document_id = document.id
    _process_all(app)

    from sqlalchemy import select

    from app.models import Chunk, Document, ImageAsset

    with app.state.session_factory() as session:
        document = session.get(Document, document_id)
        assert document.status == "indexed"  # indexed_mocks activos
        assets = session.execute(
            select(ImageAsset).where(ImageAsset.document_id == document_id)
        ).scalars().all()
        assert len(assets) == 1 and assets[0].source == "upload"
        assert "quantum" in (assets[0].ocr_text or "").lower()
        chunks = session.execute(
            select(Chunk).where(Chunk.document_id == document_id)
        ).scalars().all()
        assert any("Imagen:" in chunk.content for chunk in chunks)


def test_image_reindex_regenerates_assets(test_settings, tmp_path: Path, no_worker) -> None:
    png = _text_png(tmp_path / "figura.png")
    app = create_app(test_settings)
    with app.state.session_factory() as session:
        document, _ = import_file(session, test_settings, filename="figura.png", source=png)
        session.commit()
        document_id = document.id
    _process_all(app)
    with app.state.session_factory() as session:
        create_reindex_job(session, test_settings, document_id)
        session.commit()
    _process_all(app)

    from sqlalchemy import func, select

    from app.models import ImageAsset

    with app.state.session_factory() as session:
        count = session.execute(
            select(func.count()).select_from(ImageAsset).where(ImageAsset.document_id == document_id)
        ).scalar_one()
        assert count == 1  # sin duplicados tras el reprocesado


def test_pdf_with_embedded_image_persists_asset(
    test_settings, tmp_path: Path, no_worker
) -> None:
    png = _text_png(tmp_path / "img.png", size=320)
    pdf = _image_pdf(tmp_path / "con-imagenes.pdf", [png])
    app = create_app(test_settings)
    with app.state.session_factory() as session:
        document, _ = import_file(session, test_settings, filename="con-imagenes.pdf", source=pdf)
        session.commit()
        document_id = document.id
    _process_all(app)

    from sqlalchemy import select

    from app.models import Document, ImageAsset, IngestionJob

    with app.state.session_factory() as session:
        document = session.get(Document, document_id)
        assert document.status == "processed"
        job = session.execute(
            select(IngestionJob).where(IngestionJob.document_id == document_id)
        ).scalars().first()
        assert "1 imagen(es) extraída(s)" in (job.detail or "")
        assets = session.execute(
            select(ImageAsset).where(ImageAsset.document_id == document_id)
        ).scalars().all()
        assert len(assets) == 1
        assert assets[0].source == "pdf-embedded" and assets[0].page == 1


# --- servicio de visión (Gemma 4 Vision, §12) -------------------------------


def _vision_client(answer: str = "La imagen muestra un diagrama del átomo.") -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["images"] and isinstance(body["images"][0], str)
        return httpx.Response(200, json={"response": answer})

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_vision_service_analyzes_with_mock(test_settings, tmp_path: Path) -> None:
    settings = test_settings.model_copy(update={"vision_model": "gemma3:4b"})
    service = VisionService(settings, client=_vision_client())
    answer = service.analyze(_text_png(tmp_path / "img.png"), kind="describe")
    assert "átomo" in answer


def test_vision_service_honest_errors(test_settings, tmp_path: Path) -> None:
    # sin modelo configurado
    service = VisionService(test_settings, client=_vision_client())
    with pytest.raises(VisionUnavailableError, match="vision_model"):
        service.analyze(_text_png(tmp_path / "img.png"))
    # modelo configurado pero Ollama falla
    failing = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(500)))
    broken = VisionService(
        test_settings.model_copy(update={"vision_model": "gemma3:4b"}), client=failing
    )
    with pytest.raises(VisionUnavailableError):
        broken.analyze(_text_png(tmp_path / "img.png"))


def test_probe_multimodal_reports_real_compatibility(test_settings) -> None:
    """Con Ollama caído: informe honesto y estrategia de reserva (§12)."""
    probe = probe_multimodal(test_settings)
    assert probe.ollama_version is None
    assert any("no accesible" in note for note in probe.notes)
    assert "OCR" in probe.fallback_strategy


def test_probe_multimodal_detects_models_and_dimensions(test_settings) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": "0.5.7"})
        if request.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={"models": [{"name": "gemma3:4b"}, {"name": "nomic-embed-text"}]},
            )
        if request.url.path == "/api/embed":
            return httpx.Response(200, json={"embeddings": [[0.1] * 768]})
        return httpx.Response(404)

    probe = probe_multimodal(
        test_settings, client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    assert probe.ollama_version == "0.5.7"
    assert "gemma3:4b" in probe.vision_models
    assert probe.embed_test_ok is True and probe.embed_dimensions == 768


# --- API de imágenes ---------------------------------------------------------


def _import_image(app, png: Path) -> str:
    with app.state.session_factory() as session:
        document, _ = import_file(session, app.state.settings, filename="figura.png", source=png)
        session.commit()
        return document.id


def test_images_api_list_file_thumbnail(test_settings, tmp_path: Path, no_worker) -> None:
    png = _text_png(tmp_path / "figura.png")
    app = create_app(test_settings)
    document_id = _import_image(app, png)
    _process_all(app)

    with TestClient(app) as client:
        images = client.get(f"/api/v1/images/documents/{document_id}").json()
        assert len(images) == 1
        image_id = images[0]["id"]
        assert images[0]["page"] is None and images[0]["source"] == "upload"

        original = client.get(f"/api/v1/images/{image_id}/file")
        assert original.status_code == 200 and original.headers["content-type"].startswith("image/png")

        thumb = client.get(f"/api/v1/images/{image_id}/thumbnail")
        assert thumb.status_code == 200 and thumb.headers["content-type"] == "image/jpeg"
        with Image.open(io.BytesIO(thumb.content)) as thumb_img:
            assert max(thumb_img.size) <= 320

        # segunda petición sirve la miniatura ya persistida
        assert client.get(f"/api/v1/images/{image_id}/thumbnail").status_code == 200


def test_analyze_endpoint_saves_description(test_settings, tmp_path: Path, no_worker, monkeypatch) -> None:
    png = _text_png(tmp_path / "figura.png")
    settings = test_settings.model_copy(update={"vision_model": "gemma3:4b"})
    app = create_app(settings)
    document_id = _import_image(app, png)
    _process_all(app)
    monkeypatch.setattr(
        "app.vision.service.VisionService.analyze",
        lambda self, path, kind="describe", question=None: "Gráfico de barras de energía cinética.",
    )

    with TestClient(app) as client:
        image_id = client.get(f"/api/v1/images/documents/{document_id}").json()[0]["id"]
        result = client.post(f"/api/v1/images/{image_id}/analyze", json={"question": ""}).json()
        assert result["saved_as_description"] is True
        assert "barras" in result["answer"]

        from sqlalchemy import select

        from app.models import ImageAsset

        with app.state.session_factory() as session:
            asset = session.execute(
                select(ImageAsset).where(ImageAsset.id == image_id)
            ).scalar_one()
            assert "barras" in asset.description


def test_analyze_endpoint_503_without_vision(test_settings, tmp_path: Path, no_worker) -> None:
    png = _text_png(tmp_path / "figura.png")
    app = create_app(test_settings)  # vision_model None por defecto
    document_id = _import_image(app, png)
    _process_all(app)
    with TestClient(app) as client:
        image_id = client.get(f"/api/v1/images/documents/{document_id}").json()[0]["id"]
        response = client.post(f"/api/v1/images/{image_id}/analyze", json={})
        assert response.status_code == 503
        assert "vision_model" in response.json()["detail"]


def test_multimodal_probe_endpoint(test_settings, no_worker) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        data = client.get("/api/v1/system/multimodal").json()
        assert data["ollama_version"] is None  # Ollama caído: honesto
        assert "OCR" in data["fallback_strategy"]


def test_multimodal_settings_editable(test_settings, no_worker) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        response = client.put(
            "/api/v1/settings",
            json={"values": {"ocr_max_pages": 5, "vision_max_images_analyzed": 3}},
        )
        assert response.status_code == 200
        assert client.get("/api/v1/settings").json()["values"]["ocr_max_pages"] == 5
