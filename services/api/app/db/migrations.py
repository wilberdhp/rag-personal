"""Ejecución programática de las migraciones Alembic en el arranque."""

from __future__ import annotations

import logging
from pathlib import Path

from alembic import command
from alembic.config import Config

from app.core.config import Settings

logger = logging.getLogger(__name__)

# app/db/migrations.py → [0]=db, [1]=app, [2]=services/api
MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"


def run_migrations(settings: Settings) -> None:
    """Aplica todas las migraciones pendientes (idempotente, online mode)."""
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    cfg.set_main_option("sqlalchemy.url", settings.database_url)
    # Sin alembic.ini: desactivar el logging config de fileConfig en env.py
    cfg.attributes["configure_logger"] = False
    command.upgrade(cfg, "head")
    logger.info("Migraciones aplicadas hasta 'head'")
