"""Endpoints del mapa de conocimientos (Fase 8, §14).

El grafo se construye desde fuentes reales (asignaturas, documentos y
capítulos, temas, enlaces de Obsidian, conceptos) y cada arista declara su
origen. Las relaciones sugeridas por la IA nacen ``pending`` y solo el usuario
las aprueba; nunca se mezclan con las manuales. La similitud vectorial no se
usa como prueba: las sugerencias se apoyan en co-ocurrencia real en
fragmentos (con evidencia conservada).
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import SessionFactoryDep, SettingsDep
from app.knowledge_graph.builder import build_graph
from app.knowledge_graph.suggest import suggest_relations
from app.models import Document, KnowledgeConcept, KnowledgeRelation, StudyTopic
from app.schemas.graph import (
    ConceptCreate,
    ConceptOut,
    GraphOut,
    RelationCreate,
    RelationOut,
    SuggestRequest,
)

router = APIRouter(prefix="/graph", tags=["knowledge-graph"])

_MANUAL_ENDPOINT_TYPES = {"concept", "document", "subject", "topic"}


def _session(factory) -> Session:
    return factory()


def _endpoint_exists(session: Session, node_type: str, node_id: str) -> bool:
    if node_type == "concept":
        return session.get(KnowledgeConcept, node_id) is not None
    if node_type == "document":
        return session.get(Document, node_id) is not None
    if node_type == "topic":
        return session.get(StudyTopic, node_id) is not None
    if node_type == "subject":
        name = node_id.casefold()
        subjects = [
            d.subject.casefold()
            for d in session.execute(select(Document).where(Document.subject.is_not(None))).scalars().all()
        ]
        return name in subjects
    return False


# --- Grafo --------------------------------------------------------------------


@router.get("", response_model=GraphOut, summary="Grafo completo con origen de cada relación")
def get_graph(
    factory: SessionFactoryDep,
    include_pending: bool = Query(default=False, description="Incluir sugerencias IA pendientes"),
    origins: str | None = Query(default=None, description="Filtro por origen (coma): structure,obsidian,manual,ai"),
) -> GraphOut:
    session = _session(factory)
    try:
        origin_list = [origin.strip() for origin in origins.split(",") if origin.strip()] if origins else None
        result = build_graph(session, include_pending=include_pending, origins=origin_list)
        return GraphOut(**result.to_dict())
    finally:
        session.close()


# --- Conceptos -----------------------------------------------------------------


@router.get("/concepts", response_model=list[ConceptOut], summary="Conceptos explícitos")
def list_concepts(factory: SessionFactoryDep) -> list[ConceptOut]:
    session = _session(factory)
    try:
        rows = session.execute(select(KnowledgeConcept).order_by(KnowledgeConcept.name)).scalars().all()
        return [ConceptOut.model_validate(row) for row in rows]
    finally:
        session.close()


@router.post("/concepts", response_model=ConceptOut, status_code=201, summary="Crea un concepto")
def create_concept(factory: SessionFactoryDep, body: ConceptCreate) -> ConceptOut:
    session = _session(factory)
    try:
        name = body.name.strip()
        if session.execute(select(KnowledgeConcept).where(KnowledgeConcept.name == name)).scalar_one_or_none():
            raise HTTPException(status_code=409, detail=f"Ya existe el concepto «{name}».")
        concept = KnowledgeConcept(
            name=name,
            summary=body.summary,
            aliases=[alias.strip() for alias in body.aliases if alias.strip()][:20],
        )
        session.add(concept)
        session.commit()
        return ConceptOut.model_validate(concept)
    finally:
        session.close()


@router.delete("/concepts/{concept_id}", summary="Elimina un concepto y sus relaciones")
def delete_concept(factory: SessionFactoryDep, concept_id: str) -> dict:
    session = _session(factory)
    try:
        concept = session.get(KnowledgeConcept, concept_id)
        if concept is None:
            raise HTTPException(status_code=404, detail="El concepto no existe.")
        relations = session.execute(
            select(KnowledgeRelation).where(
                (KnowledgeRelation.source_id == concept_id) | (KnowledgeRelation.target_id == concept_id)
            )
        ).scalars().all()
        for relation in relations:
            session.delete(relation)
        session.delete(concept)
        session.commit()
        return {"deleted": True, "relations_removed": len(relations)}
    finally:
        session.close()


# --- Relaciones manuales (§14: distinguibles de las de IA) -----------------------


@router.post("/relations", response_model=RelationOut, status_code=201, summary="Crea una relación manual")
def create_relation(factory: SessionFactoryDep, body: RelationCreate) -> RelationOut:
    session = _session(factory)
    try:
        if body.source_type not in _MANUAL_ENDPOINT_TYPES or body.target_type not in _MANUAL_ENDPOINT_TYPES:
            raise HTTPException(status_code=422, detail="Tipos de nodo no válidos para una relación manual.")
        if body.relation_type not in ("related", "prerequisite", "mentions"):
            raise HTTPException(status_code=422, detail="Tipo de relación no válido (related, prerequisite o mentions).")
        if (body.source_type, body.source_id) == (body.target_type, body.target_id):
            raise HTTPException(status_code=422, detail="Un nodo no puede relacionarse consigo mismo.")
        if not _endpoint_exists(session, body.source_type, body.source_id):
            raise HTTPException(status_code=404, detail="El nodo de origen no existe.")
        if not _endpoint_exists(session, body.target_type, body.target_id):
            raise HTTPException(status_code=404, detail="El nodo de destino no existe.")
        duplicate = session.execute(
            select(KnowledgeRelation).where(
                KnowledgeRelation.source_type == body.source_type,
                KnowledgeRelation.source_id == body.source_id,
                KnowledgeRelation.target_type == body.target_type,
                KnowledgeRelation.target_id == body.target_id,
                KnowledgeRelation.relation_type == body.relation_type,
            )
        ).scalar_one_or_none()
        if duplicate is not None:
            raise HTTPException(status_code=409, detail="Esa relación ya existe.")
        relation = KnowledgeRelation(
            source_type=body.source_type,
            source_id=body.source_id,
            target_type=body.target_type,
            target_id=body.target_id,
            relation_type=body.relation_type,
            origin="manual",
            status="approved",
            explanation=body.explanation,
        )
        session.add(relation)
        session.commit()
        return RelationOut.model_validate(relation)
    finally:
        session.close()


@router.delete("/relations/{relation_id}", summary="Elimina una relación (rechazo de sugerencias)")
def delete_relation(factory: SessionFactoryDep, relation_id: str) -> dict:
    session = _session(factory)
    try:
        relation = session.get(KnowledgeRelation, relation_id)
        if relation is None:
            raise HTTPException(status_code=404, detail="La relación no existe.")
        session.delete(relation)
        session.commit()
        return {"deleted": True}
    finally:
        session.close()


@router.post("/relations/{relation_id}/approve", response_model=RelationOut, summary="Aprueba una sugerencia IA")
def approve_relation(factory: SessionFactoryDep, relation_id: str) -> RelationOut:
    session = _session(factory)
    try:
        relation = session.get(KnowledgeRelation, relation_id)
        if relation is None:
            raise HTTPException(status_code=404, detail="La relación no existe.")
        if relation.origin != "ai" or relation.status != "pending":
            raise HTTPException(status_code=409, detail="Solo las sugerencias IA pendientes pueden aprobarse.")
        relation.status = "approved"
        session.commit()
        return RelationOut.model_validate(relation)
    finally:
        session.close()


# --- Sugerencias IA (co-ocurrencia real + clasificación opcional del LLM) --------


@router.post(
    "/suggestions",
    response_model=list[RelationOut],
    status_code=201,
    summary="Sugiere relaciones para un concepto (evidencia de co-ocurrencia, pendientes)",
)
def create_suggestions(factory: SessionFactoryDep, settings: SettingsDep, body: SuggestRequest) -> list[RelationOut]:
    session = _session(factory)
    try:
        try:
            created = suggest_relations(session, settings, body.concept_id, body.max_candidates)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return [RelationOut.model_validate(relation) for relation in created]
    finally:
        session.close()
