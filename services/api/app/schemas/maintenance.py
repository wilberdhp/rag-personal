"""Esquemas del mantenimiento y la evaluación (Fase 9)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


# --- copias de seguridad -------------------------------------------------------


class BackupSummaryOut(BaseModel):
    name: str
    bytes: int
    created_at: str | None = None
    documents_files: int | None = None
    integrity_check: str | None = None
    error: str | None = None


class RestoreRequest(BaseModel):
    name: str


# --- índices ---------------------------------------------------------------------


class IndexStatusOut(BaseModel):
    documents: int
    chunks: int
    fts_rows: int | None
    fts_consistent: bool
    needs_reindex: bool


class ReindexRequest(BaseModel):
    reembed: bool = False


# --- benchmark -------------------------------------------------------------------


class BenchmarkRequest(BaseModel):
    queries: int = Field(default=10, ge=1, le=50)
    top_k: int = Field(default=8, ge=1, le=20)


# --- evaluación del RAG ------------------------------------------------------------


class EvalCaseCreate(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    expected_document_title: str = Field(min_length=1, max_length=512)
    expected_fragment: str | None = Field(default=None, max_length=2000)
    notes: str | None = Field(default=None, max_length=1000)


class EvalCaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    question: str
    expected_document_title: str
    expected_fragment: str | None
    notes: str | None
    created_at: datetime | None = None


class EvalRunRequest(BaseModel):
    top_k: int = Field(default=5, ge=1, le=20)
    use_hybrid: bool = False


class EvalRunOut(BaseModel):
    id: str
    top_k: int
    total_cases: int
    hits: int
    hit_rate: float
    mrr: float
    citation_precision: float
    fragment_match_rate: float | None = None
    hybrid_used: bool
    warnings: list
    results: list
    created_at: str | None = None
