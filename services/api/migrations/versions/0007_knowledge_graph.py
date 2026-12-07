"""Mapa de conocimientos (Fase 8, §14/§17): conceptos y relaciones con origen
declarado (structure/obsidian/manual/ai) y estado de aprobación.

Revision ID: 0007_knowledge_graph
Revises: 0006_study
Create Date: Fase 8 — mapa de conocimientos
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0007_knowledge_graph"
down_revision = "0006_study"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "knowledge_concepts",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("name", sa.String(256), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("aliases", sa.JSON(), nullable=False),
        sa.Column("source_refs", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("name", name="uq_concept_name"),
    )
    op.create_table(
        "knowledge_relations",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("source_type", sa.String(20), nullable=False),
        sa.Column("source_id", sa.String(32), nullable=False),
        sa.Column("target_type", sa.String(20), nullable=False),
        sa.Column("target_id", sa.String(32), nullable=False),
        sa.Column("relation_type", sa.String(24), nullable=False),
        sa.Column("origin", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=True),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("model", sa.String(128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "source_type",
            "source_id",
            "target_type",
            "target_id",
            "relation_type",
            name="uq_relation_endpoints",
        ),
    )
    op.create_index(
        "ix_knowledge_relations_source", "knowledge_relations", ["source_type", "source_id"]
    )
    op.create_index(
        "ix_knowledge_relations_target", "knowledge_relations", ["target_type", "target_id"]
    )
    op.create_index("ix_knowledge_relations_status", "knowledge_relations", ["status"])


def downgrade() -> None:
    op.drop_table("knowledge_relations")
    op.drop_table("knowledge_concepts")
