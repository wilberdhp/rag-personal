"""Pruebas del índice léxico FTS5 con triggers (Fase 3, criterio §22: recuperar
resultados y mantener sincronizado el índice con los fragmentos)."""

from __future__ import annotations

import uuid

from app.rag.retrieval.lexical import LexicalSearch

SPANISH_CHUNK = (
    "La velocidad media se define como el cambio de posición dividido entre el "
    "tiempo empleado en el recorrido completo del movimiento."
)


def _create_document_with_chunk(session, settings, title="Física", subject="Física", content=SPANISH_CHUNK):
    from app.models import Chunk, Document

    document = Document(
        id=uuid.uuid4().hex,
        title=title,
        original_name=f"{title.lower()}.md",
        format="markdown",
        subject=subject,
        original_path=f"documents/{uuid.uuid4().hex}/original.md",
        sha256=uuid.uuid4().hex,
        size_bytes=len(content),
        status="processed",
    )
    session.add(document)
    session.flush()
    chunk = Chunk(
        id=uuid.uuid4().hex,
        document_id=document.id,
        seq=0,
        content=content,
        content_type="text",
        token_count=20,
    )
    session.add(chunk)
    session.commit()
    return document, chunk


def test_lexical_search_finds_inserted_chunk(app) -> None:
    with app.state.session_factory() as session:
        _document, _chunk = _create_document_with_chunk(session, app.state.settings)
        document_id = _document.id

    lexical = LexicalSearch(app.state.session_factory)
    hits = lexical.search("velocidad media posición")
    assert len(hits) == 1
    assert hits[0].document_id == document_id
    assert hits[0].score_lexical is not None
    assert hits[0].sources == ["lexical"]

    filtered = lexical.search("velocidad media posición", subject="Historia")
    assert filtered == []  # filtro por asignatura aplicado en el JOIN


def test_deleted_chunk_disappears_from_fts(app) -> None:
    from app.models import Chunk

    with app.state.session_factory() as session:
        _document, chunk = _create_document_with_chunk(session, app.state.settings)
        session.query(Chunk).filter(Chunk.id == chunk.id).delete()
        session.commit()

    lexical = LexicalSearch(app.state.session_factory)
    assert lexical.search("velocidad media posición") == []  # trigger de borrado


def test_updated_chunk_content_is_reindexed(app) -> None:
    from app.models import Chunk

    with app.state.session_factory() as session:
        _document, chunk = _create_document_with_chunk(session, app.state.settings)
        chunk.content = "El contenido fue reemplazado por terminología nueva sobre ósmosis."
        session.commit()

    lexical = LexicalSearch(app.state.session_factory)
    assert lexical.search("velocidad media") == []  # el texto antiguo salió del índice
    hits = lexical.search("ósmosis reemplazado")
    assert len(hits) == 1  # y el nuevo entró por el trigger de update


def test_fts_query_with_special_characters_does_not_crash(app) -> None:
    with app.state.session_factory() as session:
        _create_document_with_chunk(session, app.state.settings)

    lexical = LexicalSearch(app.state.session_factory)
    # los operadores FTS5 de la consulta se filtran/escapan y no rompen el MATCH
    hits = lexical.search('velocidad "media" AND (posición)')
    assert len(hits) == 1


def test_fts_drops_stopwords_and_falls_back_to_or(app) -> None:
    """Las palabras vacías no anulan el recall (§9: recuperar información)."""
    with app.state.session_factory() as session:
        _create_document_with_chunk(
            session,
            app.state.settings,
            content=(
                "La presión osmótica mide la fuerza necesaria para detener el flujo "
                "de agua a través de una membrana semipermeable."
            ),
        )

    lexical = LexicalSearch(app.state.session_factory)
    # "qué"/"es"/"la" son stopwords; los términos clave están en el texto
    hits = lexical.search("¿Qué es la presión osmótica?")
    assert len(hits) == 1

    # aunque un término no exista, el fallback OR conserva el recall y ordena por BM25
    hits = lexical.search("presión osmótica crioscopía")
    assert len(hits) == 1
