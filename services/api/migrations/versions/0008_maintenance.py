"""Optimización y estabilidad (Fase 9): evaluación del RAG y benchmarks.

Revision ID: 0008_maintenance
Revises: 0007_knowledge_graph
Create Date: Fase 9 — evaluación RAG, benchmarks y mantenimiento
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0008_maintenance"
down_revision = "0007_knowledge_graph"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "rag_eval_cases",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("expected_document_title", sa.String(512), nullable=False),
        sa.Column("expected_fragment", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "rag_eval_runs",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("top_k", sa.Integer(), nullable=False),
        sa.Column("total_cases", sa.Integer(), nullable=False),
        sa.Column("hits", sa.Integer(), nullable=False),
        sa.Column("hit_rate", sa.Float(), nullable=False),
        sa.Column("mrr", sa.Float(), nullable=False),
        sa.Column("citation_precision", sa.Float(), nullable=False),
        sa.Column("hybrid_used", sa.Boolean(), nullable=False),
        sa.Column("warnings", sa.JSON(), nullable=False),
        sa.Column("results", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "benchmark_results",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("queries", sa.Integer(), nullable=False),
        sa.Column("lexical_p50_ms", sa.Float(), nullable=False),
        sa.Column("lexical_p95_ms", sa.Float(), nullable=False),
        sa.Column("hybrid_p50_ms", sa.Float(), nullable=True),
        sa.Column("hybrid_p95_ms", sa.Float(), nullable=True),
        sa.Column("hybrid_available", sa.Boolean(), nullable=False),
        sa.Column("index_counts", sa.JSON(), nullable=False),
        sa.Column("notes", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("benchmark_results")
    op.drop_table("rag_eval_runs")
    op.drop_table("rag_eval_cases")
