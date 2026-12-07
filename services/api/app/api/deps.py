"""Dependencias comunes de FastAPI (configuración, motor, sesiones y worker)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.ingestion.worker import IngestionWorker


def get_app_settings(request: Request) -> Settings:
    """Configuración creada en ``create_app`` y guardada en ``app.state``."""
    return request.app.state.settings


def get_db_engine(request: Request) -> Engine:
    return request.app.state.engine


def get_session_factory(request: Request) -> sessionmaker[Session]:
    """Fábrica de sesiones (para escrituras con commit explícito + encolado)."""
    return request.app.state.session_factory


def get_ingestion_worker(request: Request) -> IngestionWorker:
    return request.app.state.worker


def get_db_session(request: Request) -> Iterator[Session]:
    """Sesión de base de datos por petición (commit automático al salir)."""
    session = request.app.state.session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
EngineDep = Annotated[Engine, Depends(get_db_engine)]
DbSession = Annotated[Session, Depends(get_db_session)]
SessionFactoryDep = Annotated[sessionmaker[Session], Depends(get_session_factory)]
WorkerDep = Annotated[IngestionWorker, Depends(get_ingestion_worker)]
