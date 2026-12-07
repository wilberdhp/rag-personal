"""Motor RAG: FTS5 para búsqueda léxica, conversaciones e historial (Fase 3).

Revision ID: 0002_rag_search
Revises: 0001_documents
Create Date: Fase 3 — motor RAG
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_rag_search"
down_revision = "0001_documents"
branch_labels = None
depends_on = None

# FTS5 en modo "external content": indexa chunks.content usando el rowid de la
# tabla real. Los triggers mantienen el índice sincronizado con inserts,
# updates y deletes de fragments (criterio §22: eliminar fragmentos asociados).
FTS_TABLE = "chunks_fts"
FTS_CREATE = """
CREATE VIRTUAL TABLE chunks_fts USING fts5(
    content,
    content='chunks',
    content_rowid='rowid'
)
"""
TRIGGER_AI = """
CREATE TRIGGER chunks_fts_ai AFTER INSERT ON chunks BEGIN
    INSERT INTO chunks_fts(rowid, content) VALUES (new.rowid, new.content);
END
"""
TRIGGER_AD = """
CREATE TRIGGER chunks_fts_ad AFTER DELETE ON chunks BEGIN
    INSERT INTO chunks_fts(chunks_fts, rowid, content) VALUES ('delete', old.rowid, old.content);
END
"""
TRIGGER_AU = """
CREATE TRIGGER chunks_fts_au AFTER UPDATE ON chunks BEGIN
    INSERT INTO chunks_fts(chunks_fts, rowid, content) VALUES ('delete', old.rowid, old.content);
    INSERT INTO chunks_fts(rowid, content) VALUES (new.rowid, new.content);
END
"""


def upgrade() -> None:
    op.create_table(
        "conversations",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("title", sa.String(256), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False, server_default="biblioteca"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "messages",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column(
            "conversation_id",
            sa.String(32),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("mode", sa.String(16), nullable=True),
        sa.Column("citations", sa.Text(), nullable=True),
        sa.Column("model", sa.String(128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_messages_conversation_id", "messages", ["conversation_id"])
    op.create_index("ix_messages_conversation_created", "messages", ["conversation_id", "created_at"])

    op.create_table(
        "search_history",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("query", sa.Text(), nullable=False),
        sa.Column("mode_used", sa.String(16), nullable=True),
        sa.Column("filters", sa.Text(), nullable=True),
        sa.Column("results_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.execute(FTS_CREATE)
    op.execute(TRIGGER_AI)
    op.execute(TRIGGER_AD)
    op.execute(TRIGGER_AU)
    # reconstruye el índice desde los datos ya existentes (Fase 2 -> Fase 3)
    op.execute("INSERT INTO chunks_fts(chunks_fts) VALUES ('rebuild')")


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS chunks_fts_ai")
    op.execute("DROP TRIGGER IF EXISTS chunks_fts_ad")
    op.execute("DROP TRIGGER IF EXISTS chunks_fts_au")
    op.execute("DROP TABLE IF EXISTS chunks_fts")
    op.drop_table("search_history")
    op.drop_index("ix_messages_conversation_created", table_name="messages")
    op.drop_index("ix_messages_conversation_id", table_name="messages")
    op.drop_table("messages")
    op.drop_table("conversations")
