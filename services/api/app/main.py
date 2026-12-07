"""Punto de entrada de la API de Personal Knowledge AI.

Arranque en desarrollo (desde ``services/api``):

    uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

Documentación interactiva: http://127.0.0.1:8000/docs

El lifespan arranca el worker de ingesta (Fase 2) con recuperación de la cola
persistente; al cerrar, los trabajos en cola quedan en SQLite y se retoman al
reiniciar (sección 18 de la especificación).
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.requests import Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import StarletteHTTPException

from app.api.routes import chat, documents, evaluation, graph, health, images, ingestion, maintenance, search, study, system
from app.api.routes import obsidian as obsidian_routes
from app.api.routes import settings as settings_routes
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.core.runtime import RuntimeConfig
from app.db.init_db import init_database
from app.ingestion.worker import IngestionWorker
from app.obsidian.watcher import ObsidianWatcher
from app.rag.generation.chat_service import ChatService
from app.rag.retrieval.search_service import SearchService

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Fábrica de la aplicación (permite tests con configuración aislada)."""
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    engine, session_factory = init_database(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        worker = IngestionWorker(app.state.settings, app.state.session_factory)
        app.state.worker = worker
        recovered = worker.recover_and_start()
        logger.info("Worker de ingesta iniciado (%d trabajo(s) en cola)", len(recovered))
        # Vigilancia de la bóveda Obsidian (Fase 5): sondeo barato por hashes;
        # se auto-desactiva si no hay bóveda configurada o auto_sync está apagado.
        watcher = ObsidianWatcher(
            app.state.session_factory, app.state.settings, on_job_queued=worker.enqueue
        )
        app.state.obsidian_watcher = watcher
        watcher.start()
        try:
            yield
        finally:
            watcher.stop()
            worker.shutdown()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "API local para la biblioteca de conocimiento personal, el RAG con "
            "Ollama/Qdrant y las herramientas de estudio. Aplicación de un solo "
            "propietario, enlazada a localhost; sin servicios en la nube."
        ),
        docs_url="/docs",
        lifespan=lifespan,
    )

    # --- Configuración en tiempo de ejecución (Fase 4, §20) ---
    # El RuntimeConfig superpone las sobrescrituras persistidas en user_settings
    # al Settings del .env; los servicios lo leen de forma dinámica.
    runtime = RuntimeConfig(settings)
    runtime.load_overrides(session_factory)
    if runtime.overrides:
        logger.info("Configuración de usuario aplicada: %s", ", ".join(sorted(runtime.overrides)))

    app.state.settings = runtime
    app.state.engine = engine
    app.state.session_factory = session_factory

    # --- Servicios del motor RAG (Fase 3) ---
    # Los transportes pueden sustituirse en pruebas sobrescribiendo estos
    # atributos de app.state (contratos estables de la especificación §5).
    def rebuild_rag_services() -> None:
        """Reconstruye búsqueda y chat con la configuración efectiva actual."""
        search_service = SearchService(runtime, session_factory)
        app.state.search_service = search_service
        app.state.chat_service = ChatService(runtime, session_factory, search_service)

    rebuild_rag_services()
    app.state.rebuild_rag_services = rebuild_rag_services

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    api_v1 = APIRouter(prefix="/api/v1")
    api_v1.include_router(health.router)
    api_v1.include_router(system.router)
    api_v1.include_router(settings_routes.router)
    api_v1.include_router(obsidian_routes.router)
    api_v1.include_router(study.router)
    api_v1.include_router(graph.router)
    api_v1.include_router(maintenance.router)
    api_v1.include_router(evaluation.router)
    api_v1.include_router(images.router)
    api_v1.include_router(documents.router)
    api_v1.include_router(ingestion.router)
    api_v1.include_router(search.router)
    api_v1.include_router(chat.router)
    app.include_router(api_v1)

    @app.get("/", tags=["meta"], summary="Información básica de la API")
    async def root() -> dict[str, str]:
        return {
            "name": settings.app_name,
            "version": settings.app_version,
            "docs": "/docs",
            "health": "/api/v1/health",
        }

    logger.info(
        "API creada (env=%s, data_dir=%s, ollama=%s, qdrant=%s)",
        settings.environment,
        settings.data_dir,
        settings.ollama_url,
        settings.qdrant_url,
    )
    _register_error_handlers(app)
    return app



def _register_error_handlers(app: FastAPI) -> None:
    """Manejo de fallos (Fase 9, §21): sobre de error consistente.

    Mantiene la clave ``detail`` por compatibilidad y añade ``error``
    (código + mensaje) para el frontend. Los errores no controlados se
    registran completos en el log y nunca devuelven la traza al cliente.
    """

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        # ``detail`` se conserva tal cual (str o dict, contrato previo); ``error``
        # añade el sobre consistente código+mensaje para el frontend.
        message = exc.detail if isinstance(exc.detail, str) else "Error en la petición."
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail, "error": {"code": exc.status_code, "message": message}},
        )

    @app.exception_handler(Exception)
    async def unhandled_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Error no controlado en %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={
                "detail": "Error interno no esperado (registrado en el log del servidor).",
                "error": {"code": 500, "message": "Error interno no esperado (registrado en el log del servidor)."},
            },
        )

app = create_app()
