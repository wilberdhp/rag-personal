# Guía de desarrollo y pruebas

Convenciones y procedimientos para seguir construyendo el proyecto fase a fase, respetando las 23
reglas de desarrollo de la especificación.

## 1. Puesta en marcha de desarrollo

```bash
npm run dev:api     # backend con --reload (crea .venv la primera vez)
npm run dev:web     # frontend con HMR
npm run test:api    # pytest (20 pruebas)
```

Formateo/lint del backend: `.venv/bin/ruff check services/api` (configurado en `pyproject.toml`).
Tipado estricto del frontend: `npm run build` ejecuta `tsc` antes de Vite.

## 2. Estructura del backend y dónde tocar

| Módulo | Fase | Contenido |
| --- | --- | --- |
| `app/core/` | 1 | Configuración (`config.py`), logging. Todo valor nuevo de configuración entra aquí con su variable `PKAI_*` y se documenta en `.env.example`. |
| `app/db/` | 1-2 | Motor SQLite, pragmas, `init_database`. |
| `app/api/` | todas | Rutas bajo `/api/v1` + dependencias (`deps.py`). Un router por dominio. |
| `app/schemas/` | todas | Contratos Pydantic; **se diseñan antes que la ruta** (contratos primero). |
| `app/models/` + `app/repositories/` | 2+ | ORM SQLAlchemy y acceso a datos; nada de lógica en las rutas. |
| `app/ingestion/` | 2 | Parsers, extractores, chunking, workers de la cola de trabajos. |
| `app/rag/` | 3 | `embeddings/`, `retrieval/`, `ranking/` (RRF), `context/`, `generation/`. |
| `app/llm/` | 1+ | Cliente Ollama; los métodos de chat/embeddings se añaden aquí sin cambiar la interfaz existente. |
| `app/vision/` | 6 | Análisis de imágenes vía Ollama. |
| `app/obsidian/` | 5 | Watchdog de la bóveda, frontmatter, borradores. |
| `app/study/` | 7 | Tutor, flashcards/FSRS, quizzes, progreso. |

### Añadir un endpoint (patrón)

1. Define el esquema Pydantic en `app/schemas/<dominio>.py` y su espejo en `apps/web/src/types/api.ts`.
2. Crea la ruta en `app/api/routes/<dominio>.py` con `APIRouter(prefix="/...")` y añádelo en `create_app`.
3. La lógica va en un servicio/repositorio, no en la ruta.
4. Añade pruebas (`services/api/tests/`) y, si hay interfaz, el hook de TanStack Query.

## 3. Pruebas: estrategia por fase

- **Fase 1 (hecha)**: configuración, health, estado del sistema, clientes Ollama/Qdrant con
  `httpx.MockTransport`, degradación con servicios caídos, creación de datos.
- **Fase 2**: importar PDF/Markdown válido, duplicados, documento dañado, recuperar trabajo
  interrumpido, reprocesar modificado.
- **Fase 3**: embeddings (dimensiones validadas), indexado, recuperación con filtros por asignatura,
  búsqueda híbrida, citas, respuesta sin evidencia, borrado de fragmentos al eliminar documento.
- **Fase 5**: nota nueva/modificada/eliminada, enlaces internos, borrador sin sobrescribir.
- **Fase 7**: tarjetas, repasos, quiz, resultados reales, historial tras reinicio.
- **Persistencia**: reiniciar servicios y verificar Qdrant/SQLite/originales intactos.
- **Calidad del RAG**: conjunto de 30-50 preguntas con fuente esperada (Fase 9).

## 4. Migraciones

Las migraciones están operativas desde la Fase 2 (Alembic en `services/api/migrations`, aplicadas
automáticamente al arrancar la API — idempotente). Para crear una nueva revisión:

```bash
cd services/api
.venv/bin/alembic revision -m "descripcion del cambio"    # editar el fichero generado
# (alembic upgrade head se ejecuta solo en el arranque; manualmente:)
.venv/bin/alembic upgrade head
```

Reglas: ninguna tabla de dominio con `create_all`; una revisión por cambio de esquema; `env.py`
usa `render_as_batch=True` (ALTER compatibles con SQLite); las migraciones nunca borran datos del
usuario sin confirmación explícita. Histórico actual: `0001_documents` (documents, chunks,
ingestion_jobs) y `0002_rag_search` (conversations, messages, search_history e índice
FTS5 `chunks_fts` con triggers). Nota: al cambiar el modelo de embeddings, la colección
`knowledge_chunks` valida dimensiones y exige reconstrucción explícita (nunca se destruye sola).

## 5. Cambiar o añadir modelos de IA

1. Descarga el modelo: `ollama pull <modelo>`.
2. Cambia la variable correspondiente en `services/api/.env` (`PKAI_CHAT_MODEL`,
   `PKAI_ADVANCED_CHAT_MODEL`, `PKAI_EMBEDDING_MODEL`, `PKAI_VISION_MODEL`). No hay nombres
   fijados en el código; la UI los detecta y muestra su estado real.
3. **Embeddings**: al cambiar el modelo de embeddings, las dimensiones pueden cambiar. La colección
   guarda la identidad del modelo; la Fase 3 añade la reconstrucción del índice (`reindex`) que
   vuelve a calcular embeddings de todos los chunks sin tocar los originales. La actualización
   nunca destruye el índice por sí sola.

## 6. Backups y restauración

| Qué | Cómo | Frecuencia sugerida |
| --- | --- | --- |
| SQLite | `.venv/bin/python -c "import sqlite3,shutil; ..."` o copia con la app parada a `data/backups/` | diaria (script en Fase 9) |
| Qdrant | snapshot de la colección (`POST /collections/knowledge_chunks/snapshots/upload` cuando exista) o copia del volumen Docker | tras indexaciones grandes |
| Documentos y bóveda | copia de `data/documents/` y de la vault con tu herramienta de sync | continua |
| Configuración | `services/api/.env` (sin secretos hoy) | al cambiarla |

Restauración: parar servicios, restaurar los tres elementos (SQLite + volumen Qdrant + archivos) y
arrancar. Si solo falta Qdrant, basta con reindexar desde SQLite (los metadatos son la fuente de
verdad).

## 7. Seguridad en desarrollo

- Todo servicio en `127.0.0.1`; no usar `--host 0.0.0.0` salvo necesidad explícita y temporal.
- CORS: solo orígenes locales en `PKAI_CORS_ORIGINS`.
- Las futuras rutas de archivos (Obsidian, documentos) deben validar rutas contra path traversal
  antes de leer/escribir (regla de la especificación §19).
- No commitear `.env`; no introducir telemetría ni dependencias que llamen a servicios externos.
