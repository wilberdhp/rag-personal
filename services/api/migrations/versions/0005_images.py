"""Multimodal (Fase 6, §12): image_assets con OCR, descripción de visión y origen.

Revision ID: 0005_images
Revises: 0004_obsidian
Create Date: Fase 6 — análisis multimodal
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0005_images"
down_revision = "0004_obsidian"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "image_assets",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("document_id", sa.String(32), nullable=False),
        sa.Column("rel_path", sa.String(1024), nullable=False),
        sa.Column("thumbnail_path", sa.String(1024), nullable=True),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("page", sa.Integer(), nullable=True),
        sa.Column("location", sa.String(128), nullable=True),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("ocr_text", sa.Text(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("description_model", sa.String(128), nullable=True),
        sa.Column("analyzed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("document_id", "rel_path", name="uq_image_asset_path"),
    )
    op.create_index("ix_image_assets_document", "image_assets", ["document_id"])


def downgrade() -> None:
    op.drop_index("ix_image_assets_document", table_name="image_assets")
    op.drop_table("image_assets")
