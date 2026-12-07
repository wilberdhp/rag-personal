# Manual de operaciones (Fase 9)

Runbook de mantenimiento para el uso diario: copias de seguridad,
restauración, reconstrucción de índices, rendimiento, memoria y evaluación
del RAG. Todo se puede hacer desde la interfaz (Configuración →
«Mantenimiento (Fase 9)» y Sistema → «Evaluación del RAG») o con la API.

## Copias de seguridad (§19)

- `POST /api/v1/system/backup?label=opcional` — crea `<data>/backups/backup-<fecha>[-etiqueta].zip`
  con la base SQLite (copia consistente vía la API de backup de SQLite, con
  `integrity_check` en el manifest), el árbol `documents/` original y
  `manifest.json` (fecha, tamaños, SHA-256 de la base, recuento de ficheros).
- `GET /api/v1/system/backups` — lista las copias con su integridad.
- `POST /api/v1/system/restore {"name": "backup-…zip"}` — restaura base y
  documentos. Valida el nombre (sin path traversal), comprueba
  `integrity_check` de la base antes de reemplazar y opera solo dentro de
  `data_dir`. La interfaz pide confirmación explícita antes de restaurar.

Frecuencia recomendada: copia antes de cada cambio grande (reindexado con
re-embedding, actualización de la aplicación) y al importar lotes de
documentos.

## Reconstrucción de índices (§21)

- `GET /api/v1/system/indexes` — estado real: documentos, fragmentos, filas
  FTS y consistencia (`needs_reindex`).
- `POST /api/v1/system/reindex {"reembed": false}` — reconstruye el índice
  léxico con el comando oficial de FTS5 (`chunks_fts 'rebuild'`), que recalcula
  el índice desde los fragmentos reales.
- `{"reembed": true}` — además re-embeda todos los documentos con el indexador
  habitual de la Fase 3 si Qdrant responde; si no responde, lo informa y no
  toca el índice vectorial. Cualquier interrupción se registra en la respuesta.

Úsalo si la búsqueda deja de devolver resultados tras un reinicio abrupto, o
si `GET /system/indexes` reporta inconsistencia.

## Rendimiento (§21)

- `POST /api/v1/system/benchmark {"queries": 10, "top_k": 8}` — mide latencias
  reales (p50/p95) de la vía léxica y, si Ollama y Qdrant responden, de la
  híbrida; las consultas se construyen a partir de fragmentos reales y el
  resultado se persiste. `GET /api/v1/system/benchmarks` muestra el historial.
- Sin datos el benchmark lo dice; sin servicios semánticos mide solo la vía
  léxica y lo explica en `notes`.

## Memoria (§18)

- `GET /api/v1/system/memory` — RSS real del proceso de la API y objetos en
  GC.
- `POST /api/v1/system/memory/unload` — pide a Ollama descargar el modelo de
  chat (`keep_alive=0`); si Ollama no está disponible devuelve 503.

Los límites de trabajo pesado (OCR por páginas, imágenes analizadas por
documento, lotes de embedding) ya existen como configuración editable
(§18/§20) en la sección Multimodal de Configuración.

## Evaluación del RAG (§21/§22)

1. Añade casos: pregunta, documento que debería recuperarse y (opcional)
   fragmento esperado — interfaz «Evaluación del RAG» o
   `POST /api/v1/eval/cases`.
2. Ejecuta: `POST /api/v1/eval/run {"top_k": 5, "use_hybrid": false}`.
3. Registra por caso: resultados recuperados, acierto, rango, precisión de
   citas (fracción de resultados que pertenecen a la fuente esperada) y
   coincidencia del fragmento; agrega hit@k, MRR y precisión media.
4. Compara corridas (historial persistido) antes y después de cambiar la
   configuración RAG (chunking, top-k, umbral) o de reindexar.

Las métricas salen siempre de recuperación real: si un caso no encuentra su
fuente, la corrida lo registra tal cual.
