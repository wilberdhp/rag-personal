"""Optimización y estabilidad (Fase 9, §21/§22/§18/§19).

- RagEvalCase: pregunta de evaluación con fuente y fragmento esperados (§22:
  registrar pregunta, fuente esperada y fragmento esperado).
- RagEvalRun: ejecución con resultados por caso y métricas agregadas
  (hit@k, MRR y precisión de citas) calculadas sobre recuperación real.
- BenchmarkResult: mediciones de rendimiento reales (latencias p50/p95 de la
  búsqueda) con fecha; nunca cifras inventadas.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, Float, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.document import utcnow


def _eval_id() -> str:
    return uuid.uuid4().hex


class RagEvalCase(Base):
    """Caso de evaluación del RAG: pregunta + fuente/fragmento esperados."""

    __tablename__ = "rag_eval_cases"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_eval_id)
    question: Mapped[str] = mapped_column(Text)
    expected_document_title: Mapped[str] = mapped_column(String(512))
    expected_fragment: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RagEvalRun(Base):
    """Ejecución de la evaluación: métricas agregadas y detalle por caso."""

    __tablename__ = "rag_eval_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_eval_id)
    top_k: Mapped[int] = mapped_column()  # noqa: PLC0132
    total_cases: Mapped[int] = mapped_column()
    hits: Mapped[int] = mapped_column()
    hit_rate: Mapped[float] = mapped_column(Float)
    mrr: Mapped[float] = mapped_column(Float)
    citation_precision: Mapped[float] = mapped_column(Float)
    hybrid_used: Mapped[bool] = mapped_column(default=False)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    results: Mapped[list] = mapped_column(JSON, default=list)  # detalle por caso
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class BenchmarkResult(Base):
    """Medición real de latencias de búsqueda (p50/p95) y conteos del índice."""

    __tablename__ = "benchmark_results"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_eval_id)
    queries: Mapped[int] = mapped_column()
    lexical_p50_ms: Mapped[float] = mapped_column(Float)
    lexical_p95_ms: Mapped[float] = mapped_column(Float)
    hybrid_p50_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    hybrid_p95_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    hybrid_available: Mapped[bool] = mapped_column(default=False)
    index_counts: Mapped[dict] = mapped_column(JSON, default=dict)
    notes: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
