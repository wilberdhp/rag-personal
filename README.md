# Personal Knowledge AI

Plataforma **privada y local-first** de conocimiento y aprendizaje: reúne tus documentos y apuntes,
construye una biblioteca consultable con RAG (Ollama + Qdrant), integra tu bóveda de Obsidian y
convierte tu material de estudio en flashcards, evaluaciones y rutas de aprendizaje. Todo se ejecuta
en tu ordenador, sin servicios de IA en la nube.

> **Estado: Fase 9 completada y verificada — plan completo (Fases 1-9, secciones 2-22).**
> El plan completo tiene 9 fases; ver [Fases de implementación](#fases-de-implementación).

---

## Qué incluye la entrega actual

### Fase 1 — Infraestructura

- **Monorepositorio** con la separación frontend / backend / infraestructura / datos definida en la especificación.
- **Backend FastAPI** (`/api/v1`) con:
  - `GET /api/v1/health` — salud de la API, SQLite y conectividad con Ollama y Qdrant.
  - `GET /api/v1/system/status` — estado global (base de datos, Ollama, Qdrant, modelos configurados y contadores reales de la biblioteca).
  - `GET /api/v1/system/models` — modelos realmente instalados en Ollama (vía `/api/tags`), sin asumir nada.
  - Configuración validada con pydantic-settings (prefijo `PKAI_`, archivo `.env`).
  - SQLite creada y migrada en el arranque (WAL, FK activadas), árbol de datos generado.
  - Degradación correcta: la API funciona aunque Ollama o Qdrant estén caídos, con mensajes claros.
- **Frontend React + Vite + TypeScript** con:
  - Tema oscuro por defecto y tema claro, tipografía **Geist**, diseño minimalista con Lucide Icons.
  - Navegación lateral con las 12 secciones del menú principal, plegable y responsive.
  - **Dashboard funcional** con el estado real de servicios, modelos y biblioteca (sin estadísticas inventadas).
  - **Configuración** con vista de solo lectura de los valores activos y de los modelos instalados.
  - Estados vacíos honestos para los módulos de fases posteriores (sin botones falsos).
- **Infraestructura**: Docker Compose con la pila completa opcional (UI + API + Qdrant enlazados solo a `127.0.0.1`), scripts de arranque y plantillas `.env`.

### Fase 2 — Biblioteca documental

- **Importación de PDF y Markdown** (individual o por lotes) con validación estricta:
  extensión permitida, límite de tamaño (`PKAI_MAX_UPLOAD_MB`), rechazo de archivos vacíos,
  protección anti path-traversal en los nombres.
- **Extracción de texto**: Docling como procesador principal si está instalado (extra `[docling]`);
  respaldo PyMuPDF siempre disponible, con encabezados detectados por tamaño de fuente, tablas,
  número de página por bloque y metadatos (título, autor, idioma).
- **Chunking estructural**: respeta capítulos > encabezados > párrafos; tablas y código atómicos;
  400–700 tokens configurables (`PKAI_CHUNK_SIZE_TOKENS`, `PKAI_CHUNK_OVERLAP_TOKENS`) con
  solapamiento; cada fragmento guarda capítulo, sección, ruta de encabezados y páginas de origen.
- **Cola de trabajos persistente en SQLite** (sin Redis/Celery): trabajos consultables, reintentos,
  cancelación segura entre etapas, recuperación de trabajos interrumpidos tras reiniciar y
  garantía de no procesar dos veces el mismo documento a la vez (`PKAI_INGESTION_WORKERS`).
- **Registro de documentos** con todos los metadatos de la especificación (título, autor, idioma,
  categoría, SHA-256, tamaño, páginas, fechas, estado). Un documento solo pasa a "procesado"
  cuando la extracción y la fragmentación terminaron con éxito (nada de "indexado por subirlo").
- **Control de duplicados** por SHA-256 (índice único) y **detección de modificaciones** al
  reprocesar (hash nuevo → metadatos actualizados y nota en el trabajo).
- **Interfaz de Biblioteca funcional**: zona de arrastrar y soltar, tabla con filtros (estado,
  formato, búsqueda), detalle expandible con metadatos y fragmentos, reprocesado, eliminación
  (el original se conserva por defecto) y panel de la cola con reintentos.
- **Migraciones Alembic** (0001: `documents`, `chunks`, `ingestion_jobs`; 0002: FTS5,
  conversaciones e historial) aplicadas al arrancar.
- **Pruebas**: 48 pruebas de backend — incluye los seis escenarios de aceptación de importación
  (PDF válido, Markdown, duplicados, documento dañado, recuperación tras interrupción y
  reprocesado de documento modificado).

### Fase 3 — Motor RAG

- **EmbeddingGemma vía Ollama**: lotes configurables (`PKAI_EMBED_BATCH_SIZE`), prefijo de
  instrucción para consultas (`PKAI_EMBED_QUERY_PREFIX`), validación de dimensiones y caché para
  evitar cálculos duplicados. El modelo exigido se comprueba contra los instalados (§4).
- **Indexación en Qdrant** integrada al pipeline: colección `knowledge_chunks` con identidad del
  modelo (tamaño de vector validado — un cambio de modelo nunca destruye el índice por sí solo),
  payload completo (documento, chunk, título, capítulo, sección, páginas, categoría, tipo, ruta,
  fecha), puntos por UUID de chunk y borrado por documento antes de reinsertar (cero duplicados).
  Sin Ollama/Qdrant el documento queda `processed` con la indexación como pendiente explicada.
- **Búsqueda semántica + léxica + híbrida**: SQLite FTS5 con triggers (índice siempre sincronizado
  con inserciones/actualizaciones/borrados de fragmentos) y BM25; Qdrant con filtros por payload;
  fusión **Reciprocal Rank Fusion** configurable (`PKAI_RRF_K`), eliminación de resultados
  redundantes (solapamiento del chunking) y validación de todo resultado contra SQLite (fuente de
  verdad) para excluir puntos huérfanos.
- **Contexto numerado y generación con Gemma**: bloque de contexto `[1]..[n]` con metadatos reales,
  límite configurable (`PKAI_CONTEXT_MAX_CHARS`), instrucciones anti-alucinación y dos modos
  (§10): **Biblioteca** (solo fuentes; sin evidencia responde de forma determinista sin llamar al
  modelo) y **Aprendizaje** (tutor que marca qué es explicación propia).
- **Streaming SSE** en `POST /chat` (meta → context → token* → done/error) con **citas
  verificables** generadas desde los metadatos recuperados y **conversaciones persistidas**
  (`GET /conversations`, detalle, borrado) que sobreviven a los reinicios.
- **Interfaz**: Chat funcional (streaming, citas, modos, historial) y **Búsqueda global** con
  filtros, scores, avisos honestos e historial; estado `indexed` visible en la Biblioteca.
- **Pruebas**: 38 nuevas (total **86**) cubriendo los criterios RAG de §22: embeddings, indexación,
  recuperación, filtros por asignatura, híbrida, citas, respuesta sin evidencia, borrado de
  fragmentos del índice al eliminar un documento y persistencia de conversaciones.


### Fase 4 — Interfaz principal (MVP utilizable)

- **Configuración editable (§20)**: página con los valores efectivos (base del `.env` +
  sobrescrituras persistidas en la tabla `user_settings`, migración 0003) agrupados en Modelos,
  RAG, Servicios locales y Privacidad. `PUT /api/v1/settings` valida cada valor contra las
  mismas restricciones del entorno (mínimos/máximos reutilizados del modelo `Settings`), exige
  servicios locales para las URLs (§19), comprueba solapamiento < tamaño de fragmento y
  reconstruye los servicios RAG al cambiar un modelo o URL. Los ajustes sobreviven a reinicios
  y las claves protegidas (`data_dir`, `db_url`, worker) no son editables.
- **Configuración en tiempo de ejecución**: `RuntimeConfig` superpone las sobrescrituras al
  `Settings`; los valores escalares (top_k, temperatura, tamaños) surten efecto al instante.
- **Explorador de fuentes funcional**: lista filtrable (categoría, formato, estado, texto),
  metadatos completos del documento (incluido modelo de embeddings y config de la colección),
  fragmentos con capítulo/sección/páginas, búsqueda dentro del documento y **enlaces directos
  desde las citas del chat** (`/documents?doc=<id>&chunk=<id>`). El endpoint de fragmentos
  acepta hasta 500 por página.
- **Chat mejorado (§15)**: respuestas en **Markdown** (encabezados, listas, tablas, bloques de
  código; fórmulas `$...$` mostradas monoespaciadas hasta el render matemático de la Fase 7),
  **copiar respuesta**, **regenerar**, **detener generación** (AbortController; el texto
  interrumpido no se persiste, honesto), **selector de modelo** instalado (guarda en la
  configuración) y citas que enlazan al fragmento del explorador. Recall léxico mejorado:
  palabras vacías ES/EN fuera de la consulta y fallback OR cuando la AND no devuelve nada.
- **Dashboard (§15)**: documentos, indexados, fragmentos, páginas procesadas y trabajos activos
  (reales), estado de Ollama/Qdrant/SQLite, modelos configurados, **últimas conversaciones**
  (persistidas) y **actividad reciente** (trabajos). Estados vacíos honestos en repasos,
  progreso y mapa (Fases 7-8).
- **Pruebas**: 14 nuevas (total **100**) para settings (validación, persistencia tras reinicio,
  overrides aplicados al momento, reconstrucción de servicios, conteo de indexados y campos de
  indexación en el detalle) + recall léxico con stopwords y fallback OR.


### Fase 5 — Integración con Obsidian (wiki personal)

- **Configuración de la bóveda (§11)**: la página *Wiki y conocimientos* conecta una carpeta
  existente con carpetas a indexar/excluidas (`.obsidian` siempre fuera), carpeta de borradores
  IA (se crea si falta) y sincronización automática. La ruta se valida (debe existir) y toda
  escritura queda confinada a la carpeta de borradores: la IA jamás sobrescribe notas.
- **Sincronización incremental (§11)**: escáner con YAML frontmatter, encabezados, etiquetas
  (frontmatter + `#tag` del cuerpo) y enlaces internos `[[...]]`; altas, modificaciones (por
  SHA-256 con reutilización de hash si el mtime/size no cambian) y bajas se aplican sobre la
  biblioteca; los trabajos creados **despiertan al worker** (callback post-commit) para indexar
  sin esperar reinicios; notas cuyo contenido ya existe en la biblioteca se omiten (sin
  duplicados, §11.10). Migración 0004: `obsidian_vault` y `obsidian_notes`.
- **Vigilancia automática**: hilo de sondeo (intervalo configurable) que reescanea la bóveda y
  sincroniza cuando `auto_sync` está activado; se auto-desactiva si no hay bóveda.
- **Wiki funcional**: estado de la bóveda con contadores reales, botón «Sincronizar ahora» con
  resumen (+/~/-/sin cambios), lista de notas con estado de indexado, etiquetas y número de
  enlaces, **detección de enlaces rotos** (destino sin nota), contenido real de cada nota y
  apertura en Obsidian mediante el protocolo oficial `obsidian://open`.
- **Borradores de IA (§11)**: botón «Borrador en Obsidian» en cada respuesta del chat y
  creador manual en la Wiki; se escriben en la carpeta configurada con frontmatter
  (`ia/borrador`, `source: ia`) y sufijo anti colisión: nunca sobrescriben notas existentes.
- **Pruebas**: 21 nuevas (total **121**) para escáner (exclusiones, includes, hash incremental,
  frontmatter/wikilinks, enlaces rotos, path traversal), sync (altas/cambios/bajas,
  idempotencia, duplicados con la biblioteca, includes) y API (configure, status, notas,
  borradores, 404 de documentos externos).


### Fase 6 — Análisis multimodal: texto, imágenes y libros

- **Imágenes como documentos (§12)**: la Biblioteca acepta `.png/.jpg/.jpeg/.webp/.gif/.bmp/.tif`;
  los originales se conservan íntegros y cada imagen genera un activo visual
  (`image_assets`, migración 0005) con dimensiones, origen (`upload`) y resultados reales.
- **OCR local con tesseract (§12.4/§12.8)**: las imágenes subidas y las páginas de PDF **sin
  capa de texto** (documentos escaneados, detectadas con umbral de caracteres) se rasterizan a
  200 ppp y pasan por OCR; el texto se añade como bloques con su página al pipeline normal, así
  que el chunker, la indexación y las citas del chat funcionan igual. El idioma se elige en
  Configuración (`ocr_language`; con `tesseract-ocr-spa` instalado, `spa+eng`).
- **Extracción de imágenes de PDF (§12.2)**: PyMuPDF extrae las imágenes incrustadas con
  **página y coordenadas** del rectángulo, descarta iconos diminutos y duplicados por hash de
  píxeles, y respeta el límite por documento. Cada activo guarda además su texto OCR.
- **Servicio de visión independiente (§12 Gemma 4 Vision)**: `app/vision/` analiza imágenes con
  el modelo configurado (`vision_model`, p. ej. `gemma3:4b` o `llava`) vía Ollama `/api/generate`
  (imagen reducida a 1024 px en base64). Prompts dedicados para descripción, diagramas, gráficos
  y tablas; preguntas libres desde el explorador. Si Ollama no está accesible la app **no
  inventa descripciones**: continúa con OCR y lo indica honestamente.
- **Compatibilidad multimodal verificada (§12)**: `GET /system/multimodal` comprueba la versión
  real de Ollama, los modelos de visión y de embeddings instalados y prueba una llamada de
  embeddings real (dimensiones incluidas). No se asume un espacio vectorial común texto-imagen:
  mientras no esté verificado, la estrategia es OCR + descripciones textuales indexadas con
  EmbeddingGemma.
- **Límites de RAM (§997, configurables)**: `ocr_max_pages`, `images_max_per_document` y
  `vision_max_images_analyzed` — todos editables desde Configuración.
- **Interfaz**: galería de imágenes en el explorador (miniaturas bajo demanda, badges de página,
  OCR y visión), visor del original con ubicación, análisis con pregunta libre y respuesta
  guardable como descripción; tarjeta «Multimodal» en Configuración con el informe real.
- **Pruebas**: 23 nuevas (total **144**) para OCR real (imagen y página escaneada), extracción
  con página/coordenadas/límites/iconos, pipeline de imágenes subidas y reprocesado, servicio de
  visión con Ollama simulado y errores honestos, probe §12 y API de imágenes.


### Fase 7 — Plataforma personal de estudio

Módulos didácticos sobre la biblioteca (sección 13 de la especificación), con los 8 modelos de
dominio de la sección 17 (migración 0006):

- **A. Biblioteca de estudio**: en el explorador, panel «Estudio» por documento — temas con
  estado (pendiente → en curso → completado), notas personales y resúmenes con referencias.
- **B. Tutor personal**: chat en modo «aprendizaje» con 7 modalidades (sencilla, técnica, paso a
  paso, socrático, resolución de problemas, preparación de exámenes y repaso) y nivel de
  conocimiento declarado por el usuario; usa la biblioteca cuando aporta y distingue las fuentes
  citadas [n] de la explicación generada.
- **C. Generador de resúmenes**: 8 tipos (general, capítulo, sección, esquema, conceptos clave,
  glosario, comparaciones y guía de estudio) generados SOLO desde los fragmentos reales del
  documento; cada resumen conserva sus referencias (fragmentos y páginas de origen).
- **D. Flashcards con SM-2**: repetición espaciada con el algoritmo validado SuperMemo-2 (ease
  factor, intervalos 1 → 6 → ×EF, piso 1.3; notas Otra vez/Duro/Bien/Fácil). Creación manual o
  generación por IA con fuente real (documento y páginas); historial completo de repases en
  `review_events` y cola por vencimiento.
- **E. Evaluaciones**: 5 tipos de pregunta (selección múltiple, verdadero/falso, respuesta corta,
  desarrollo y completar espacios). Corrección determinista y normalizada; los ensayos NO se
  autocalifican (quedan como revisión manual — la app no simula un corrector). Al entregar:
  calificación, aciertos, explicación de errores, fuentes del contenido y temas a reforzar.
- **F. Rutas de aprendizaje**: planes con objetivo, conocimientos previos, recursos de la
  biblioteca, temas ordenados y progreso real (porcentaje sobre estados); creación manual o
  generación por IA.
- **G. Historial de aprendizaje**: estadísticas calculadas exclusivamente de la actividad
  registrada (repases, intentos, temas, rutas, errores frecuentes por tema). Sin indicadores
  artificiales: si no hay actividad, la pantalla lo dice.
- **Pruebas**: 23 nuevas (total **167**): SM-2 (escalera de intervalos, lapsos, piso de EF),
  corrección por tipo con normalización, generación honesta con LLM simulado, ciclo completo de
  evaluaciones (respuestas nunca expuestas, 409 en doble entrega), rutas con progreso y
  estadísticas solo reales.


### Fase 8 — Mapa de conocimientos

Visualización de las relaciones entre los conocimientos almacenados (sección 14), con los modelos
KnowledgeConcept y KnowledgeRelation (migración 0007):

- **Fuentes reales, cada arista con origen declarado**: estructura (asignatura→documento,
  tema→documento, capítulo→documento desde las notas), enlaces explícitos de Obsidian (resueltos
  con las mismas claves que el escáner: basename, ruta sin extensión y título), relaciones
  manuales del usuario y sugerencias de IA.
- **La IA sugiere, el usuario aprueba**: toda sugerencia nace `pending` y solo pasa a `approved`
  con la aprobación explícita; se distinguen visualmente (punteadas naranjas) de las manuales y
  se pueden rechazar (se eliminan).
- **Sin similitud vectorial como única prueba (§14)**: las candidatas nacen de **co-ocurrencia
  real** en fragmentos de la biblioteca (FTS5 con respaldo LIKE); la evidencia (fragmentos,
  páginas y conteo) se conserva y se muestra. El LLM solo clasifica el tipo (`related`,
  `prerequisite` con dirección) y redacta la explicación; sin LLM la relación queda como
  `co_occurs` con su evidencia — nunca se inventa.
- **Interfaz**: grafo SVG con layout de fuerzas propio (sin dependencias nuevas), zoom y
  desplazamiento, colores por tipo de nodo (concepto/documento/asignatura/tema/capítulo),
  filtros por origen con contadores, panel de detalle por nodo y arista, alta de conceptos y
  relaciones manuales, y flujo de aprobación de sugerencias.
- **Pruebas**: 13 nuevas (total **180**): validación de relaciones manuales (404/409/422), grafo
  desde estructura real, resolución de enlaces de Obsidian (enlaces rotos ignorados), filtro por
  origen, sugerencias solo con co-ocurrencia y evidencia real, no duplicado de pares ya
  conectados, flujo completo aprobar/rechazar y clasificación del LLM cuando está disponible.


### Fase 9 — Optimización y estabilidad

Última fase del plan (sección 21): la aplicación queda estable para uso diario.

- **Copias de seguridad (§19)**: ZIP con la base SQLite (copia consistente vía
  la API de backup, `integrity_check` registrado en el manifest), los
  documentos originales y un manifest con SHA-256. La restauración valida el
  nombre (sin path traversal), verifica la integridad antes de reemplazar,
  cierra las conexiones y opera solo dentro de `data_dir`; la interfaz pide
  confirmación explícita.
- **Reconstrucción de índices**: comando oficial de FTS5 (`chunks_fts
  'rebuild'`) para el índice léxico; re-embedding opcional reutilizando el
  indexador real si Qdrant responde (si no, se informa y no se toca nada).
  `GET /system/indexes` expone la consistencia real.
- **Pruebas de rendimiento**: benchmark con consultas derivadas de fragmentos
  reales, latencias p50/p95 persistidas para la vía léxica y la híbrida
  (disponible solo si Ollama y Qdrant responden; si no, se indica en `notes`).
- **Gestión de memoria (§18)**: RSS real del proceso y descarga de modelos de
  Ollama (`keep_alive=0`); los límites de OCR/imágenes/embargo por lotes ya
  existían como configuración editable.
- **Evaluación del RAG (§22)**: casos con pregunta, fuente y fragmento
  esperados; cada corrida ejecuta recuperación real y registra hit@k, MRR,
  precisión de citas y coincidencia de fragmento, con historial persistido
  para comparar configuraciones.
- **Manejo de fallos**: sobre de error consistente (`detail` conservado +
  `error {code, message}`) sin exponer trazas; los fallos no controlados se
  registran en el log del servidor.
- **Documentación final**: nuevo runbook `docs/operations.md` con todos los
  procedimientos de mantenimiento.
- **Pruebas**: 15 nuevas (total **195**): backup/restore de ida y vuelta
  (documento borrado → restaurado con su fichero), rechazo de nombres
  inválidos, FTS roto → reindexado → búsqueda restaurada, benchmark honesto
  (sin datos y con datos), memoria, descarga de modelos sin Ollama (503),
  CRUD de casos, métricas con fuentes correctas y erróneas, coincidencia de
  fragmento y sobre de errores.

## Arquitectura (resumen)

```
┌──────────────────────────┐        ┌─────────────────────────────┐
│  apps/web (React+Vite)   │  HTTP  │  services/api (FastAPI)     │
│  127.0.0.1:5173          │───────▶│  127.0.0.1:8000  (/api/v1)  │
└──────────────────────────┘        └──────────┬──────────────────┘
                                               │
                        ┌──────────────────────┼──────────────────────┐
                        ▼                      ▼                      ▼
                 Ollama 127.0.0.1:11434  Qdrant 127.0.0.1:6333   SQLite (fichero)
                 modelos locales         índice vectorial         metadatos (fuente
                 (chat/embeddings/visión) knowledge_chunks         de verdad)
```

Diagramas completos (arquitectura, pipeline RAG, base de datos) en
[`docs/architecture.md`](docs/architecture.md).

## Requisitos previos

| Herramienta | Versión | Uso |
| --- | --- | --- |
| Python | ≥ 3.10 | Backend FastAPI |
| Node.js | ≥ 20 | Frontend React/Vite |
| Docker | con Compose | Pila completa opcional (web + API + Qdrant); Qdrant también en modo nativo |
| Ollama | actual | Inferencia local (chat, embeddings, visión) |

Hardware objetivo: Ryzen 7 5800H, 32 GB RAM, GTX 1650 — los valores por defecto están elegidos para
ese perfil (modelos pequeños para tareas rutinarias, payload de Qdrant en disco).

## Instalación rápida (Linux/macOS)

La guía completa paso a paso está en [`docs/installation-linux.md`](docs/installation-linux.md)
(y la de Windows en [`docs/installation-windows.md`](docs/installation-windows.md)). Resumen:

```bash
# 1. Qdrant (base vectorial, solo localhost)
docker compose -f infrastructure/compose.yaml up -d

# 2. Ollama (si no lo tienes: https://ollama.com/download)
ollama serve &
ollama pull gemma4:12b          # chat (ajusta los nombres a los que tengas)
ollama pull embeddinggemma      # embeddings del RAG

# 3. Backend (crea .venv e instala dependencias automáticamente)
npm run dev:api                 # o: bash scripts/dev-api.sh

# 4. Frontend (en otra terminal; instala node_modules automáticamente)
npm run dev:web                 # o: bash scripts/dev-web.sh
```

Abre **http://127.0.0.1:5173**. El dashboard debe mostrar la API en verde, SQLite operativa y, si
todo está arriba, Ollama y Qdrant operativos con el modelo activo marcado como *Instalado*.

Alternativa con **Docker** (pila completa: UI + API + Qdrant en contenedores; Ollama y tu bóveda
siguen en el host — requisitos y detalles en `docs/installation-linux.md` §10):

```bash
cp infrastructure/.env.example infrastructure/.env    # define PKAI_VAULT_PATH (ruta de tu bóveda)
docker compose -f infrastructure/compose.yaml up -d --build
# UI en http://127.0.0.1:8080 · API en http://127.0.0.1:8000
```

## Comandos

| Acción | Comando |
| --- | --- |
| Backend con recarga | `npm run dev:api` |
| Frontend con recarga | `npm run dev:web` |
| Pruebas del backend | `npm run test:api` |
| Qdrant arriba / abajo | `docker compose -f infrastructure/compose.yaml up -d` / `down` |
| Pila Docker completa (web + api + qdrant) | `docker compose -f infrastructure/compose.yaml up -d --build` |
| Documentación interactiva de la API | http://127.0.0.1:8000/docs |
| Compilar el frontend | `npm run build:web` |

## Estructura del proyecto

```
personal-knowledge-ai/
├── apps/web/                 # Frontend React + Vite + TypeScript + Tailwind + shadcn/ui
│   └── src/{components,features,hooks,layouts,lib,routes,stores,types}
├── services/api/             # Backend FastAPI (Python)
│   ├── app/{api,core,db,models,schemas,repositories,ingestion,rag,llm,vision,obsidian,study}
│   └── tests/                # pytest (20 pruebas en Fase 1)
├── infrastructure/           # compose.yaml (pila Docker: web+api+qdrant) y .env.example
├── data/                     # documents/, processed/, extracted-images/, temporary/, backups/, metadata/
├── scripts/                  # dev-api.sh, dev-web.sh, test-api.sh
├── docs/                     # Guías de instalación, arquitectura, desarrollo y API
├── package.json              # Workspaces npm (frontend) + scripts de la raíz
└── README.md
```

Los módulos de fases futuras (`ingestion`, `rag`, `vision`, `obsidian`, `study`, `repositories`,
`models`) ya existen como paquetes marcados con su fase, para que cada entrega se enchufe sin
reestructurar nada.

## Configuración

Toda la configuración vive en variables con prefijo `PKAI_` (copia
[`services/api/.env.example`](services/api/.env.example) a `services/api/.env`). Destacados:

- `PKAI_DATA_DIR` — raíz de datos; puede apuntar **fuera del repositorio**.
- `PKAI_CHAT_MODEL`, `PKAI_EMBEDDING_MODEL`, `PKAI_VISION_MODEL` — nombres según `ollama list`;
  la app comprueba si están instalados y nunca los fija en el código.
- `PKAI_OLLAMA_URL`, `PKAI_QDRANT_URL` — servicios locales (127.0.0.1 por defecto).
- Parámetros RAG (tamaño de fragmento, solapamiento, top-k, umbral, búsqueda híbrida) ya
  configurables para la Fase 3.

## Seguridad y privacidad (ya aplicadas en Fase 1)

- Todos los servicios enlazados a `127.0.0.1`; el puerto de Qdrant no se publica en interfaces externas.
- CORS limitado a los orígenes del frontend local (`PKAI_CORS_ORIGINS`).
- Sin credenciales, telemetría ni envío de documentos a servicios externos.
- El `.env` real nunca se commitea (`.gitignore`); solo se versiona `.env.example`.

## Pruebas

```bash
npm run test:api        # 195 pruebas: config, health, sistema, clientes, parsers, chunker, PDF, biblioteca, cola, embeddings, Qdrant, RRF, FTS, búsqueda híbrida, chat RAG, indexación, configuración editable, Obsidian, multimodal, estudio, mapa de conocimientos, mantenimiento y evaluación del RAG
```

Las interacciones con Ollama/Qdrant se simulan con `httpx.MockTransport`; los escenarios de
degradación (servicios caídos) usan puertos cerrados reales y los de ingesta procesan con el
worker real dentro del lifespan del TestClient (generando PDFs de prueba con reportlab).
La estrategia de pruebas por fase (RAG, Obsidian, estudio, persistencia) está descrita en
[`docs/development.md`](docs/development.md).

## Fases de implementación

| Fase | Alcance | Estado |
| --- | --- | --- |
| 1 — Infraestructura | Monorepo, FastAPI, SQLite, Qdrant (Docker), Ollama, health checks, UI base | ✅ **Entregada y verificada** |
| 2 — Biblioteca documental | Importación PDF/Markdown, extracción (Docling/PyMuPDF), chunking estructural, cola persistente, duplicados | ✅ **Entregada y verificada** |
| 3 — Motor RAG | EmbeddingGemma, colección `knowledge_chunks`, búsqueda híbrida + RRF, citas verificables | ✅ **Entregada y verificada** |
| 4 — Interfaz principal | Dashboard, chat (Markdown, copiar/regenerar/detener/modelo), explorador de fuentes, configuración editable (§20), historial de conversaciones | ✅ **Entregada y verificada** |
| 5 — Obsidian | Bóveda configurable, sync incremental con hashes y vigilancia, enlaces rotos, borradores IA, `obsidian://open` | ✅ **Entregada y verificada** |
| 6 — Multimodal | OCR de escaneados, imágenes de PDF con página/coords, visión Ollama, probe §12 | ✅ **Entregada y verificada** |
| 7 — Estudio | Tutor, resúmenes, flashcards (FSRS), evaluaciones, rutas, estadísticas reales | ⏳ |
| 8 — Mapa de conocimiento | Grafo de notas/conceptos, sugerencias de IA marcadas, visualización interactiva | ⏳ |
| 9 — Optimización | Evaluación del RAG (30-50 preguntas), rendimiento, backups, estabilidad | ⏳ |

## Documentación

- [`docs/installation-linux.md`](docs/installation-linux.md) — instalación completa en Linux.
- [`docs/installation-windows.md`](docs/installation-windows.md) — instalación en Windows.
- [`docs/architecture.md`](docs/architecture.md) — diagramas de arquitectura, pipeline RAG y base de datos.
- [`docs/development.md`](docs/development.md) — desarrollo, pruebas, migraciones, añadir modelos, backups.
- [`docs/api.md`](docs/api.md) — endpoints de `/api/v1` con ejemplos.
