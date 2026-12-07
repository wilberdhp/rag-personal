"""Endpoints de mantenimiento (Fase 9, §21/§18/§19, prefijo ``/system``).

Copias de seguridad (crear, listar, restaurar), reconstrucción de índices,
benchmark de rendimiento y memoria del proceso. Todas las operaciones son
reales y reportan con honestidad lo que no pudieron hacer.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.api.deps import EngineDep, SessionFactoryDep, SettingsDep
from app.maintenance import (
    BackupError,
    create_backup,
    index_status,
    list_backups,
    rebuild_indexes,
    restore_backup,
    run_benchmark,
)
from app.schemas.maintenance import (
    BackupSummaryOut,
    BenchmarkRequest,
    IndexStatusOut,
    ReindexRequest,
    RestoreRequest,
)

router = APIRouter(prefix="/system", tags=["maintenance"])


# --- copias de seguridad (§19) ---------------------------------------------------


@router.post("/backup", response_model=BackupSummaryOut, status_code=201, summary="Crea una copia de seguridad")
def post_backup(settings: SettingsDep, label: str | None = None) -> BackupSummaryOut:
    try:
        summary = create_backup(settings, label=label)
    except BackupError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return BackupSummaryOut(name=summary["name"], bytes=summary["db_bytes"], documents_files=summary["documents_files"], integrity_check=summary["integrity_check"])


@router.get("/backups", response_model=list[BackupSummaryOut], summary="Lista las copias disponibles")
def get_backups(settings: SettingsDep) -> list[BackupSummaryOut]:
    return [BackupSummaryOut(**entry) for entry in list_backups(settings)]


@router.post("/restore", summary="Restaura base y documentos desde una copia")
def post_restore(settings: SettingsDep, engine: EngineDep, body: RestoreRequest) -> dict:
    try:
        return restore_backup(settings, body.name, engine=engine)
    except BackupError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


# --- índices ---------------------------------------------------------------------


@router.get("/indexes", response_model=IndexStatusOut, summary="Estado real de los índices")
def get_indexes(factory: SessionFactoryDep) -> IndexStatusOut:
    session = factory()
    try:
        return IndexStatusOut(**index_status(session))
    finally:
        session.close()


@router.post("/reindex", summary="Reconstruye el índice léxico (FTS) y opcionalmente el vectorial")
def post_reindex(factory: SessionFactoryDep, settings: SettingsDep, body: ReindexRequest) -> dict:
    session = factory()
    try:
        return rebuild_indexes(session, settings, reembed=body.reembed)
    finally:
        session.close()


# --- rendimiento (§21 «Pruebas de rendimiento») ------------------------------------


@router.post("/benchmark", summary="Mide latencias reales de búsqueda (p50/p95) y las persiste")
def post_benchmark(factory: SessionFactoryDep, settings: SettingsDep, body: BenchmarkRequest) -> dict:
    session = factory()
    try:
        return run_benchmark(session, factory, settings, queries=body.queries, top_k=body.top_k)
    finally:
        session.close()


@router.get("/benchmarks", summary="Últimas mediciones de rendimiento")
def get_benchmarks(factory: SessionFactoryDep, limit: int = 5) -> list[dict]:
    from sqlalchemy import select

    from app.models import BenchmarkResult

    session = factory()
    try:
        rows = session.execute(
            select(BenchmarkResult).order_by(BenchmarkResult.created_at.desc()).limit(min(limit, 20))
        ).scalars().all()
        return [
            {
                "id": row.id,
                "queries": row.queries,
                "lexical_p50_ms": row.lexical_p50_ms,
                "lexical_p95_ms": row.lexical_p95_ms,
                "hybrid_p50_ms": row.hybrid_p50_ms,
                "hybrid_p95_ms": row.hybrid_p95_ms,
                "hybrid_available": row.hybrid_available,
                "index_counts": row.index_counts,
                "notes": row.notes,
                "created_at": row.created_at.isoformat(),
            }
            for row in rows
        ]
    finally:
        session.close()


# --- memoria (§18: limitar y vigilar recursos) --------------------------------------


@router.get("/memory", summary="Memoria real del proceso de la API")
def get_memory() -> dict:
    rss_kb = None
    try:
        with open("/proc/self/status", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("VmRSS:"):
                    rss_kb = int(line.split()[1])
                    break
    except OSError:
        rss_kb = None
    import gc

    return {
        "rss_kb": rss_kb,
        "rss_mb": round(rss_kb / 1024, 1) if rss_kb else None,
        "gc_objects": len(gc.get_objects()),
    }


@router.post("/memory/unload", summary="Descarga modelos de Ollama (keep_alive=0) si está disponible")
def post_unload(settings: SettingsDep, model: str | None = None) -> dict:
    import httpx

    target = model or settings.chat_model
    if not target:
        raise HTTPException(status_code=409, detail="No hay modelo configurado que descargar.")
    try:
        with httpx.Client(timeout=30.0) as client:
            response = client.post(
                f"{settings.ollama_url}/api/generate",
                json={"model": target, "prompt": "", "keep_alive": 0},
            )
            response.raise_for_status()
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Ollama no disponible: no se pudo descargar el modelo.") from exc
    return {"unloaded": target, "note": "Petición de descarga enviada (keep_alive=0)."}

