# Personal Knowledge AI — imagen del backend (FastAPI + SQLite + cliente Qdrant)
#
# Incluye Tesseract (spa/eng) y Poppler para las funciones de OCR y visión de la
# Fase 4. La aplicación aplica sus migraciones automáticamente al arrancar
# (app.db.init_db crea los directorios de datos y ejecuta Alembic).
#
# Construcción (desde la raíz del repo):
#   docker build -t pkai-api services/api
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv/api

# OCR y visión (Fase 4): tesseract con idiomas es/en y poppler para PDF→imagen.
# curl se usa solo para el HEALTHCHECK.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        tesseract-ocr tesseract-ocr-spa tesseract-ocr-eng poppler-utils curl \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml ./
COPY app ./app
COPY migrations ./migrations

RUN pip install --no-cache-dir .

# Usuario sin privilegios; los datos (SQLite, PDF procesados, imágenes extraídas,
# temporales) viven en /data, montado como volumen por docker compose.
RUN useradd --system --uid 1000 pkai \
    && mkdir -p /data \
    && chown -R pkai:pkai /data /srv/api
USER pkai

ENV PKAI_DATA_DIR=/data

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/api/v1/health || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
