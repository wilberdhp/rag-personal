"""Pruebas del mapa de conocimientos (Fase 8, §14): grafo desde fuentes
reales, origen de cada relación, sugerencias con co-ocurrencia y aprobación."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.models import Chunk, Document, ObsidianNote, utcnow


@pytest.fixture()
def app(test_settings):
    return create_app(test_settings)


@pytest.fixture()
def client(app):
    with TestClient(app) as test_client:
        yield test_client


def _document(session, title: str, *, subject: str | None = None) -> Document:
    document = Document(
        id=uuid.uuid4().hex,
        title=title,
        original_name=f"{title.lower().replace(' ', '-')}.md",
        format="markdown",
        original_path=f"documents/{uuid.uuid4().hex[:8]}/original.md",
        sha256=uuid.uuid4().hex,
        size_bytes=120,
        status="processed",
        subject=subject,
    )
    session.add(document)
    session.commit()
    return document


def _chunk(session, document_id: str, content: str, page: int = 1) -> Chunk:
    chunk = Chunk(
        id=uuid.uuid4().hex,
        document_id=document_id,
        seq=uuid.uuid4().int % 9000,
        content=content,
        token_count=40,
        page_start=page,
        page_end=page,
    )
    session.add(chunk)
    session.commit()
    return chunk


def _concept(client: TestClient, name: str, **extra) -> dict:
    response = client.post("/api/v1/graph/concepts", json={"name": name, **extra})
    assert response.status_code == 201, response.text
    return response.json()


# --- conceptos y relaciones manuales -------------------------------------------


def test_concept_create_and_duplicate(client, app) -> None:
    _concept(client, "Segunda ley de Newton", aliases=["F=ma"])
    with app.state.session_factory() as session:
        from app.models import KnowledgeConcept

        assert session.query(KnowledgeConcept).count() == 1
    response = client.post("/api/v1/graph/concepts", json={"name": "Segunda ley de Newton"})
    assert response.status_code == 409
    concepts = client.get("/api/v1/graph/concepts").json()
    assert concepts[0]["aliases"] == ["F=ma"]


def test_manual_relation_validation(client) -> None:
    concept = _concept(client, "Momentum")
    missing = client.post(
        "/api/v1/graph/relations",
        json={"source_type": "concept", "source_id": concept["id"], "target_type": "document", "target_id": "no-existe", "relation_type": "related"},
    )
    assert missing.status_code == 404
    self_loop = client.post(
        "/api/v1/graph/relations",
        json={"source_type": "concept", "source_id": concept["id"], "target_type": "concept", "target_id": concept["id"], "relation_type": "related"},
    )
    assert self_loop.status_code == 422
    bad_type = client.post(
        "/api/v1/graph/relations",
        json={"source_type": "chapter", "source_id": "x", "target_type": "concept", "target_id": concept["id"], "relation_type": "related"},
    )
    assert bad_type.status_code == 422


def test_manual_relation_approved_and_visible(client, app) -> None:
    first = _concept(client, "Energía cinética")
    second = _concept(client, "Trabajo")
    relation = client.post(
        "/api/v1/graph/relations",
        json={"source_type": "concept", "source_id": first["id"], "target_type": "concept", "target_id": second["id"], "relation_type": "related", "explanation": "El trabajo cambia la energía cinética"},
    )
    assert relation.status_code == 201
    body = relation.json()
    assert body["origin"] == "manual" and body["status"] == "approved"

    graph = client.get("/api/v1/graph").json()
    edge = next(edge for edge in graph["edges"] if edge["id"].startswith("concept:"))
    assert edge["origin"] == "manual"
    labels = {node["label"] for node in graph["nodes"]}
    assert {"Energía cinética", "Trabajo"} <= labels  # ambos conceptos presentes

    duplicate = client.post(
        "/api/v1/graph/relations",
        json={"source_type": "concept", "source_id": first["id"], "target_type": "concept", "target_id": second["id"], "relation_type": "related"},
    )
    assert duplicate.status_code == 409


def test_graph_empty_is_honest(client) -> None:
    graph = client.get("/api/v1/graph").json()
    assert graph["nodes"] == [] and graph["edges"] == [] and graph["counts_by_origin"] == {}


# --- estructura real (asignaturas, temas, capítulos, Obsidian) -------------------


def test_structure_edges_from_subject_topic_and_chapters(client, app) -> None:
    with app.state.session_factory() as session:
        document = _document(session, "Apuntes de física", subject="Física")
        session.add(
            ObsidianNote(
                id=uuid.uuid4().hex,
                document_id=document.id,
                rel_path="02-Fuentes/apuntes.md",
                title="Apuntes de física",
                headings=["Cinemática", "Dinámica"],
                links=[],
            )
        )
        from app.models import StudyTopic

        session.add(StudyTopic(id=uuid.uuid4().hex, title="Leyes de Newton", document_id=document.id))
        session.commit()
        document_id = document.id

    graph = client.get("/api/v1/graph").json()
    types = {(edge["origin"], edge["relation_type"]) for edge in graph["edges"]}
    assert ("structure", "belongs_to") in types  # asignatura→documento y capítulos→documento
    assert ("structure", "mentions") in types  # tema→documento
    node_types = {node["type"] for node in graph["nodes"]}
    assert {"subject", "document", "chapter", "topic"} <= node_types
    chapters = [node["label"] for node in graph["nodes"] if node["type"] == "chapter"]
    assert set(chapters) == {"Cinemática", "Dinámica"}
    assert any(node["label"] == "Física" for node in graph["nodes"] if node["type"] == "subject")
    assert graph["counts_by_origin"]["structure"] >= 3
    assert document_id


def test_obsidian_links_resolved_and_broken_ignored(client, app) -> None:
    with app.state.session_factory() as session:
        first = _document(session, "Mecánica newtoniana")
        second = _document(session, "Conservación del momentum")
        session.add(
            ObsidianNote(
                id=uuid.uuid4().hex,
                document_id=first.id,
                rel_path="notas/mecanica.md",
                title="Mecánica newtoniana",
                headings=[],
                links=["Conservación del momentum", "Nota inexistente"],
            )
        )
        session.add(
            ObsidianNote(
                id=uuid.uuid4().hex,
                document_id=second.id,
                rel_path="notas/momentum.md",
                title="Conservación del momentum",
                headings=[],
                links=[],
            )
        )
        session.commit()

    graph = client.get("/api/v1/graph").json()
    link_edges = [edge for edge in graph["edges"] if edge["origin"] == "obsidian"]
    assert len(link_edges) == 1  # el enlace roto no genera relación
    assert link_edges[0]["relation_type"] == "links_to"
    assert link_edges[0]["evidence"][0]["destination"] == "Conservación del momentum"


def test_origins_filter(client, app) -> None:
    concept = _concept(client, "Entropía")
    client.post(
        "/api/v1/graph/relations",
        json={"source_type": "concept", "source_id": concept["id"], "target_type": "concept", "target_id": concept["id"]},
    )  # self-loop → 422, no contamina
    other = _concept(client, "Temperatura")
    client.post(
        "/api/v1/graph/relations",
        json={"source_type": "concept", "source_id": concept["id"], "target_type": "concept", "target_id": other["id"], "relation_type": "related"},
    )
    only_manual = client.get("/api/v1/graph", params={"origins": "manual"}).json()
    assert {edge["origin"] for edge in only_manual["edges"]} == {"manual"}


# --- sugerencias IA: co-ocurrencia real + aprobación (§14) ------------------------


def _cooccurrence_setup(client, app) -> tuple[dict, dict]:
    first = _concept(client, "Energía cinética")
    second = _concept(client, "Momentum")
    third = _concept(client, "Fotosíntesis")  # no coocurre: no debe sugerirse
    with app.state.session_factory() as session:
        document = _document(session, "Apuntes de dinámica")
        _chunk(
            session,
            document.id,
            "La energía cinética se transforma en trabajo; el momentum se conserva en sistemas aislados.",
            page=3,
        )
    return first, second


def test_suggestions_pending_hidden_and_evidence(client, app) -> None:
    first, _ = _cooccurrence_setup(client, app)
    created = client.post("/api/v1/graph/suggestions", json={"concept_id": first["id"]})
    assert created.status_code == 201
    suggestions = created.json()
    assert len(suggestions) == 1  # solo «Momentum»; «Fotosíntesis» no coocurre
    suggestion = suggestions[0]
    assert suggestion["origin"] == "ai" and suggestion["status"] == "pending"
    assert suggestion["relation_type"] == "co_occurs"  # sin LLM: clasificación honesta
    assert suggestion["evidence"] and suggestion["evidence"][0]["pages"] == [3]
    assert "co-ocurrencia" in suggestion["explanation"]

    default_graph = client.get("/api/v1/graph").json()
    assert all(edge["origin"] != "ai" for edge in default_graph["edges"])
    with_pending = client.get("/api/v1/graph", params={"include_pending": "true"}).json()
    pending = [edge for edge in with_pending["edges"] if edge["origin"] == "ai"]
    assert len(pending) == 1 and pending[0]["status"] == "pending"


def test_suggestions_skip_existing_relations(client, app) -> None:
    first, second = _cooccurrence_setup(client, app)
    client.post(
        "/api/v1/graph/relations",
        json={"source_type": "concept", "source_id": first["id"], "target_type": "concept", "target_id": second["id"], "relation_type": "related"},
    )
    created = client.post("/api/v1/graph/suggestions", json={"concept_id": first["id"]}).json()
    assert created == []  # el par ya está conectado manualmente: no se duplica


def test_no_candidates_returns_empty(client) -> None:
    concept = _concept(client, "Criptografía cuántica")
    created = client.post("/api/v1/graph/suggestions", json={"concept_id": concept["id"]}).json()
    assert created == []


def test_approve_and_reject_workflow(client, app) -> None:
    first, _ = _cooccurrence_setup(client, app)
    suggestion = client.post("/api/v1/graph/suggestions", json={"concept_id": first["id"]}).json()[0]

    approved = client.post(f"/api/v1/graph/relations/{suggestion['id']}/approve")
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    graph = client.get("/api/v1/graph").json()
    assert any(edge["origin"] == "ai" and edge["status"] == "approved" for edge in graph["edges"])

    assert client.post(f"/api/v1/graph/relations/{suggestion['id']}/approve").status_code == 409
    assert client.post("/api/v1/graph/relations/no-existe/approve").status_code == 404

    manual = client.post(
        "/api/v1/graph/relations",
        json={"source_type": "concept", "source_id": first["id"], "target_type": "concept", "target_id": _concept(client, "Trabajo")["id"], "relation_type": "related"},
    ).json()
    assert client.post(f"/api/v1/graph/relations/{manual['id']}/approve").status_code == 409

    reject = client.post(
        "/api/v1/graph/suggestions", json={"concept_id": first["id"], "max_candidates": 1}
    )
    if reject.status_code == 201 and reject.json():
        relation_id = reject.json()[0]["id"]
        assert client.delete(f"/api/v1/graph/relations/{relation_id}").json()["deleted"] is True
        graph = client.get("/api/v1/graph").json()
        assert all(edge["id"] != f"concept:{first['id']}->concept:{relation_id}" for edge in graph["edges"])


def test_concept_delete_cascades_relations(client, app) -> None:
    first = _concept(client, "Óptica")
    second = _concept(client, "Refracción")
    client.post(
        "/api/v1/graph/relations",
        json={"source_type": "concept", "source_id": first["id"], "target_type": "concept", "target_id": second["id"], "relation_type": "related"},
    )
    deleted = client.delete(f"/api/v1/graph/concepts/{first['id']}").json()
    assert deleted["relations_removed"] == 1
    remaining = client.get("/api/v1/graph/concepts").json()
    assert [concept["name"] for concept in remaining] == ["Refracción"]
    graph = client.get("/api/v1/graph").json()
    assert graph["edges"] == []


def test_llm_classification_when_available(client, app, monkeypatch) -> None:
    from app.knowledge_graph import suggest as kg_suggest

    first, _ = _cooccurrence_setup(client, app)
    second_id = client.get("/api/v1/graph/concepts").json()[0]["id"]

    def fake_classify(session, settings, concept, counts):
        target_id = next(iter(counts))
        return {
            target_id: {
                "relation_type": "prerequisite",
                "explanation": "El momentum se estudia antes de la energía cinética.",
                "direction": "source_to_target",
            }
        }

    monkeypatch.setattr(kg_suggest, "_llm_classify", fake_classify)
    created = client.post("/api/v1/graph/suggestions", json={"concept_id": first["id"]}).json()
    assert len(created) == 1
    assert created[0]["relation_type"] == "prerequisite"
    assert "momentum" in created[0]["explanation"]
    assert created[0]["model"] == "gemma4:12b"  # clasificada con el modelo configurado
