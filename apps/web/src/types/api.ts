/**
 * Tipos que replican los esquemas Pydantic del backend (services/api/app/schemas).
 * Los contratos se diseñan primero (regla de desarrollo nº 5): cualquier cambio
 * en el backend debe reflejarse aquí.
 */

export interface CheckResult {
  ok: boolean
  latency_ms?: number | null
  detail?: string | null
}

export interface HealthResponse {
  status: "ok" | "degraded"
  app_version: string
  environment: string
  checks: {
    database: CheckResult
    ollama: CheckResult
    qdrant: CheckResult
  }
}

export interface DatabaseStatus {
  url: string
  path: string
  ok: boolean
  latency_ms?: number | null
  detail?: string | null
}

export interface OllamaStatus {
  url: string
  reachable: boolean
  latency_ms?: number | null
  version?: string | null
  models_count?: number | null
  detail?: string | null
}

export interface QdrantStatus {
  url: string
  reachable: boolean
  latency_ms?: number | null
  version?: string | null
  detail?: string | null
}

/** installed: true/false si Ollama respondió; null = no comprobable / sin configurar */
export interface ConfiguredModelStatus {
  configured: string | null
  installed: boolean | null
}

export interface ModelsStatus {
  chat: ConfiguredModelStatus
  advanced_chat: ConfiguredModelStatus
  embedding: ConfiguredModelStatus
  vision: ConfiguredModelStatus
  available: string[]
}

/** Contadores reales de la biblioteca (Fase 2; nunca inventados) */
export interface CountsStatus {
  documents: number
  chunks: number
  pages: number
  indexed: number
  active_jobs: number
}

export interface SystemStatus {
  status: "ok" | "degraded"
  app_name: string
  app_version: string
  environment: string
  data_dir: string
  database: DatabaseStatus
  ollama: OllamaStatus
  qdrant: QdrantStatus
  models: ModelsStatus
  counts: CountsStatus
}

export interface InstalledModel {
  name: string
  parameter_size?: string | null
  quantization_level?: string | null
  family?: string | null
  size_mb?: number | null
  modified_at?: string | null
}

export interface SystemModelsResponse {
  ollama_reachable: boolean
  detail?: string | null
  installed: InstalledModel[]
  configured: ModelsStatus
}

/* --- Biblioteca documental (Fase 2) --- */

export type DocumentStatus = "pending" | "processing" | "processed" | "indexed" | "error"
export type JobStatus = "queued" | "running" | "completed" | "error" | "cancelled"
export type DocumentFormat = "pdf" | "markdown" | "image"

export interface DocumentItem {
  id: string
  title: string
  original_name: string
  format: DocumentFormat
  author: string | null
  language: string | null
  subject: string | null
  original_path: string
  sha256: string
  size_bytes: number
  page_count: number | null
  status: DocumentStatus
  error_message: string | null
  imported_at: string
  file_modified_at: string | null
  processed_at: string | null
  chunks_count: number
  embedding_model: string | null
  indexing_config: string | null
}

export interface DocumentDetail extends DocumentItem {
  total_tokens: number
}

export interface ChunkItem {
  id: string
  seq: number
  content: string
  content_type: "text" | "table" | "code"
  token_count: number
  page_start: number | null
  page_end: number | null
  chapter: string | null
  section: string | null
  heading_path: string | null
  qdrant_point_id: string | null
  indexed_at: string | null
}

export interface JobItem {
  id: string
  document_id: string
  job_type: "import" | "reindex"
  status: JobStatus
  attempts: number
  detail: string | null
  error_message: string | null
  cancel_requested: boolean
  created_at: string
  started_at: string | null
  finished_at: string | null
}

export interface Paginated<T> {
  items: T[]
  total: number
  limit: number
  offset: number
}

export type DocumentFilters = {
  status?: DocumentStatus
  format?: DocumentFormat
  subject?: string
  q?: string
  limit?: number
  offset?: number
}

export interface ImportResult {
  status: "created" | "duplicate" | "error"
  message: string
  document?: DocumentItem | null
  job?: JobItem | null
  existing_document_id?: string | null
}

export interface ImportResponse {
  results: ImportResult[]
}

export interface DeleteResult {
  document_id: string
  chunks_deleted: number
  file_deleted: boolean
  message: string
}

/* --- Motor RAG (Fase 3) --- */

export interface SearchHitItem {
  chunk_id: string
  document_id: string
  document_title: string
  content: string
  chapter: string | null
  section: string | null
  page_start: number | null
  page_end: number | null
  content_type: "text" | "table" | "code"
  subject: string | null
  format: "pdf" | "markdown" | null
  file_path: string | null
  score: number
  score_semantic: number | null
  score_lexical: number | null
  sources: string[]
}

