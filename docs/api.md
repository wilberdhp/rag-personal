# API `/api/v1`

Documentación de los endpoints implementados. La especificación OpenAPI completa (con esquemas y
ejemplos de respuesta) se sirve en **http://127.0.0.1:8000/docs** directamente del backend.

Convenciones: JSON UTF-8, sin autenticación (aplicación local de un solo propietario enlazada a
127.0.0.1), errores con mensaje comprensible, degradación con HTTP 200 e información de estado
(capturada por la UI) en los endpoints de diagnóstico.

## Fase 1 (implementada)

| Método | Ruta | Descripción |
| --- | --- | --- |
| GET | `/api/v1/health` | Salud de la API: base de datos, Ollama y Qdrant con latencias. `status: ok` mientras la API+SQLite funcionan. |
| GET | `/api/v1/system/status` | Estado global: app, directorio de datos, SQLite, Ollama (versión, nº de modelos), Qdrant (versión) y estado de los 4 modelos configurados (`installed`: true/false/null). |
| GET | `/api/v1/system/models` | Lista real de modelos instalados en Ollama (`/api/tags`) + estado de los configurados. |
| GET | `/` | Metadatos de la API (nombre, versión, enlaces). |

### Ejemplos

```bash
curl http://127.0.0.1:8000/api/v1/health
curl http://127.0.0.1:8000/api/v1/system/status | jq
curl http://127.0.0.1:8000/api/v1/system/models | jq '.installed[].name'
```

Respuesta típica de `/system/models` (con Ollama caído — degradación honesta):

```json
{
  "ollama_reachable": false,
  "detail": "Ollama no está accesible en http://127.0.0.1:11434: ConnectError",
  "installed": [],
  "configured": {
    "chat": { "configured": "gemma4:12b", "installed": null },
    "advanced_chat": { "configured": "gemma4:26b", "installed": null },
    "embedding": { "configured": "embeddinggemma", "installed": null },
    "vision": { "configured": null, "installed": null },
    "available": []
  }
}
```

`installed: null` significa "no comprobable" (Ollama inaccesible o modelo sin configurar); la UI
nunca lo muestra como "No instalado".

## Fase 2 (implementada) — Biblioteca documental

| Método | Ruta | Descripción |
| --- | --- | --- |
| POST | `/api/v1/documents` | Importa un archivo (multipart: `file`, `subject` opcional). Devuelve 201 con `ImportResult`; **409** si es duplicado (mismo SHA-256), 400 si el formato/tamaño/contenido es inválido. |
| GET | `/api/v1/documents` | Listado paginado con filtros `status`, `format`, `subject`, `q` (título o nombre) y `limit`/`offset`. |
| GET | `/api/v1/documents/{id}` | Detalle con metadatos, `chunks_count` y `total_tokens`. |
| GET | `/api/v1/documents/{id}/chunks` | Fragmentos paginados con capítulo, sección, ruta de encabezados, páginas y tipo de contenido. |
| DELETE | `/api/v1/documents/{id}` | Elimina el registro y sus fragmentos; `?purge_file=true` borra también el original (por defecto se conserva). |
| POST | `/api/v1/documents/{id}/reindex` | Reprocesa el documento; detecta modificaciones por hash y actualiza metadatos. 202 con el trabajo en cola; 409 si ya hay trabajo activo. |
| POST | `/api/v1/ingestion` | Importación en lote (multipart `files`), resultado por archivo sin abortar el resto. |
| GET | `/api/v1/ingestion/jobs` | Lista la cola persistente con filtros `status` y `document_id`. |
| GET | `/api/v1/ingestion/jobs/{id}` | Detalle de un trabajo (intentos, detalle, error). |
| POST | `/api/v1/ingestion/jobs/{id}/retry` | Reencola un trabajo en error o cancelado. |
| POST | `/api/v1/ingestion/jobs/{id}/cancel` | **Ampliación documentada (§18)**: cancelación segura; en cola es inmediata, en proceso se marca `cancel_requested` y se aplica en el punto seguro más cercano. |

Estados de documento: `pending` → `processing` → `processed` / `error`. Estados de trabajo:
`queued` → `running` → `completed` / `error` / `cancelled`. Un documento solo es `processed`
tras verificar extracción y fragmentación reales.

### Ejemplos

```bash
# Importar un Markdown con categoría
curl -F "file=@apuntes.md" -F "subject=Física" http://127.0.0.1:8000/api/v1/documents | jq

# Ver fragmentos con su ubicación estructural
curl http://127.0.0.1:8000/api/v1/documents/{id}/chunks | jq '.items[0]'

# Estado de la cola y reintento de un trabajo fallido
curl "http://127.0.0.1:8000/api/v1/ingestion/jobs?status=error" | jq
curl -X POST http://127.0.0.1:8000/api/v1/ingestion/jobs/{job_id}/retry | jq

# Reprocesar tras editar el archivo (detecta modificación por hash)
curl -X POST http://127.0.0.1:8000/api/v1/documents/{id}/reindex | jq
```

