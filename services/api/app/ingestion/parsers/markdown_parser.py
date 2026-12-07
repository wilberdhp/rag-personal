"""Parser de Markdown a bloques estructurados (Fase 2).

Convierte encabezados (#), párrafos, tablas (|...|) y bloques de código (```)
en la estructura común del pipeline. Los bloques de código sin cerrar también
se emiten (no se descarta contenido).
"""

from __future__ import annotations

import re

from app.ingestion.parsers.language import detect_language
from app.ingestion.structures import Block, ParsedDocument

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_TABLE_SEPARATOR_RE = re.compile(r"^\|?[\s:\-|]+\|?$")


class MarkdownParser:
    """Parser sin dependencias externas para Markdown estándar."""

    name = "markdown"

    def parse(self, text: str) -> ParsedDocument:
        blocks: list[Block] = []
        title: str | None = None
        para: list[str] = []
        table: list[str] = []
        code: list[str] | None = None

        def flush_para() -> None:
            if para:
                content = "\n".join(para).strip()
                if content:
                    blocks.append(Block("paragraph", content))
                para.clear()

        def flush_table() -> None:
            if table:
                rows = [r for r in table if not _TABLE_SEPARATOR_RE.match(r)]
                if rows:
                    blocks.append(Block("table", "\n".join(rows)))
                table.clear()

        for raw in text.splitlines():
            line = raw.rstrip()
            stripped = line.strip()

            if code is not None:
                if stripped.startswith("```"):
                    blocks.append(Block("code", "\n".join(code).strip()))
                    code = None
                else:
                    code.append(raw)
                continue

            if stripped.startswith("```"):
                flush_para()
                flush_table()
                code = []
                continue

            if stripped.startswith("|") and stripped.endswith("|") and len(stripped) > 1:
                flush_para()
                table.append(stripped)
                continue

            # cualquier otra línea cierra una tabla abierta
            flush_table()

            match = _HEADING_RE.match(stripped)
            if match:
                flush_para()
                level = len(match.group(1))
                heading_text = match.group(2).strip()
                if level == 1 and title is None:
                    title = heading_text
                blocks.append(Block("heading", heading_text, level=level))
                continue

            if not stripped:
                flush_para()
                continue

            para.append(stripped)

        if code is not None:
            blocks.append(Block("code", "\n".join(code).strip()))
        flush_para()
        flush_table()

        return ParsedDocument(
            title=title,
            language=detect_language(text),
            blocks=blocks,
            extractor=self.name,
        )