export interface SearchRequestBody {
  query: string
  subject?: string
  document_id?: string
  format?: "pdf" | "markdown"
  content_type?: "text" | "table" | "code"
  top_k?: number
}

export interface SearchResponse {
  query: string
  mode_used: "hybrid" | "semantic" | "lexical" | "none"
  total: number
  took_ms: number
  warnings: string[]
  items: SearchHitItem[]
}

export interface SearchHistoryItem {
  id: number
  query: string
  mode_used: string | null
  filters: string | null
  results_count: number
  created_at: string
}

export interface Citation {
  number: number
  chunk_id: string
  document_id: string
  document_title: string
  chapter: string | null
  section: string | null
  page_start: number | null
  page_end: number | null
  content_type: "text" | "table" | "code"
  subject: string | null
  format: "pdf" | "markdown" | null
  score?: number
}

export type ChatMode = "biblioteca" | "aprendizaje"

export interface ChatRequestBody {
  message: string
  conversation_id?: string | null
  mode: ChatMode
  subject?: string
  document_ids?: string[]
  top_k?: number
}

export interface ChatMessageItem {
  id: string
  role: "user" | "assistant"
  content: string
  mode: string | null
  citations: Citation[]
  model: string | null
  created_at: string
}

export interface ConversationItem {
  id: string
  title: string
  mode: string
  created_at: string
  updated_at: string
  message_count: number
}

export interface ConversationDetail {
  conversation: ConversationItem
  messages: ChatMessageItem[]
}

export type ChatStreamEvent =
  | {
      type: "meta"
      conversation_id: string
      user_message_id: string
      mode: ChatMode
      model: string
    }
  | {
      type: "context"
      sources: Citation[]
      search_mode: string
      warnings: string[]
      stats: { chars: number; tokens_estimated: number }
    }
  | { type: "token"; text: string }
  | { type: "done"; message_id: string; citations: Citation[]; no_evidence: boolean }
  | { type: "error"; message: string }

/* --- Configuración editable (Fase 4, §20) --- */

export interface SettingFieldMeta {
  section: "modelos" | "rag" | "sistema" | "privacidad" | "multimodal"
  type: "str" | "int" | "float" | "bool"
  rebuild: boolean
}

export interface SettingsResponse {
  values: Record<string, string | number | boolean | null>
  meta: Record<string, SettingFieldMeta>
}

export type SettingValue = string | number | boolean | null

/* --- Integración con Obsidian (Fase 5, §11) --- */

export interface VaultStatus {
  configured: boolean
  path: string | null
  name: string | null
  drafts_dir: string | null
  include_dirs: string[]
  exclude_dirs: string[]
  auto_sync: boolean
  drafts_dir_exists: boolean
  last_sync_at: string | null
  last_sync_summary: {
    added: string[]
    updated: string[]
    removed: string[]
    skipped_duplicates: string[]
    unchanged: number
    jobs_queued: number
    notes_total: number
    synced_at: string
  } | null
  note_counts: Record<string, number>
}

export interface VaultConfigureInput {
  path: string
  include_dirs: string[]
  exclude_dirs: string[]
  drafts_dir: string
  auto_sync: boolean
}

export interface ObsidianSyncResult {
  added: string[]
  updated: string[]
  removed: string[]
  skipped_duplicates: string[]
  unchanged: number
  jobs_queued: number
  notes_total: number
  synced_at: string
}

export interface ObsidianNoteItem {
  document_id: string
  rel_path: string
  title: string | null
  tags: string[]
  links: string[]
  headings: string[]
  broken_links: string[]
  document: DocumentItem
}

export interface ObsidianNoteDetailItem extends ObsidianNoteItem {
  content: string
  obsidian_url: string
}

export interface DraftCreated {
  title: string
  filename: string
  rel_path: string
  obsidian_url: string
  path: string
}

/* --- Multimodal (Fase 6, §12) --- */

export interface ImageAssetItem {
  id: string
  document_id: string
  rel_path: string
  source: "upload" | "pdf-embedded"
  page: number | null
  location: string | null
  width: number
  height: number
  ocr_text: string | null
  description: string | null
  description_model: string | null
  analyzed_at: string | null
}

export interface ImageAnalyzeResult {
  image_id: string
  model: string
  answer: string
  saved_as_description: boolean
}

export interface MultimodalProbe {
  ollama_version: string | null
  vision_models: string[]
  vision_model_configured: string | null
  embedding_models: string[]
  embed_test_ok: boolean
  embed_dimensions: number | null
  shared_text_image_space: boolean
  fallback_strategy: string
  notes: string[]
}