Respuesta de importación (201):

```json
{
  "status": "created",
  "message": "Documento importado y encolado para procesamiento.",
  "document": { "id": "…", "title": "Cinemática — apuntes de física", "status": "pending", … },
  "job": { "id": "…", "job_type": "import", "status": "queued", … }
}
```

Además, `GET /api/v1/system/status` incluye ahora `counts` con los contadores reales de la
biblioteca: `{ "documents": n, "chunks": n, "pages": n, "active_jobs": n }`.

## Fase 3 (implementada) — Motor RAG

| Método | Ruta | Descripción |
| --- | --- | --- |
| POST | `/api/v1/search` | Búsqueda híbrida (semántica Qdrant + léxica FTS5/BM25) fusionada por RRF. Filtros: `subject`, `document_id`, `format`, `content_type`, `top_k`. Devuelve fragmentos con metadatos de cita, `mode_used`, `warnings` (degradación honesta) y `took_ms`. Registra el historial. |
| GET | `/api/v1/search/history` | Últimas búsquedas registradas (límite configurable). |
| POST | `/api/v1/chat` | Chat RAG con **streaming SSE**: eventos `meta` (conversación/modelo), `context` (fuentes recuperadas con metadatos), `token` (texto incremental), `done` (citas finales, `no_evidence`) y `error` (mensajes comprensibles). Modos `biblioteca` (solo fuentes; sin evidencia responde sin llamar al modelo) y `aprendizaje` (tutor que marca sus explicaciones). Cita por cuerpo: `message`, `conversation_id`, `mode`, `subject`, `document_ids`, `top_k`. |
| GET | `/api/v1/conversations` | Lista conversaciones con nº de mensajes (persisten en SQLite). |
| GET | `/api/v1/conversations/{id}` | Conversación completa con mensajes y citas. |
| DELETE | `/api/v1/conversations/{id}` | Elimina la conversación y sus mensajes (cascada). |

Comportamiento clave (§9): las citas se generan a partir de los metadatos recuperados (nunca
inventadas por el modelo); todo resultado de Qdrant se valida contra SQLite para excluir puntos
huérfanos; sin Ollama/Qdrant la búsqueda sigue por la vía disponible con `warnings` explicativos.

### Ejemplos (Fase 3)

```bash
# Búsqueda híbrida con filtro por categoría
curl -X POST http://127.0.0.1:8000/api/v1/search \
  -H "Content-Type: application/json" \
  -d '{"query": "velocidad media", "subject": "Física"}' | jq '.items[0]'

# Chat en streaming (SSE): los eventos llegan línea a línea
curl -N -X POST http://127.0.0.1:8000/api/v1/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "¿Cómo se define la velocidad media?", "mode": "biblioteca"}'

# Conversaciones persistidas
curl http://127.0.0.1:8000/api/v1/conversations | jq '.[0].title'
curl http://127.0.0.1:8000/api/v1/conversations/{id} | jq '.messages[].citations'
```

Ejemplo de eventos SSE de `/chat`:

```
data: {"type": "meta", "conversation_id": "…", "mode": "biblioteca", "model": "gemma4:12b"}
data: {"type": "context", "sources": [{"number": 1, "document_title": "Cinemática", "page_start": 2, …}], "search_mode": "hybrid"}
data: {"type": "token", "text": "La velocidad media se define…"}
data: {"type": "done", "message_id": "…", "citations": [ … ], "no_evidence": false}
```

## Fase 4 (implementada) — Configuración

| Método | Ruta | Descripción |
| --- | --- | --- |
| GET | `/api/v1/settings` | Valores efectivos de todas las claves editables (base del `.env` + overrides de `user_settings`) con metadatos (sección, tipo, si reconstruye servicios). |
| PUT | `/api/v1/settings` | Valida y aplica un parche `{ "values": {clave: valor} }`: mismas restricciones que el entorno, URLs solo locales (§19), solapamiento < tamaño de fragmento; persiste en SQLite y reconstruye los servicios RAG si cambió un modelo o URL. Claves protegidas (`data_dir`, `db_url`...) rechazadas con 400. |

También: `GET /api/v1/documents/{id}` incluye ahora `embedding_model` e `indexing_config`
(identidad de indexación, §7) y `GET /documents/{id}/chunks` acepta `limit` hasta 500 para el
explorador. La búsqueda léxica descarta palabras vacías ES/EN y aplica fallback OR cuando la
AND estricta no devuelve resultados (mejora de recall del RAG).

