"""Construcción del mapa de conocimientos (Fase 8, §14) desde fuentes reales.

Nodos: conceptos explícitos (``knowledge_concepts``), documentos, asignaturas,
temas de estudio y capítulos (derivados de las tablas reales). Aristas con
origen declarado:

- ``structure``: asignatura→documento, tema→documento, capítulo→documento.
- ``obsidian``: enlaces explícitos ``[[destino]]`` resueltos contra la bóveda
  (mismas claves que el escáner: basename, ruta sin extensión y título).
- ``manual``: relaciones escritas por el usuario.
- ``ai``: sugeridas por la herramienta — solo se muestran si el usuario las
  aprobó (o ``include_pending`` para el flujo de revisión).

El resultado solo incluye nodos que participan en al menos una relación
(los conceptos se conservan aunque queden sueltos: son el mapa explícito).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Document, KnowledgeConcept, KnowledgeRelation, ObsidianNote, StudyTopic

MAX_CHAPTERS_PER_DOCUMENT = 20


@dataclass
class GraphResult:
    nodes: list[dict] = field(default_factory=list)
    edges: list[dict] = field(default_factory=list)
    counts_by_origin: Counter = field(default_factory=Counter)

    def to_dict(self) -> dict:
        return {
            "nodes": self.nodes,
            "edges": self.edges,
            "counts_by_origin": dict(self.counts_by_origin),
        }


def _resolve_link_destination(destination: str, documents: list[Document], notes: list[ObsidianNote]) -> str | None:
    """Resuelve un destino [[...]] con las claves del escáner (§11)."""
    target = destination.strip().removesuffix(".md").strip().casefold()
    if not target:
        return None
    note_by_key: dict[str, str] = {}
    for note in notes:
        stem = note.rel_path.rsplit("/", 1)[-1].removesuffix(".md").casefold()
        rel_no_ext = note.rel_path.removesuffix(".md").casefold()
        note_by_key.setdefault(stem, note.document_id)
        note_by_key.setdefault(rel_no_ext, note.document_id)
        if note.title:
            note_by_key.setdefault(note.title.strip().casefold(), note.document_id)
    if target in note_by_key:
        return note_by_key[target]
    # último recurso: título del documento
    for document in documents:
        if document.title.strip().casefold() == target:
            return document.id
    return None


def build_graph(
    session: Session,
    *,
    include_pending: bool = False,
    origins: list[str] | None = None,
) -> GraphResult:
    """Construye nodos y aristas reales; filtra por origen si se pide."""
    result = GraphResult()
    included_origins = set(origins) if origins else None

    concepts = session.execute(select(KnowledgeConcept).order_by(KnowledgeConcept.name)).scalars().all()
    documents = session.execute(select(Document).order_by(Document.title)).scalars().all()
    topics = session.execute(select(StudyTopic).order_by(StudyTopic.title)).scalars().all()
    notes = session.execute(select(ObsidianNote)).scalars().all()
    relations = session.execute(select(KnowledgeRelation)).scalars().all()

    def edge_wanted(origin: str) -> bool:
        return included_origins is None or origin in included_origins

    def add_edge(
        *,
        source_type: str,
        source_id: str,
        target_type: str,
        target_id: str,
        relation_type: str,
        origin: str,
        status: str = "approved",
        explanation: str | None = None,
        evidence: list | None = None,
        relation_id: str | None = None,
    ) -> None:
        if not edge_wanted(origin):
            return
        if origin == "ai" and status == "pending" and not include_pending:
            return
        if origin == "ai" and status == "rejected":
            return
        result.edges.append(
            {
                "id": f"{source_type}:{source_id}->{target_type}:{target_id}:{relation_type}",
                "source_type": source_type,
                "source_id": source_id,
                "target_type": target_type,
                "target_id": target_id,
                "relation_type": relation_type,
                "origin": origin,
                "status": status,
                "explanation": explanation,
                "evidence": evidence or [],
                "relation_id": relation_id,
            }
        )
        result.counts_by_origin[origin] += 1

    def add_node(node_type: str, node_id: str, label: str, ref: dict | None = None) -> None:
        node_id = f"{node_type}:{node_id}"
        for node in result.nodes:
            if node["id"] == node_id:
                return
        result.nodes.append({"id": node_id, "type": node_type, "label": label, "ref": ref or {}})

    # --- estructura real (§14: asignaturas, libros y capítulos) ---
    document_by_id = {document.id: document for document in documents}
    for document in documents:
        if document.subject:
            subject_id = f"subject:{document.subject.casefold()}"
            add_node("subject", document.subject.casefold(), document.subject)
            add_node("document", document.id, document.title)
            add_edge(
                source_type="subject",
                source_id=document.subject.casefold(),
                target_type="document",
                target_id=document.id,
                relation_type="belongs_to",
                origin="structure",
            )
        chapters: list[str] = []
        for note in notes:
            if note.document_id == document.id:
                for heading in (note.headings or [])[:MAX_CHAPTERS_PER_DOCUMENT]:
                    chapters.append(str(heading))
        for chapter in chapters[:MAX_CHAPTERS_PER_DOCUMENT]:
            chapter_key = f"{document.id}:{chapter.casefold()}"
            add_node("chapter", chapter_key, chapter, {"document_id": document.id})
            add_edge(
                source_type="chapter",
                source_id=chapter_key,
                target_type="document",
                target_id=document.id,
                relation_type="belongs_to",
                origin="structure",
            )
    for topic in topics:
        if topic.document_id and topic.document_id in document_by_id:
            add_node("topic", topic.id, topic.title, {"document_id": topic.document_id})
            add_node("document", topic.document_id, document_by_id[topic.document_id].title)
            add_edge(
                source_type="topic",
                source_id=topic.id,
                target_type="document",
                target_id=topic.document_id,
                relation_type="mentions",
                origin="structure",
            )

    # --- enlaces explícitos de Obsidian (§14) ---
    note_by_document = {note.document_id: note for note in notes}
    for note in notes:
        for destination in note.links or []:
            resolved = _resolve_link_destination(str(destination), documents, notes)
            if resolved and resolved != note.document_id and resolved in document_by_id:
                add_node("document", note.document_id, document_by_id[note.document_id].title)
                add_node("document", resolved, document_by_id[resolved].title)
                add_edge(
                    source_type="document",
                    source_id=note.document_id,
                    target_type="document",
                    target_id=resolved,
                    relation_type="links_to",
                    origin="obsidian",
                    evidence=[{"note": note.rel_path, "destination": str(destination)}],
                )

    # --- relaciones explícitas (manual siempre; IA aprobada/pendiente) ---
    for relation in relations:
        if relation.status == "rejected":
            continue
        add_edge(
            source_type=relation.source_type,
            source_id=relation.source_id,
            target_type=relation.target_type,
            target_id=relation.target_id,
            relation_type=relation.relation_type,
            origin=relation.origin,
            status=relation.status,
            explanation=relation.explanation,
            evidence=relation.evidence or [],
            relation_id=relation.id,
        )

    # --- conceptos siempre presentes (mapa explícito) ---
    for concept in concepts:
        add_node("concept", concept.id, concept.name)

    # --- poda: conservar solo nodos con al menos una arista (o conceptos) ---
    if result.edges:
        connected: set[str] = set()
        for edge in result.edges:
            connected.add(f"{edge['source_type']}:{edge['source_id']}")
            connected.add(f"{edge['target_type']}:{edge['target_id']}")
        result.nodes = [node for node in result.nodes if node["id"] in connected or node["type"] == "concept"]
    else:
        result.nodes = [node for node in result.nodes if node["type"] == "concept"]

    return result
