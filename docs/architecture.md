# Arquitectura

Diagramas de la arquitectura general, del pipeline RAG planificado y del modelo de datos. Los
componentes marcados como **(Fase N)** están definidos en su sitio pero se implementan en esa fase.

## 1. Arquitectura general

```mermaid
flowchart LR
    subgraph cliente["Navegador (solo localhost)"]
        UI["apps/web\nReact + Vite + TypeScript\nTailwind + shadcn/ui + Geist"]
    end

    subgraph backend["services/api — FastAPI (127.0.0.1:8000)"]
        ROUTES["api/routes\n/api/v1"]
        CORE["core/config\npydantic-settings + .env"]
        DB["db/\nSQLite (SQLAlchemy)"]
        LLM["llm/\ncliente Ollama"]
        RAG["rag/\nmotor RAG (Fase 3)"]
        ING["ingestion/\nprocesamiento documental (Fase 2)"]
        OBS["obsidian/\nsincronización de bóveda (Fase 5)"]
        STU["study/\nplataforma de estudio (Fase 7)"]
        VIS["vision/\nanálisis multimodal (Fase 6)"]
    end

    subgraph servicios["Servicios locales"]
        OLLAMA["Ollama\n127.0.0.1:11434\ngeneración · embeddings · visión"]
        QDRANT["Qdrant (Docker)\n127.0.0.1:6333\ncolección knowledge_chunks"]
    end

    FS[("Sistema de archivos\ndata/{documents,processed,\nextracted-images,backups}")]
    VAULT[("Bóveda Obsidian\nMarkdown (Fase 5)")]

    UI -- "fetch /api/v1 (CORS limitado)" --> ROUTES
    ROUTES --> DB
    ROUTES --> RAG
    ROUTES --> ING
    ROUTES --> OBS
    ROUTES --> STU
    ROUTES --> VIS
    RAG --> LLM
    RAG --> QDRANT
    LLM --> OLLAMA
    ING --> FS
    ING --> RAG
    OBS --> VAULT
    OBS --> RAG
    VIS --> LLM
```

Principios aplicados: local-first, modularidad (cada pieza sustituible), independencia de modelos
(nombres por configuración), trazabilidad (citas desde metadatos) y persistencia (SQLite + Qdrant +
archivos originales intactos).

## 2. Pipeline RAG (Fase 3 — implementado)

```mermaid
flowchart TD
    A["Pregunta del usuario\n(+ modo: Biblioteca / Aprendizaje)"] --> B["Embedding de la consulta\nEmbeddingGemma vía Ollama"]
    B --> C1["Búsqueda semántica\nQdrant + filtros por metadatos"]
    B --> C2["Búsqueda léxica\nBM25 / SQLite FTS5"]
    C1 --> D["Reciprocal Rank Fusion\n+ eliminación de redundantes"]
    C2 --> D
    D --> E["Construcción del contexto\nrespeta límite configurado del modelo"]
    E --> F["Generación con Gemma\nOllama · instrucciones anti-alucinación"]
    F --> G["Respuesta + citas\nbasadas en metadatos reales\n(documento, capítulo, página)"]
    G --> H["Frontend: fuentes citadas\nacceso a la página original"]

    style A fill:#1c1c1f,stroke:#3f3f46,color:#fafafa
    style G fill:#1c1c1f,stroke:#3f3f46,color:#fafafa
```

Reglas de calidad: prioridad del contexto recuperado, prohibición de inventar citas, indicación
explícita cuando no hay evidencia suficiente, distinción entre afirmación fuenteada y explicación
generada. El modo Aprendizaje añade conocimiento general del modelo marcándolo como tal; la
búsqueda web queda desactivada por defecto.

## 3. Pipeline de ingesta de documentos (Fase 2 — PDF y Markdown implementados)