## Fase 5 (implementada) — Obsidian

| Método | Ruta | Descripción |
| --- | --- | --- |
| GET | `/api/v1/obsidian/status` | Estado de la bóveda: configurada o no, ruta, carpetas, auto-sync, carpeta de borradores y contadores reales por estado. |
| POST | `/api/v1/obsidian/configure` | Configura/reconfigura la bóveda: valida que la ruta exista, sanea la carpeta de borradores (relativa, sin `..`), la crea si falta y guarda en `obsidian_vault`. |
| POST | `/api/v1/obsidian/sync` | Sincroniza la bóveda: altas/modificaciones/bajas sobre la biblioteca con trabajos que despiertan al worker (callback post-commit); devuelve el resumen real (+/~/-/omitidas). |
| GET | `/api/v1/obsidian/notes` | Notas con metadatos (frontmatter, etiquetas, encabezados, enlaces) y `broken_links` resueltos entre notas. |
| GET | `/api/v1/obsidian/notes/{id}` | Contenido completo leído de la bóveda (con verificación anti path traversal), URI `obsidian://open` y enlaces rotos. |
| POST | `/api/v1/obsidian/notes` | Crea un **borrador de IA** en la carpeta de borradores con frontmatter (`ia/borrador`, `source: ia`) y sufijo anti colisión: nunca sobrescribe notas (§11). |

Notas técnicas: los archivos permanecen en la bóveda (nunca se copian ni modifican;
`delete_document` no puede borrar nada fuera de `data/documents`, §19); el hash se reutiliza
cuando mtime+tamaño no cambian (vigilancia barata); la sincronización automática usa un hilo de
sondeo que reutiliza hashes y despierta al worker.

## Fase 6 (implementada) — Multimodal

| Método | Ruta | Descripción |
| --- | --- | --- |
| GET | `/api/v1/images/documents/{id}` | Imágenes del documento: origen (`upload`/`pdf-embedded`), página, coordenadas, dimensiones, texto OCR y descripción si existe. |
| GET | `/api/v1/images/{id}/file` | Archivo original servido desde `data/` (nunca modificado, §12.7). |
| GET | `/api/v1/images/{id}/thumbnail` | Miniatura JPEG generada bajo demanda y persistida. |
| POST | `/api/v1/images/{id}/analyze` | Análisis con el modelo de visión (`vision_model`); sin pregunta → descripción canónica que se guarda; 503 honesto si no hay modelo u Ollama está caído. |
| GET | `/api/v1/system/multimodal` | Compatibilidad real (§12): versión de Ollama, modelos de visión/embeddings instalados y prueba de embeddings con dimensiones; sin asumir espacio texto-imagen común. |

Notas técnicas: el OCR corre con tesseract (idiomas realmente instalados; la página de PDF sin
texto se rasteriza a 200 ppp); las imágenes incrustadas se extraen con PyMuPDF conservando
página y rectángulo; los límites `ocr_max_pages`, `images_max_per_document` y
`vision_max_images_analyzed` protegen la RAM (§997) y son editables en Configuración.

## Fase 7 (implementada) — Plataforma de estudio (prefijo `/api/v1/study`)

| Método | Ruta | Descripción |
| --- | --- | --- |
| GET/POST | `/study/subjects` | Asignaturas (nombre único). |
| GET/POST/PATCH | `/study/topics`, `/study/topics/{id}` | Temas de estudio: estado (pendiente/en curso/completado) y notas personales. |
| GET/POST | `/study/summaries`, `/study/summaries/generate` | Resúmenes de 8 tipos generados desde los fragmentos reales; conservan referencias (fragmentos y páginas). 503 honesto si el modelo no está. |
| GET/POST | `/study/flashcards`, `/study/flashcards/generate` | Tarjetas manuales o generadas por IA con fuente real; filtros por asignatura, documento y cola `due=true`. |
| POST | `/study/flashcards/{id}/review` | Repaso con nota Otra vez/Duro/Bien/Fácil → SM-2 (EF, intervalo, repeticiones) + evento registrado. |
| GET | `/study/flashcards/{id}/reviews` | Historial de repases de la tarjeta. |
| GET/POST | `/study/quizzes`, `/study/quizzes/generate`, `/study/quizzes/{id}` | Evaluaciones; las respuestas correctas nunca se exponen al resolver. |
| POST | `/study/quizzes/{id}/attempts`, `/study/attempts/{id}/submit` | Intento: al entregar, corrección determinista por tipo (ensayos → revisión manual), puntuación, explicaciones, fuentes y temas a reforzar; 409 en doble entrega. |
| GET/POST/PATCH | `/study/plans`, `/study/plans/generate`, `/study/plans/{id}` | Rutas de aprendizaje con progreso real; manuales o generadas por IA. |
| GET | `/study/stats` | Historial de aprendizaje: solo actividad registrada (§13.G); `empty=true` si no hay nada. |

