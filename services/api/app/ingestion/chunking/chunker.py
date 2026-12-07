"""Chunking estructural (Fase 2).

Prioridad de la especificación (sección 8):
1. Respetar capítulos (encabezados de nivel 1).
2. Respetar encabezados (niveles siguientes).
3. Respetar párrafos (división por frases solo como último recurso).
4. Mantener tablas y código atómicos (nunca se parten).
5. Límites de tokens solo cuando sea necesario (400-700 recomendado, por
   defecto 512) con solapamiento configurable.

Cada fragmento conserva: capítulo, sección, ruta de encabezados y páginas de
origen, de modo que cualquier cita sea verificable contra el documento original.
"""

from __future__ import annotations

import re

from app.ingestion.structures import ChunkDraft, ParsedDocument

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+")


def estimate_tokens(text: str) -> int:
    """Aproximación ligera (~4 caracteres por token).

    Sustituible en la Fase 3 por el tokenizer del modelo de embeddings sin
    cambiar la interfaz del chunker.
    """
    return max(1, (len(text) + 3) // 4)


class StructuralChunker:
    """Convierte un ``ParsedDocument`` en fragmentos con metadatos estructurales."""

    def __init__(self, size_tokens: int = 512, overlap_tokens: int = 80) -> None:
        self.size = max(128, int(size_tokens))
        self.overlap = max(0, min(int(overlap_tokens), self.size - 64))

    def chunk(self, parsed: ParsedDocument) -> list[ChunkDraft]:
        drafts: list[ChunkDraft] = []
        stack: list[str] = []       # encabezados abiertos (por profundidad)
        chapter: str | None = None
        section: str | None = None
        buf: list[str] = []         # párrafos acumulados
        buf_pages: list[int] = []

        def page_range() -> tuple[int | None, int | None]:
            if not buf_pages:
                return None, None
            return min(buf_pages), max(buf_pages)

        def heading_path() -> str | None:
            return " > ".join(stack) if stack else None

        def flush() -> None:
            """Cierra el buffer en un fragmento y deja el solapamiento como arranque."""
            nonlocal buf, buf_pages
            if not buf:
                return
            content = "\n\n".join(buf).strip()
            if content:
                start, end = page_range()
                drafts.append(
                    ChunkDraft(
                        content=content,
                        token_count=estimate_tokens(content),
                        content_type="text",
                        page_start=start,
                        page_end=end,
                        chapter=chapter,
                        section=section,
                        heading_path=heading_path(),
                    )
                )
            tail = self._tail(content)
            buf = [tail] if tail else []
            buf_pages = []

        for block in parsed.blocks:
            if block.type == "heading":
                flush()
                level = block.level or 1
                del stack[level - 1:]
                stack.append(block.text)
                if level <= 1:
                    chapter = block.text
                    section = None
                elif level == 2:
                    section = block.text
                # el encabezado abre el siguiente fragmento (mejora citas y recuperación)
                buf.append(block.text)
                if block.page:
                    buf_pages.append(block.page)
                continue

            if block.type in ("table", "code"):
                # atómicos: nunca se parten (sección 8.4)
                flush()
                drafts.append(
                    ChunkDraft(
                        content=block.text,
                        token_count=estimate_tokens(block.text),
                        content_type="table" if block.type == "table" else "code",
                        page_start=block.page,
                        page_end=block.page,
                        chapter=chapter,
                        section=section,
                        heading_path=heading_path(),
                    )
                )
                continue

            # párrafo normal
            tokens = estimate_tokens(block.text)
            current = estimate_tokens("\n\n".join(buf)) if buf else 0
            if current + tokens > self.size and current > 0:
                flush()
            if tokens > self.size:
                # párrafo mayor que el límite: división por frases como último recurso
                for part in self._split_paragraph(block.text):
                    drafts.append(
                        ChunkDraft(
                            content=part,
                            token_count=estimate_tokens(part),
                            content_type="text",
                            page_start=block.page,
                            page_end=block.page,
                            chapter=chapter,
                            section=section,
                            heading_path=heading_path(),
                        )
                    )
                continue
            buf.append(block.text)
            if block.page:
                buf_pages.append(block.page)

        flush()
        return drafts

    def _tail(self, content: str) -> str:
        """Últimos ~overlap tokens del fragmento cerrado (arranque del siguiente)."""
        if self.overlap <= 0 or not content:
            return ""
        tail = content[-self.overlap * 4 :]
        space = tail.find(" ")
        if space != -1:
            tail = tail[space + 1:]
        return tail.strip()

    def _split_paragraph(self, text: str) -> list[str]:
        """Divide un párrafo mayor que el límite, respetando frases."""
        sentences = [s for s in _SENTENCE_SPLIT_RE.split(text) if s.strip()]
        if len(sentences) <= 1:
            step = self.size * 4
            return [text[i:i + step].strip() for i in range(0, len(text), step) if text[i:i + step].strip()]
        parts: list[str] = []
        current: list[str] = []
        current_tokens = 0
        for sentence in sentences:
            tokens = estimate_tokens(sentence)
            if current and current_tokens + tokens > self.size:
                parts.append(" ".join(current))
                current, current_tokens = [], 0
            current.append(sentence)
            current_tokens += tokens
        if current:
            parts.append(" ".join(current))
        return parts