```mermaid
flowchart LR
    A["Archivo entrante\n(validación: extensión,\ntamaño, vacío, path traversal)"] --> B["Duplicados\nSHA-256 único"]
    B --> C["Extracción\nPDF: Docling si está instalado,\nsi no PyMuPDF (páginas, encabezados,\ntablas) · Markdown: parser propio"]
    C --> D["Bloques estructurados\nheading/paragraph/table/code\ncon página de origen"]
    D --> E["Chunking estructural\ncapítulos → encabezados → párrafos\ntablas/código atómicos\n512 tokens ± solapamiento (config.)"]
    E --> F["SQLite: documents, chunks,\ningestion_jobs (fuente de verdad)"]
    E -.->|Fase 3| G["Embeddings + Qdrant\nknowledge_chunks"]
    C -.->|Fase 6| H["Imágenes → extracted-images\nOCR y visión"]
```

El estado "processed" solo se marca tras verificar extracción + fragmentación reales (nunca por el
simple hecho de subir el archivo). El worker procesa la cola persistente de SQLite en segundo
plano (por defecto serial, `PKAI_INGESTION_WORKERS`), recupera trabajos interrumpidos al reiniciar
y garantiza que un mismo documento nunca se procesa dos veces a la vez. Los pasos punteados
(embeddings/Qdrant e imágenes) llegan en las Fases 3 y 6 sin cambiar los contratos ya publicados.

## 4. Modelo de datos (SQLite — fuente de verdad de metadatos)

```mermaid
erDiagram
    Document ||--o{ Chunk : "se fragmenta en"
    Document ||--o{ IngestionJob : "se procesa vía"
    Document }o--o{ Subject : "pertenece a (FK en Fase 7)"
    Conversation ||--o{ Message : "contiene"
    Message }o--o{ Chunk : "cita fuentes"
    Subject ||--o{ StudyPlan : "organiza"
    StudyPlan ||--o{ StudyTopic : "se compone de"
    StudyTopic ||--o{ Flashcard : "genera"
    Flashcard ||--o{ ReviewEvent : "histórico de repasos"
    Quiz ||--o{ QuizQuestion : "contiene"
    Quiz ||--o{ QuizAttempt : "intentos"
    UserSettings ||--|| ObsidianVault : "configura"
    KnowledgeConcept }o--o{ KnowledgeConcept : "relacionado con"

    Document {
        string id PK
        string title
        string original_name
        string format
        string sha256
        string language
        string subject_id FK
        string status
        int page_count
        string embedding_model
        datetime imported_at
    }
    Chunk {
        string id PK
        string document_id FK
        string qdrant_point_id
        string chapter
        string section
        int page_start
        int page_end
        string content_type
    }
    Flashcard {
        string id PK
        string question
        string answer
        string source_chunk_id FK
        string difficulty
        datetime next_review_at
    }
```

También forman parte del esquema (Fase 2+): `Conversation`, `Message`, `IngestionJob`,
`SearchHistory` (Fase 3, migración 0002), `UserSettings` (Fase 4, 0003 — sobrescrituras que
`RuntimeConfig` aplica sobre el `.env`) y `ObsidianVault` + `ObsidianNote` (Fase 5, 0004 —
bóveda configurada y metadatos de notas con enlaces internos) e `ImageAsset` (Fase 6, 0005 — activos visuales con OCR, descripción de visión, página y coordenadas) y el dominio de estudio (Fase 7, 0006 — …plataforma didáctica con SM-2 y estadísticas reales) el mapa de conocimientos (Fase 8, 0007 — KnowledgeConcept, KnowledgeRelation) y el mantenimiento/evaluación (Fase 9, 0008 — RagEvalCase, RagEvalRun, BenchmarkResult). El paquete `app/maintenance/` concentra copias de seguridad, reindexado, benchmark y evaluación del RAG; las fases restantes
siguientes `Subject`, `StudyPlan`, `StudyTopic`, `ReviewEvent`, `Quiz`, `QuizQuestion`,
`QuizAttempt` y `KnowledgeConcept` — según la especificación (sección 17).

**Reparto de responsabilidad**: SQLite guarda todo lo que necesita administración independiente
(documentos, conversaciones, progreso de estudio, configuración); Qdrant es solo el índice de
recuperación reconstruible; los archivos originales y las notas Markdown nunca se modifican.
La colección Qdrant guarda la identidad/versión del modelo de embeddings para permitir
reconstrucciones cuando cambie el modelo.
