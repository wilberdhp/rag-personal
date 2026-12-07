"""Vigilancia de la bóveda por sondeo (Fase 5, §11: sincronización automática).

Un hilo en segundo plano reescanea la bóveda cada N segundos (configurable vía
``PKAI_OBSIDIAN_SYNC_INTERVAL_SECONDS``) cuando ``obsidian_auto_sync`` está
activado y existe una bóveda configurada. El escaneo reutiliza hashes por mtime
(``scan_vault(previous=...)``), así que el sondeo es barato: solo releen los
archivos modificados. Si la sincronización detecta cambios, encola los trabajos
y el worker de ingesta los procesa como siempre.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.obsidian.service import ObsidianSync, VaultError, get_vault

logger = logging.getLogger(__name__)


class ObsidianWatcher:
    """Hilo daemon que mantiene la biblioteca en sync con la bóveda."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        settings: Settings,
        on_job_queued: Callable[[str], None] | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._on_job_queued = on_job_queued
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._run, name="obsidian-watcher", daemon=True
        )
        self._thread.start()
        logger.info(
            "Vigilancia de Obsidian activa (sondeo cada %d s si hay bóveda y auto_sync)",
            self._settings.obsidian_sync_interval_seconds,
        )

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None

    def _run(self) -> None:
        sync = ObsidianSync(self._session_factory, self._settings, self._on_job_queued)
        interval = self._settings.obsidian_sync_interval_seconds
        while not self._stop_event.wait(interval):
            session = self._session_factory()
            try:
                vault = get_vault(session)
                enabled = bool(vault and vault.auto_sync)
            except Exception:  # pragma: no cover - depende del entorno
                enabled = False
            finally:
                session.close()
            if not enabled:
                continue
            try:
                sync.sync()
            except VaultError as exc:
                logger.warning("Vigilancia de la bóveda: %s", exc)
            except Exception as exc:  # pragma: no cover - depende del entorno
                logger.error("Sincronización automática falló: %s", type(exc).__name__)
