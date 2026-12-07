"""Búsqueda léxica con SQLite FTS5 + BM25 (Fase 3, sección 9).

Consulta la tabla virtual ``chunks_fts`` (contenido sincronizado con triggers
desde ``chunks``) y enriquece cada resultado con los metadatos de cita desde
SQLite, que es la fuente de verdad. Los filtros por asignatura, documento,
formato y tipo de contenido se aplican en el JOIN.
"""

from __future__ import annotations

import re

from sqlalchemy import text
from sqlalchemy.orm import sessionmaker, Session

from app.models import Chunk, Document
from app.rag.ranking.fusion import SearchHit

_TOKEN_RE = re.compile(r"[\wáéíóúüñ]+", re.UNICODE)
_MAX_TOKENS = 12
# operadores FTS5 que, entrecomillados, serían términos literales sin valor
_OPERATOR_WORDS = {"and", "or", "not"}
# palabras vacías ES/EN habituales en preguntas: no aportan al BM25 y con
# semántica AND pueden anular el recall de la consulta
_STOPWORDS = {
    "que", "qué", "cual", "cuál", "quien", "quién", "como", "cómo",
    "donde", "dónde", "cuando", "cuándo", "por", "para", "con", "sin", "del",
    "los", "las", "una", "unos", "unas", "sobre", "entre", "hacia", "the",
    "what", "which", "who", "how", "does", "did", "was", "were",
}


def fts_match_query(query: str, *, drop_stopwords: bool = True) -> str:
    """Convierte la consulta libre en una consulta FTS5 segura.

    Se trocea en términos, se descartan operadores literales y palabras vacías,
    se escapan entre comillas (la sintaxis de FTS5 trataría comillas,
    paréntesis o guiones como operadores) y se unen con AND implícito. Términos
    de menos de 2 caracteres se descartan.
    """
    tokens = [token.lower() for token in _TOKEN_RE.findall(query) if len(token) >= 2]
    tokens = [token for token in tokens if token not in _OPERATOR_WORDS]
    if drop_stopwords:
        tokens = [token for token in tokens if token not in _STOPWORDS]
    tokens = tokens[:_MAX_TOKENS]
    if not tokens:
        return ""
    return " ".join(f'"{token}"' for token in tokens)


class LexicalSearch:
    """Búsqueda BM25 sobre FTS5 con filtros de metadatos."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def search(
        self,
        query: str,
        limit: int = 20,
        *,
        subject: str | None = None,
        document_id: str | None = None,
        format: str | None = None,
        content_type: str | None = None,
    ) -> list[SearchHit]:
        match = fts_match_query(query)
        if not match:
            return []

        statement = text(
            """
            SELECT c.id, c.document_id, c.content, c.chapter, c.section,
                   c.page_start, c.page_end, c.content_type,
                   d.title, d.subject, d.format, d.original_path,
                   bm25(chunks_fts) AS rank
            FROM chunks_fts f
            JOIN chunks c ON c.rowid = f.rowid
            JOIN documents d ON d.id = c.document_id
            WHERE chunks_fts MATCH :match
              AND (:subject IS NULL OR d.subject = :subject)
              AND (:document_id IS NULL OR c.document_id = :document_id)
              AND (:format IS NULL OR d.format = :format)
              AND (:content_type IS NULL OR c.content_type = :content_type)
            ORDER BY rank
            LIMIT :limit
            """
        )
        session = self._session_factory()
        try:
            rows = session.execute(
                statement,
                {
                    "match": match,
                    "subject": subject,
                    "document_id": document_id,
                    "format": format,
                    "content_type": content_type,
                    "limit": limit,
                },
            ).mappings().all()
            if not rows:
                # fallback OR: la AND estricta puede quedar vacía aunque los
                # términos clave existan; BM25 ordena por relevancia igualmente
                or_match = " OR ".join(_TOKEN_RE.findall(match))
                if or_match and or_match != match:
                    rows = session.execute(
                        statement,
                        {
                            "match": or_match,
                            "subject": subject,
                            "document_id": document_id,
                            "format": format,
                            "content_type": content_type,
                            "limit": limit,
                        },
                    ).mappings().all()
        finally:
            session.close()

        hits: list[SearchHit] = []
        for row in rows:
            rank = float(row["rank"])
            hits.append(
                SearchHit(
                    chunk_id=row["id"],
                    document_id=row["document_id"],
                    document_title=row["title"],
                    content=row["content"],
                    chapter=row["chapter"],
                    section=row["section"],
                    page_start=row["page_start"],
                    page_end=row["page_end"],
                    content_type=row["content_type"],
                    subject=row["subject"],
                    format=row["format"],
                    file_path=row["original_path"],
                    score=round(1.0 / (1.0 + abs(rank)), 6),
                    score_lexical=round(1.0 / (1.0 + abs(rank)), 6),
                    sources=["lexical"],
                )
            )
        return hits
