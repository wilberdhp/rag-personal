"""Optimización y estabilidad (Fase 9): copias de seguridad, índices,
benchmark y evaluación del RAG."""

from app.maintenance.backup import BackupError, create_backup, list_backups, restore_backup
from app.maintenance.benchmark import run_benchmark
from app.maintenance.evaluator import run_evaluation
from app.maintenance.reindex import index_status, rebuild_indexes

__all__ = [
    "BackupError",
    "create_backup",
    "index_status",
    "list_backups",
    "rebuild_indexes",
    "restore_backup",
    "run_benchmark",
    "run_evaluation",
]
