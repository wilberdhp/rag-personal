"""Sugerencia de relaciones conceptuales (Fase 8, §14).

Regla de la especificación: la IA puede sugerir conexiones, debe distinguirlas
de las manuales y **la similitud vectorial no basta como prueba**. Por eso las
candidatas nacen de **co-ocurrencia real**: dos conceptos solo se proponen si
aparecen juntos en fragmentos reales de la biblioteca (evidencia conservada
con documento, fragmento y páginas). El LLM (si está disponible) solo
clasifica la relación y redacta la explicación; sin LLM la relación queda como
``co_occurs`` con la evidencia — nunca se inventa.

Todas las sugerencias nacen ``pending`` y solo pasan a ``approved`` cuando el
usuario las aprueba (§14: "Relaciones generadas por IA y aprobadas por el
usuario").
"""

from __future__ import annotations

import json
import logging
import re

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import Chunk, KnowledgeConcept, KnowledgeRelation
from app.llm.ollama_client import model_matches

logger = logging.getLogger(__name__)

MAX_CHUNKS_PER_CONCEPT = 200
MAX_EVIDENCE_PER_SUGGESTION = 5
LLM_TYPES = {"related", "prerequisite"}
_PAIR_SPLIT = re.compile(r"[|,;]")


def _concept_forms(concept: KnowledgeConcept) -> list[str]:
    forms = [concept.name.casefold()]
    for alias in concept.aliases or []:
        alias = str(alias).strip().casefold()
        if alias:
            forms.append(alias)
    return forms


def _mentions(content: str, forms: list[str]) -> bool:
    return any(form and form in content for form in forms)


def _find_candidate_chunks(session: Session, forms: list[str]) -> list[Chunk]:
    """Fragmentos reales que mencionan el concepto (FTS5 con respaldo LIKE)."""
    from sqlalchemy import text

    query = fts_query(forms)
    if query:
        try:
            rows = session.execute(
                text(
                    """
                    SELECT c.id FROM chunks_fts f
                    JOIN chunks c ON c.rowid = f.rowid
                    WHERE chunks_fts MATCH :match
                    LIMIT :limit
                    """
                ),
                {"match": query, "limit": MAX_CHUNKS_PER_CONCEPT},
            )
            ids = [row[0] for row in rows]
        except Exception:  # FTS puede no estar disponible en bases antiguas
            ids = []
        if ids:
            return list(session.execute(select(Chunk).where(Chunk.id.in_(ids))).scalars().all())
    # respaldo honesto: LIKE case-insensitive sobre la forma principal del concepto
    return list(
        session.execute(
            select(Chunk).where(Chunk.content.ilike(f"%{forms[0]}%")).limit(MAX_CHUNKS_PER_CONCEPT)
        ).scalars().all()
    )


def fts_query(forms: list[str]) -> str:
    """Consulta FTS con frases entrecomilladas (misma convención que lexical)."""
    quoted = [f'"{form}"' for form in forms if form]
    return " OR ".join(quoted)


def suggest_relations(
    session: Session,
    settings: Settings,
    concept_id: str,
    max_candidates: int = 6,
) -> list[KnowledgeRelation]:
    """Genera sugerencias pendientes para un concepto con evidencia real."""
    concept = session.get(KnowledgeConcept, concept_id)
    if concept is None:
        raise ValueError("El concepto no existe.")
    forms = _concept_forms(concept)
    others = [
        c for c in session.execute(select(KnowledgeConcept)).scalars().all() if c.id != concept.id
    ]
    if not others:
        return []

    # relaciones existentes: no duplicar pares ya conectados de cualquier origen
    existing: set[tuple[str, str]] = set()
    for relation in session.execute(select(KnowledgeRelation)).scalars().all():
        if relation.status == "rejected":
            continue
        existing.add((relation.source_id, relation.target_id))
        existing.add((relation.target_id, relation.source_id))

    chunks = _find_candidate_chunks(session, forms)
    counts: dict[str, list[Chunk]] = {}
    for chunk in chunks:
        content = chunk.content.casefold()
        if not _mentions(content, forms):
            continue
        for other in others:
            if (concept.id, other.id) in existing or (other.id, concept.id) in existing:
                continue
            if _mentions(content, _concept_forms(other)):
                counts.setdefault(other.id, []).append(chunk)

    if not counts:
        return []
    ranked = sorted(counts.items(), key=lambda item: -len(item[1]))[:max_candidates]

    typed = _llm_classify(session, settings, concept, counts)
    created: list[KnowledgeRelation] = []
    for other_id, evidence_chunks in ranked:
        other = next(c for c in others if c.id == other_id)
        evidence = [
            {
                "document_id": chunk.document_id,
                "chunk_id": chunk.id,
                "pages": list(range(chunk.page_start, (chunk.page_end or chunk.page_start) + 1))
                if chunk.page_start
                else [],
            }
            for chunk in evidence_chunks[:MAX_EVIDENCE_PER_SUGGESTION]
        ]
        relation_type, explanation, model = "co_occurs", (
            f"«{concept.name}» y «{other.name}» aparecen juntos en {len(evidence_chunks)} "
            "fragmento(s) de tu biblioteca (co-ocurrencia real)."
        ), None
        source_type, source_id, target_type, target_id = "concept", concept.id, "concept", other.id
        if typed and other_id in typed:
            entry = typed[other_id]
            relation_type = entry["relation_type"]
            explanation = entry["explanation"]
            model = settings.chat_model
            if entry.get("direction") == "target_to_source":
                source_id, target_id = target_id, source_id
        relation = KnowledgeRelation(
            source_type=source_type,
            source_id=source_id,
            target_type=target_type,
            target_id=target_id,
            relation_type=relation_type,
            origin="ai",
            status="pending",
            explanation=explanation,
            evidence=evidence,
            model=model,
        )
        session.add(relation)
        created.append(relation)
    session.commit()
    return created


