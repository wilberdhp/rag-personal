"""Copias de seguridad (Fase 9, §19): «Copias de seguridad de SQLite,
documentos y notas según la configuración».

Cada copia es un ZIP en ``<data_dir>/backups/`` con:

- ``metadata/app.db``: copia consistente de SQLite vía la API de backup
  (segura aunque la base esté en uso), con ``integrity_check`` registrado.
- ``documents/``: los archivos originales importados.
- ``manifest.json``: fecha, tamaños, hashes y recuento de documentos.

La restauración valida el nombre del fichero (sin path traversal), comprueba
la integridad de la base antes de reemplazar y opera solo dentro de
``data_dir`` (§19).
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import Settings

_BACKUP_NAME = re.compile(r"^backup-[A-Za-z0-9_:\-.]+\.zip$")


class BackupError(Exception):
    """Error controlado de copia/restauración."""


def backups_dir(settings: Settings) -> Path:
    directory = settings.data_dir / "backups"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _db_path(settings: Settings) -> Path:
    url = settings.database_url
    if not url.startswith("sqlite:///"):
        raise BackupError("La copia de seguridad solo cubre SQLite (configuración actual no soportada).")
    return Path(url.removeprefix("sqlite:///"))


def create_backup(settings: Settings, *, label: str | None = None) -> dict:
    """Crea una copia consistente y devuelve su resumen (honesto, real)."""
    db_path = _db_path(settings)
    if not db_path.exists():
        raise BackupError("No existe la base de datos aún: nada que copiar.")

    handle = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    snapshot_path = Path(handle.name)
    handle.close()
    try:
        with sqlite3.connect(db_path) as source, sqlite3.connect(snapshot_path) as snapshot_conn:
            source.backup(snapshot_conn)  # copia consistente aunque la base esté en uso
        integrity = sqlite3.connect(snapshot_path).execute("PRAGMA integrity_check").fetchone()[0]

        documents_root = settings.data_dir / "documents"
        files: list[Path] = sorted(p for p in documents_root.rglob("*") if p.is_file())
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
        suffix = f"-{re.sub(r'[^A-Za-z0-9_-]', '-', label)[:40]}" if label else ""
        target = backups_dir(settings) / f"backup-{timestamp}{suffix}.zip"

        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
            bundle.write(snapshot_path, arcname="metadata/app.db")
            for file_path in files:
                bundle.write(file_path, arcname=f"documents/{file_path.relative_to(documents_root)}")
            bundle.writestr(
                "manifest.json",
                json.dumps(
                    {
                        "created_at": datetime.now(timezone.utc).isoformat(),
                        "label": label,
                        "integrity_check": integrity,
                        "db_sha256": _sha256(snapshot_path),
                        "db_bytes": snapshot_path.stat().st_size,
                        "documents_files": len(files),
                        "documents_bytes": sum(p.stat().st_size for p in files),
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
            )
        return {"name": target.name, "db_bytes": snapshot_path.stat().st_size, "documents_files": len(files), "integrity_check": integrity}
    finally:
        snapshot_path.unlink(missing_ok=True)


def list_backups(settings: Settings) -> list[dict]:
    """Lista las copias con los datos del manifest (sin leerlo si falta)."""
    result: list[dict] = []
    for path in sorted(backups_dir(settings).glob("backup-*.zip"), reverse=True):
        entry: dict = {"name": path.name, "bytes": path.stat().st_size, "created_at": None}
        try:
            with zipfile.ZipFile(path) as bundle:
                if "manifest.json" in bundle.namelist():
                    manifest = json.loads(bundle.read("manifest.json"))
                    entry["created_at"] = manifest.get("created_at")
                    entry["documents_files"] = manifest.get("documents_files")
                    entry["integrity_check"] = manifest.get("integrity_check")
        except (zipfile.BadZipFile, json.JSONDecodeError):
            entry["error"] = "copia ilegible"
        result.append(entry)
    return result


def restore_backup(settings: Settings, name: str, *, engine=None) -> dict:
    """Restaura base y documentos desde una copia válida (solo dentro de data_dir)."""
    if not _BACKUP_NAME.match(name):
        raise BackupError("Nombre de copia no válido.")
    target = (backups_dir(settings) / name).resolve()
    if target.parent != backups_dir(settings).resolve() or not target.exists():
        raise BackupError("La copia indicada no existe.")

    with zipfile.ZipFile(target) as bundle:
        names = bundle.namelist()
        if "metadata/app.db" not in names:
            raise BackupError("La copia no contiene la base de datos.")
        with tempfile.TemporaryDirectory() as staging:
            bundle.extractall(staging)
            staged = Path(staging)
            db_copy = staged / "metadata" / "app.db"
            integrity = sqlite3.connect(db_copy).execute("PRAGMA integrity_check").fetchone()[0]
            if integrity != "ok":
                raise BackupError(f"La base de la copia no pasa integrity_check ({integrity}).")

            db_target = _db_path(settings)
            db_target.parent.mkdir(parents=True, exist_ok=True)
            if engine is not None:
                engine.dispose()  # cerrar conexiones antes de reemplazar el fichero
            shutil.copy2(db_copy, db_target)

            documents_root = settings.data_dir / "documents"
            restored_files = 0
            if (staged / "documents").exists():
                if documents_root.exists():
                    shutil.rmtree(documents_root)
                shutil.copytree(staged / "documents", documents_root)
                restored_files = sum(1 for p in documents_root.rglob("*") if p.is_file())
            return {"restored": name, "integrity_check": integrity, "documents_files": restored_files}
