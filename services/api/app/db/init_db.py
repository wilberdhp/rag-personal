"""Creación del árbol de datos y de la base de datos SQLite.

Fase 1: motor SQLite con WAL y árbol de directorios de datos.
Fase 2: el esquema se aplica con migraciones Alembic (regla de desarrollo nº 19);
nunca se usan ``create_all`` para tablas de dominio.
"""

from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.db.base import build_engine, build_sessionmaker
from app.db.migrations import run_migrations

logger = logging.getLogger(__name__)

# Directorios de datos definidos en la especificación (sección 6)
DATA_SUBDIRS = (
    "documents",
    "processed",
    "extracted-images",
    "temporary",
    "backups",
    "metadata",
)


def ensure_data_dirs(settings: Settings) -> Path:
    """Crea el árbol de directorios de datos si no existe y devuelve la raíz."""
    for sub in DATA_SUBDIRS:
        (settings.data_dir / sub).mkdir(parents=True, exist_ok=True)
    return settings.data_dir


def init_database(settings: Settings) -> tuple[Engine, sessionmaker[Session]]:
    """Migra el esquema, activa WAL y devuelve ``(engine, sessionmaker)``."""
    ensure_data_dirs(settings)
    db_path = settings.database_path
    db_path.parent.mkdir(parents=True, exist_ok=True)

    run_migrations(settings)

    engine = build_engine(settings.database_url)
    with engine.connect() as conn:
        # WAL: lecturas concurrentes sin bloquear escrituras (uso local diario)
        conn.execute(text("PRAGMA journal_mode=WAL"))
        conn.commit()

    logger.info("Base de datos lista en %s", db_path)
    return engine, build_sessionmaker(engine)
