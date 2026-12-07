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

export type DocumentStatus = "pending" | "processing" | "processed" | "error"
export type JobStatus = "queued" | "running" | "completed" | "error" | "cancelled"
export type DocumentFormat = "pdf" | "markdown"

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
