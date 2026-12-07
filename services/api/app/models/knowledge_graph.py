"""Mapa de conocimientos (Fase 8, §14/§17).

KnowledgeConcept: conceptos explícitos del usuario (los demás nodos —
documentos, asignaturas, temas, capítulos — se derivan de las tablas reales).

KnowledgeRelation: arista dirigida entre dos nodos cualesquiera. ``origin``
registra de dónde procede cada relación (§14 exige mostrar el origen):

- ``structure``: derivada de datos reales (asignatura→documento, tema→documento,
  capítulo→documento).
- ``obsidian``: enlaces explícitos ``[[...]]`` entre notas (1:1 con documentos).
- ``manual``: escrita por el usuario — nunca se mezcla con las de IA (§14).
- ``ai``: sugerida por la herramienta; nace ``pending`` y solo pasa a
  ``approved`` si el usuario la aprueba. La evidencia (fragmentos donde ambos
  términos coocurren) se conserva: la similitud vectorial NO basta como prueba
  (§14), la relación se apoya en co-ocurrencia real.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.document import utcnow

NODE_TYPES = ("concept", "document", "subject", "topic", "chapter")
RELATION_ORIGINS = ("structure", "obsidian", "manual", "ai")
RELATION_STATUSES = ("approved", "pending", "rejected")
RELATION_TYPES = (
    "belongs_to",  # asignatura → documento, capítulo → documento
    "links_to",  # enlace explícito de Obsidian
    "mentions",  # tema → documento
    "related",  # relación conceptual (manual o IA aprobada)
    "prerequisite",  # A es previo a B
    "co_occurs",  # aparecen juntos en fragmentos reales (evidencia)
)


def _kg_id() -> str:
    return uuid.uuid4().hex


class KnowledgeConcept(Base):
    """Concepto explícito del mapa (creado a mano o sugerido por la IA)."""

    __tablename__ = "knowledge_concepts"
    __table_args__ = (UniqueConstraint("name", name="uq_concept_name"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_kg_id)
    name: Mapped[str] = mapped_column(String(256))
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    aliases: Mapped[list] = mapped_column(JSON, default=list)  # formas alternativas de búsqueda
    source_refs: Mapped[list] = mapped_column(JSON, default=list)  # fragmentos que lo mencionan
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class KnowledgeRelation(Base):
    """Relación dirigida con origen declarado y estado de aprobación (§14)."""

    __tablename__ = "knowledge_relations"
    __table_args__ = (
        UniqueConstraint(
            "source_type",
            "source_id",
            "target_type",
            "target_id",
            "relation_type",
            name="uq_relation_endpoints",
        ),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_kg_id)
    source_type: Mapped[str] = mapped_column(String(20))  # NODE_TYPES
    source_id: Mapped[str] = mapped_column(String(32))
    target_type: Mapped[str] = mapped_column(String(20))
    target_id: Mapped[str] = mapped_column(String(32))
    relation_type: Mapped[str] = mapped_column(String(24))  # RELATION_TYPES
    origin: Mapped[str] = mapped_column(String(16))  # RELATION_ORIGINS
    status: Mapped[str] = mapped_column(String(16), default="approved")  # ai nace pending
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence: Mapped[list] = mapped_column(JSON, default=list)  # [{document_id, chunk_id, pages}]
    model: Mapped[str | None] = mapped_column(String(128), nullable=True)  # si la sugirió IA
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    def endpoints_label(self) -> str:
        return f"{self.source_type}:{self.source_id[:8]} → {self.target_type}:{self.target_id[:8]}"
