"""Escáner de bóvedas Obsidian (Fase 5, §11).

Lee los archivos Markdown de la bóveda y extrae, por nota:

- YAML frontmatter (título, etiquetas, asignatura...).
- Enlaces internos ``[[Destino]]``, ``[[Destino|alias]]`` y ``[[Destino#Sección]]``.
- Encabezados (``#`` a ``######``) para conservar la estructura.
- Etiquetas ``#tag`` del cuerpo cuando el frontmatter no las trae.

La exclusión de carpetas (``.obsidian`` siempre, más las configuradas) y la
inclusión selectiva se aplican durante el recorrido. El hash SHA-256 se calcula
solo si cambió el mtime respecto al mapa previo, para que la vigilancia sea
barata (§11: "hashes y vigilancia para sincronizar incrementalmente").

El escáner es de solo lectura: nunca escribe en la bóveda.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import yaml

_VAULT_INTERNAL_DIR = ".obsidian"
_FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?", re.DOTALL)
_WIKILINK_RE = re.compile(r"\[\[([^\[\]|#]+)(?:#[^\[\]|]*)?(?:\|[^\[\]]*)?\]\]")
_TAG_RE = re.compile(r"(?:^|\s)#([\wáéíóúüñ/_-]{2,})", re.MULTILINE)
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$", re.MULTILINE)


@dataclass
class ScannedNote:
    """Una nota Markdown encontrada en la bóveda."""

    abs_path: Path
    rel_path: str  # separador "/" normalizado, con .md
    title: str  # frontmatter title > primera línea # > nombre de archivo
    mtime: float
    size: int
    sha256: str
    frontmatter: dict = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)
    links: list[str] = field(default_factory=list)  # destinos [[...]] sin resolver
    headings: list[str] = field(default_factory=list)
    content: str = ""  # cuerpo sin frontmatter (solo si se pide contenido)


def parse_frontmatter(raw: str) -> tuple[dict, str]:
    """Separa el YAML frontmatter del cuerpo (sin fallar en YAML inválido)."""
    match = _FRONTMATTER_RE.match(raw)
    if not match:
        return {}, raw
    try:
        data = yaml.safe_load(match.group(1))
    except yaml.YAMLError:
        return {}, raw
    if not isinstance(data, dict):
        return {}, raw
    body = raw[match.end():]
    return data, body


def parse_wikilinks(body: str) -> list[str]:
    """Destinos de los enlaces internos, sin duplicados y en orden de aparición."""
    seen: dict[str, None] = {}
    for target in _WIKILINK_RE.findall(body):
        cleaned = target.strip()
        if cleaned:
            seen.setdefault(cleaned, None)
    return list(seen)


def parse_headings(body: str) -> list[str]:
    return [text.strip() for _, text in _HEADING_RE.findall(body)]


def normalize_tags(value: object) -> list[str]:
    """Normaliza etiquetas de frontmatter (lista, cadena o coma)."""
    if value is None:
        return []
    if isinstance(value, str):
        parts = value.replace(",", " ").split()
    elif isinstance(value, (list, tuple)):
        parts = [str(item) for item in value]
    else:
        return []
    tags: list[str] = []
    for part in parts:
        tag = part.lstrip("#").strip()
        if tag and tag.lower() not in {t.lower() for t in tags}:
            tags.append(tag)
    return tags


def _title_from(note_path: Path, frontmatter: dict, body: str) -> str:
    title = frontmatter.get("title") or frontmatter.get("título")
    if isinstance(title, str) and title.strip():
        return title.strip()
    first_heading = _HEADING_RE.search(body)
    if first_heading and first_heading.group(2).strip():
        return first_heading.group(2).strip()
    return note_path.stem


def _is_excluded(rel_parts: tuple[str, ...], excludes: set[str]) -> bool:
    return any(part in excludes for part in rel_parts[:-1])


def _is_included(rel_parts: tuple[str, ...], includes: set[str]) -> bool:
    if not includes:
        return True
    return any(part in includes for part in rel_parts[:-1])


def _sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(65536), b""):
            digest.update(block)
    return digest.hexdigest()


def scan_vault(
    vault_path: Path,
    *,
    include_dirs: list[str] | None = None,
    exclude_dirs: list[str] | None = None,
    previous: dict[str, tuple[float, int, str]] | None = None,
    with_content: bool = False,
) -> list[ScannedNote]:
    """Recorre la bóveda y devuelve las notas Markdown válidas.

    ``previous`` mapea rel_path → (mtime, size, sha256): si el archivo no cambió,
    se reutiliza el hash sin releer el contenido (sync incremental barato).
    """
    excludes = {_VAULT_INTERNAL_DIR, *(e.strip("/") for e in (exclude_dirs or []) if e.strip())}
    includes = {i.strip("/") for i in (include_dirs or []) if i.strip()}
    previous = previous or {}
    notes: list[ScannedNote] = []

    for path in sorted(vault_path.rglob("*.md")):
        rel_parts = tuple(path.relative_to(vault_path).parts)
        if not rel_parts:
            continue
        if _is_excluded(rel_parts, excludes) or not _is_included(rel_parts, includes):
            continue
        try:
            stat = path.stat()
        except OSError:
            continue
        rel = "/".join(rel_parts)
        cached = previous.get(rel)
        if cached and cached[0] == stat.st_mtime and cached[1] == stat.st_size:
            sha = cached[2]
        else:
            sha = _sha256_of(path)

        frontmatter: dict = {}
        body = ""
        if sha != (cached[2] if cached else None) or with_content:
            try:
                raw = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            frontmatter, body = parse_frontmatter(raw)

        # etiquetas: frontmatter + #tag del cuerpo, fusionadas sin duplicados
        tags = normalize_tags(frontmatter.get("tags") or frontmatter.get("etiquetas"))
        known = {tag.lower() for tag in tags}
        for tag in sorted(_TAG_RE.findall(body)):
            if tag.lower() not in known:
                tags.append(tag)
                known.add(tag.lower())
        links = parse_wikilinks(body) if body or frontmatter else []
        headings = parse_headings(body) if body else []

        notes.append(
            ScannedNote(
                abs_path=path,
                rel_path=rel,
                title=_title_from(path, frontmatter, body),
                mtime=stat.st_mtime,
                size=stat.st_size,
                sha256=sha,
                frontmatter=frontmatter,
                tags=tags,
                links=links,
                headings=headings,
                content=body if with_content else "",
            )
        )
    return notes


def note_key_map(notes: list[ScannedNote]) -> dict[str, ScannedNote]:
    """Índice de notas por clave de resolución de wikilinks (título y rutas)."""
    keys: dict[str, ScannedNote] = {}
    for note in notes:
        stem = note.abs_path.stem
        rel_no_ext = note.rel_path[: -len(".md")]
        keys.setdefault(stem.lower(), note)
        keys.setdefault(rel_no_ext.lower(), note)
        title_key = note.title.strip().lower()
        if title_key:
            keys.setdefault(title_key, note)
    return keys


def find_broken_links(notes: list[ScannedNote]) -> dict[str, list[str]]:
    """Enlaces internos que no resuelven a ninguna nota de la bóveda (§11)."""
    keys = note_key_map(notes)
    broken: dict[str, list[str]] = {}
    for note in notes:
        missing = [
            link for link in note.links if link.strip().lower() not in keys
        ]
        if missing:
            broken[note.rel_path] = missing
    return broken


def file_modified_at(note: ScannedNote) -> datetime:
    return datetime.fromtimestamp(note.mtime, tz=timezone.utc)
