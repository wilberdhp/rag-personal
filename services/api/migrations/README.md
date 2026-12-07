"""Migraciones Alembic (esquema de la aplicación).

Se ejecutan programáticamente en el arranque (``app.db.migrations.run_migrations``)
y pueden lanzarse a mano con:

    cd services/api
    .venv/bin/alembic -x db_url=sqlite:///... upgrade head

(nota: ``-x db_url`` opcional; por defecto se usa PKAI_DB_URL o la URL de
configuración). Nueva revisión: ``alembic revision -m "..."``.
"""
