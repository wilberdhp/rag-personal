"""Integración con Obsidian (Fase 5): obsidian_vault y obsidian_notes.

Revision ID: 0004_obsidian
Revises: 0003_user_settings
Create Date: Fase 5 — integración con Obsidian
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0004_obsidian"
down_revision = "0003_user_settings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "obsidian_vault",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("path", sa.String(1024), nullable=False),
        sa.Column("name", sa.String(256), nullable=False),
        sa.Column("drafts_dir", sa.String(512), nullable=False),
        sa.Column("include_dirs", sa.JSON(), nullable=False),
        sa.Column("exclude_dirs", sa.JSON(), nullable=False),
        sa.Column("auto_sync", sa.Boolean(), nullable=False),
        sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_sync_summary", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "obsidian_notes",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("document_id", sa.String(32), nullable=False),
        sa.Column("rel_path", sa.String(1024), nullable=False),
        sa.Column("title", sa.String(512), nullable=True),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("links", sa.JSON(), nullable=False),
        sa.Column("headings", sa.JSON(), nullable=False),
        sa.Column("frontmatter", sa.JSON(), nullable=False),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("document_id", name="uq_obsidian_note_document"),
    )
    op.create_index("ix_obsidian_notes_document", "obsidian_notes", ["document_id"])
    op.create_index("ix_obsidian_notes_rel_path", "obsidian_notes", ["rel_path"])


def downgrade() -> None:
    op.drop_index("ix_obsidian_notes_rel_path", table_name="obsidian_notes")
    op.drop_index("ix_obsidian_notes_document", table_name="obsidian_notes")
    op.drop_table("obsidian_notes")
    op.drop_table("obsidian_vault")