def _llm_classify(
    session: Session, settings: Settings, concept: KnowledgeConcept, counts: dict[str, list[Chunk]]
) -> dict[str, dict] | None:
    """Clasifica las candidatas con el modelo de chat; cualquier fallo → None."""
    if not settings.chat_model:
        return None
    candidate_lines = []
    for other_id, chunks in counts.items():
        other = session.get(KnowledgeConcept, other_id)
        snippet = chunks[0].content[:280].replace("\n", " ")
        candidate_lines.append(f"- {other.name} :: contexto compartido: «{snippet}…»")
    ask = (
        f"Concepto: «{concept.name}».\nCandidatas con evidencia de co-ocurrencia en la biblioteca:\n"
        f"{chr(10).join(candidate_lines)}\n\n"
        'Devuelve SOLO JSON: [{"name": "candidata", "relation_type": "related|prerequisite", '
        '"explanation": "por qué se relacionan, citando el contexto", "direction": "source_to_target|target_to_source"}]. '
        "Solo incluye candidatas realmente relacionadas."
    )
    try:
        with httpx.Client(timeout=120.0) as client:
            tags = client.get(f"{settings.ollama_url}/api/tags")
            names = [m.get("name", "") for m in tags.json().get("models", [])]
            if not any(model_matches(settings.chat_model, name) for name in names):
                return None
            response = client.post(
                f"{settings.ollama_url}/api/chat",
                json={
                    "model": settings.chat_model,
                    "messages": [
                        {
                            "role": "system",
                            "content": "Eres un asistente de mapa de conocimientos. Responde SOLO JSON válido.",
                        },
                        {"role": "user", "content": ask},
                    ],
                    "stream": False,
                    "options": {"temperature": 0.2},
                },
            )
            response.raise_for_status()
            raw = str(response.json().get("message", {}).get("content", "")).strip()
    except Exception as exc:  # Ollama caído: sugerencias siguen como co_occurs
        logger.info("LLM no disponible para clasificar sugerencias: %s", type(exc).__name__)
        return None
    try:
        match = re.search(r"```(?:json)?\s*(.+?)```", raw, flags=re.DOTALL)
        data = json.loads(match.group(1) if match else raw)
        typed: dict[str, dict] = {}
        id_by_name = {c.name.casefold(): c.id for c in session.execute(select(KnowledgeConcept)).scalars().all()}
        for item in data if isinstance(data, list) else []:
            if not isinstance(item, dict):
                continue
            other_id = id_by_name.get(str(item.get("name", "")).strip().casefold())
            relation_type = str(item.get("relation_type", "")).strip()
            if other_id in counts and relation_type in LLM_TYPES:
                direction = str(item.get("direction", "source_to_target"))
                explanation = str(item.get("explanation", ""))[:800]
                typed[other_id] = {
                    "relation_type": relation_type,
                    "explanation": explanation or "Relación clasificada por el modelo sobre evidencia de co-ocurrencia.",
                    "direction": direction,
                }
        return typed or None
    except Exception:
        return None
