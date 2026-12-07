"""Configuración editable desde la interfaz (Fase 4): tabla user_settings.

Revision ID: 0003_user_settings
Revises: 0002_rag_search
Create Date: Fase 4 — interfaz principal
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003_user_settings"
down_revision = "0002_rag_search"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_settings",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("user_settings")