Además, el chat en modo «aprendizaje» acepta `tutor_mode` (simple, technical, step_by_step,
socratic, problem_solving, exam_prep, review) y `knowledge_level` (beginner, intermediate,
advanced) para el tutor personal (§13.B).

## Fase 8 (implementada) — Mapa de conocimientos (prefijo `/api/v1/graph`)

| Método | Ruta | Descripción |
| --- | --- | --- |
| GET | `/graph` | Grafo completo: nodos (conceptos, documentos, asignaturas, temas, capítulos), aristas con `origin` (structure/obsidian/manual/ai), `status` y `relation_id` real. Parámetros: `include_pending`, `origins`. |
| GET/POST/DELETE | `/graph/concepts`, `/graph/concepts/{id}` | Conceptos explícitos (nombre único, resumen y alias); al eliminar se quitan sus relaciones. |
| POST | `/graph/relations` | Relación **manual** (origen `manual`, aprobada por definición); valida tipos, existencia de extremos y auto-relaciones; 409 si duplica. |
| DELETE | `/graph/relations/{id}` | Elimina una relación (también rechaza sugerencias IA). |
| POST | `/graph/relations/{id}/approve` | Aprueba una sugerencia IA pendiente; 409 para relaciones ya decididas o manuales. |
| POST | `/graph/suggestions` | Sugerencias para un concepto: candidatas por **co-ocurrencia real** en fragmentos (evidencia conservada); el LLM (si está disponible) clasifica `related`/`prerequisite` con dirección; sin LLM quedan `co_occurs`. Nacen `pending`. |

## Fase 9 (implementada) — Mantenimiento y evaluación (prefijos `/api/v1/system` y `/api/v1/eval`)

| Método | Ruta | Descripción |
| --- | --- | --- |
| POST | `/system/backup?label=` | Copia de seguridad: ZIP con SQLite consistente + documentos + manifest (SHA-256, integridad). |
| GET | `/system/backups` | Lista de copias con fecha, tamaño e integridad. |
| POST | `/system/restore` | Restaura base y documentos desde una copia válida (validación de nombre, `integrity_check` previo, solo dentro de `data_dir`). |
| GET | `/system/indexes` | Estado de índices: documentos, fragmentos, filas FTS, consistencia. |
| POST | `/system/reindex` | Reconstrucción: FTS5 `rebuild` siempre; re-embedding opcional con el indexador real si Qdrant responde. |
| POST/GET | `/system/benchmark`, `/system/benchmarks` | Latencias reales p50/p95 (léxica; híbrida si hay servicios) persistidas. |
| GET | `/system/memory` | RSS real del proceso y objetos en GC (§18). |
| POST | `/system/memory/unload` | Descarga el modelo de chat en Ollama (`keep_alive=0`); 503 si no está disponible. |
| GET/POST/DELETE | `/eval/cases`, `/eval/cases/{id}` | Casos de evaluación (pregunta, fuente esperada, fragmento esperado, §22). |
| POST | `/eval/run` | Ejecuta la evaluación: recuperación real, hit@k, MRR, precisión de citas, coincidencia de fragmento; corrida persistida. |
| GET | `/eval/runs`, `/eval/runs/{id}` | Historial y detalle por caso para comparar configuraciones. |

Además, desde la Fase 9 todas las respuestas de error mantienen el contrato
previo (`detail`, str o dict) y añaden el sobre `error {code, message}`; los
errores no controlados devuelven 500 genérico y quedan en el log del servidor.

## Endpoints planificados (según especificación §16)

| Dominio | Rutas | Fase |
| --- | --- | --- |
| Chat avanzado | render matemático completo (KaTeX) y regeneración sin duplicar el turno del usuario | 7 |
| Obsidian | `GET /obsidian/status`, `POST /obsidian/configure`, `POST /obsidian/sync`, `GET/POST /obsidian/notes`, `GET /obsidian/notes/{id}` | 5 |
| Estudio | `GET/POST /study/subjects`, `GET/POST /study/flashcards`, `POST /study/reviews`, `POST /study/quizzes`, `GET /study/progress` | 7 |
| Sistema | `GET/PUT /settings` (configuración editable desde la UI) | 4 |

Los cambios sobre este contrato se documentan aquí y en `/docs` del backend a medida que se
implementen (regla de desarrollo nº 16).
