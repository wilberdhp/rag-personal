"""Ejecución programática de las migraciones Alembic en el arranque."""

from __future__ import annotations

import logging
from pathlib import Path

from alembic import command
from alembic.config import Config

from app.core.config import Settings

logger = logging.getLogger(__name__)

# app/db/migrations.py → [0]=db, [1]=app, [2]=services/api.
# En la imagen Docker el paquete se instala en site-packages, pero las
# migraciones se copian junto al WORKDIR (/srv/api/migrations): se prefiere la
# ruta relativa al paquete y, si no existe allí, la relativa al CWD.
_PKG_MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations"
MIGRATIONS_DIR = _PKG_MIGRATIONS if _PKG_MIGRATIONS.exists() else Path.cwd() / "migrations"


def run_migrations(settings: Settings) -> None:
    """Aplica todas las migraciones pendientes (idempotente, online mode)."""
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    cfg.set_main_option("sqlalchemy.url", settings.database_url)
    # Sin alembic.ini: desactivar el logging config de fileConfig en env.py
    cfg.attributes["configure_logger"] = False
    command.upgrade(cfg, "head")
    logger.info("Migraciones aplicadas hasta 'head'")
