"""Esquemas del mapa de conocimientos (Fase 8, §14)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

NODE_TYPES = ["concept", "document", "subject", "topic", "chapter"]
RELATION_ORIGINS = ["structure", "obsidian", "manual", "ai"]
RELATION_TYPES = ["belongs_to", "links_to", "mentions", "related", "prerequisite", "co_occurs"]


class ConceptOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    summary: str | None
    aliases: list
    source_refs: list
    created_at: datetime | None = None


class ConceptCreate(BaseModel):
    name: str = Field(min_length=1, max_length=256)
    summary: str | None = Field(default=None, max_length=4000)
    aliases: list[str] = Field(default_factory=list, max_length=20)


class RelationCreate(BaseModel):
    """Relación escrita por el usuario (origen ``manual``, siempre aprobada)."""

    source_type: str
    source_id: str
    target_type: str
    target_id: str
    relation_type: str
    explanation: str | None = None


class RelationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    source_type: str
    source_id: str
    target_type: str
    target_id: str
    relation_type: str
    origin: str
    status: str
    explanation: str | None
    evidence: list
    model: str | None


class SuggestRequest(BaseModel):
    concept_id: str
    max_candidates: int = Field(default=6, ge=1, le=12)


class GraphNodeOut(BaseModel):
    id: str
    type: str
    label: str
    ref: dict


class GraphEdgeOut(BaseModel):
    id: str
    source_type: str
    source_id: str
    target_type: str
    target_id: str
    relation_type: str
    origin: str
    status: str
    explanation: str | None
    evidence: list
    relation_id: str | None = None


class GraphOut(BaseModel):
    nodes: list[GraphNodeOut]
    edges: list[GraphEdgeOut]
    counts_by_origin: dict[str, int]
