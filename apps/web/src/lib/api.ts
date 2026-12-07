import type {
  DeleteResult,
  DocumentDetail,
  DocumentFilters,
  DocumentItem,
  HealthResponse,
  ImportResult,
  JobItem,
  Paginated,
  ChunkItem,
  SystemModelsResponse,
  SystemStatus,
} from "@/types/api"

/** URL base de la API; configurable con VITE_API_URL (ver apps/web/.env). */
export const API_URL =
  import.meta.env.VITE_API_URL ?? "http://127.0.0.1:8000/api/v1"

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string
  ) {
    super(message)
    this.name = "ApiError"
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response
  try {
    res = await fetch(`${API_URL}${path}`, init)
  } catch {
    throw new ApiError(
      0,
      `No se pudo conectar con la API local (${API_URL}). ¿Está arrancada?`
    )
  }
  if (!res.ok) {
    // el backend envía mensajes comprensibles en `detail`; se muestran tal cual
    let message = `La API respondió ${res.status} en ${path}`
    try {
      const body = (await res.json()) as { detail?: string }
      if (body.detail) message = body.detail
    } catch {
      // sin cuerpo JSON: se conserva el mensaje genérico
    }
    throw new ApiError(res.status, message)
  }
  return (await res.json()) as T
}

function queryString(filters: Record<string, string | number | boolean | undefined>): string {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(filters)) {
    if (value !== undefined && value !== "") params.set(key, String(value))
  }
  return params.toString()
}

/**
 * Sube un archivo a la biblioteca. Los casos controlados del backend (409
 * duplicado, 400 validación) se convierten en ImportResult en lugar de
 * excepciones, para poder mostrarlos por archivo en la interfaz.
 */
async function uploadDocument(file: File, subject?: string): Promise<ImportResult> {
  const form = new FormData()
  form.append("file", file)
  if (subject) form.append("subject", subject)

  let res: Response
  try {
    res = await fetch(`${API_URL}/documents`, { method: "POST", body: form })
  } catch {
    throw new ApiError(0, `No se pudo conectar con la API local (${API_URL}).`)
  }
  const json = (await res.json().catch(() => null)) as
    | ImportResult
    | { detail: unknown }
    | null

  if (res.ok) return json as ImportResult
  const detail = (json as { detail?: unknown } | null)?.detail
  if (
    detail &&
    typeof detail === "object" &&
    "status" in detail &&
    (detail as ImportResult).status === "duplicate"
  ) {
    return detail as ImportResult
  }
  if (typeof detail === "string") throw new ApiError(res.status, detail)
  throw new ApiError(res.status, `La API respondió ${res.status} al importar el archivo.`)
}

/** Endpoints implementados: Fase 1 (sistema) y Fase 2 (biblioteca e ingesta). */
export const api = {
  health: () => request<HealthResponse>("/health"),
  systemStatus: () => request<SystemStatus>("/system/status"),
  systemModels: () => request<SystemModelsResponse>("/system/models"),

  documents: {
    list: (filters: DocumentFilters) =>
      request<Paginated<DocumentItem>>(`/documents?${queryString(filters)}`),
    detail: (id: string) => request<DocumentDetail>(`/documents/${id}`),
    chunks: (id: string, limit = 20, offset = 0) =>
      request<Paginated<ChunkItem>>(`/documents/${id}/chunks?${queryString({ limit, offset })}`),
    remove: (id: string, purgeFile = false) =>
      request<DeleteResult>(`/documents/${id}?purge_file=${purgeFile}`, { method: "DELETE" }),
    reindex: (id: string) => request<JobItem>(`/documents/${id}/reindex`, { method: "POST" }),
    upload: uploadDocument,
  },

  ingestion: {
    jobs: (filters: { status?: string; document_id?: string; limit?: number; offset?: number }) =>
      request<Paginated<JobItem>>(`/ingestion/jobs?${queryString(filters)}`),
    retry: (jobId: string) => request<JobItem>(`/ingestion/jobs/${jobId}/retry`, { method: "POST" }),
    cancel: (jobId: string) => request<JobItem>(`/ingestion/jobs/${jobId}/cancel`, { method: "POST" }),
  },
}

/* --- Motor RAG (Fase 3) --- */

import type {
  ChatRequestBody,
  ChatStreamEvent,
  ConversationDetail,
  ConversationItem,
  SearchHistoryItem,
  SearchRequestBody,
  SearchResponse,
} from "@/types/api"

/** Envía la petición de búsqueda híbrida a la API. */
export async function runSearch(body: SearchRequestBody): Promise<SearchResponse> {
  return request<SearchResponse>("/search", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  })
}

export async function searchHistory(limit = 10): Promise<SearchHistoryItem[]> {
  return request<SearchHistoryItem[]>(`/search/history?limit=${limit}`)
}

export async function listConversations(limit = 30): Promise<ConversationItem[]> {
  return request<ConversationItem[]>(`/conversations?limit=${limit}`)
}

export async function getConversation(id: string): Promise<ConversationDetail> {
  return request<ConversationDetail>(`/conversations/${id}`)
}

export async function deleteConversation(id: string): Promise<{ deleted: boolean }> {
  return request<{ deleted: boolean }>(`/conversations/${id}`, { method: "DELETE" })
}

/**
 * Chat en streaming: consume el SSE de POST /chat y reparte los eventos
 * (meta → context → token* → done | error) al callback proporcionado.
 * ``signal`` permite interrumpir la generación (§15) desde la interfaz.
 */
export async function chatStream(
  body: ChatRequestBody,
  onEvent: (event: ChatStreamEvent) => void,
  signal?: AbortSignal
): Promise<void> {
  let res: Response
  try {
    res = await fetch(`${API_URL}/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal,
    })
  } catch (fetchError) {
    if (fetchError instanceof DOMException && fetchError.name === "AbortError") {
      return // interrupción solicitada por el usuario: no es un error
    }
    throw new ApiError(0, `No se pudo conectar con la API local (${API_URL}). ¿Está arrancada?`)
  }
  if (!res.ok || !res.body) {
    throw new ApiError(res.status, `La API respondió ${res.status} al iniciar el chat.`)
  }

  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ""
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const parts = buffer.split("\n\n")
    buffer = parts.pop() ?? ""
    for (const part of parts) {
      const line = part.trim()
      if (!line.startsWith("data: ")) continue
      try {
        onEvent(JSON.parse(line.slice(6)) as ChatStreamEvent)
      } catch {
        // evento JSON corrupto: se ignora (no rompe el stream)
      }
    }
  }
}

/* --- Configuración (Fase 4, §20) --- */

import type { SettingsResponse, SettingValue } from "@/types/api"

export async function getSettings(): Promise<SettingsResponse> {
  return request<SettingsResponse>("/settings")
}

export async function putSettings(
  values: Record<string, SettingValue>
): Promise<SettingsResponse> {
  return request<SettingsResponse>("/settings", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ values }),
  })
}

/* --- Obsidian (Fase 5, §11/§16) --- */

import type {
  DraftCreated,
  ObsidianNoteDetailItem,
  ObsidianNoteItem,
  ObsidianSyncResult,
  VaultConfigureInput,
  VaultStatus,
} from "@/types/api"

export async function getVaultStatus(): Promise<VaultStatus> {
  return request<VaultStatus>("/obsidian/status")
}

export async function configureVault(input: VaultConfigureInput): Promise<VaultStatus> {
  return request<VaultStatus>("/obsidian/configure", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  })
}

export async function syncVault(): Promise<ObsidianSyncResult> {
  return request<ObsidianSyncResult>("/obsidian/sync", { method: "POST" })
}

export async function listObsidianNotes(limit = 500): Promise<ObsidianNoteItem[]> {
  return request<ObsidianNoteItem[]>(`/obsidian/notes?${queryString({ limit })}`)
}

export async function getObsidianNote(documentId: string): Promise<ObsidianNoteDetailItem> {
  return request<ObsidianNoteDetailItem>(`/obsidian/notes/${documentId}`)
}

export async function createDraftNote(input: { title: string; content: string }): Promise<DraftCreated> {
  return request<DraftCreated>("/obsidian/notes", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  })
}

/* --- Imágenes y visión (Fase 6, §12) --- */

import type { ImageAnalyzeResult, ImageAssetItem, MultimodalProbe } from "@/types/api"

export async function listDocumentImages(documentId: string): Promise<ImageAssetItem[]> {
  return request<ImageAssetItem[]>(`/images/documents/${documentId}`)
}

export async function analyzeImage(imageId: string, question: string): Promise<ImageAnalyzeResult> {
  return request<ImageAnalyzeResult>(`/images/${imageId}/analyze`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }),
  })
}

export async function getMultimodalProbe(): Promise<MultimodalProbe> {
  return request<MultimodalProbe>("/system/multimodal")
}

/** URL directa del archivo original (la sirve la API desde data/, §19). */
export function imageFileUrl(imageId: string): string {
  return `${API_URL}/images/${imageId}/file`
}

/** URL de la miniatura JPEG generada bajo demanda. */
export function imageThumbnailUrl(imageId: string): string {
  return `${API_URL}/images/${imageId}/thumbnail`
}

/* --- Plataforma de estudio (Fase 7, §13) --- */

import type {
  AttemptResult,
  Flashcard,
  GradeLabel,
  QuestionType,
  Quiz,
  QuizAttemptPublic,
  ReviewResult,
  StudyPlan,
  StudyStats,
  StudySubject,
  StudySummary,
  StudyTopic,
  SummaryKind,
} from "@/types/api"

export async function listSubjects(): Promise<StudySubject[]> {
  return request<StudySubject[]>("/study/subjects")
}

export async function createSubject(name: string): Promise<StudySubject> {
  return request<StudySubject>("/study/subjects", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  })
}

export async function listTopics(filter?: { subject_id?: string; status?: string; document_id?: string }): Promise<StudyTopic[]> {
  return request<StudyTopic[]>(`/study/topics${queryString(filter ?? {}) ? `?${queryString(filter ?? {})}` : ""}`)
}

export async function createTopic(body: { title: string; document_id?: string; subject_id?: string; notes?: string }): Promise<StudyTopic> {
  return request<StudyTopic>("/study/topics", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  })
}

export async function patchTopic(id: string, patch: { status?: string; notes?: string }): Promise<StudyTopic> {
  return request<StudyTopic>(`/study/topics/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  })
}

export async function listSummaries(documentId?: string): Promise<StudySummary[]> {
  return request<StudySummary[]>(`/study/summaries${documentId ? `?document_id=${documentId}` : ""}`)
}

export async function generateSummary(documentId: string, kind: SummaryKind, scope?: string): Promise<StudySummary> {
  return request<StudySummary>("/study/summaries/generate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ document_id: documentId, kind, scope }),
  })
}

export async function listFlashcards(filter?: { subject_id?: string; document_id?: string; due?: boolean }): Promise<Flashcard[]> {
  return request<Flashcard[]>(`/study/flashcards${queryString(filter ?? {}) ? `?${queryString(filter ?? {})}` : ""}`)
}

export async function createFlashcard(body: { question: string; answer: string; difficulty?: string; subject_id?: string }): Promise<Flashcard> {
  return request<Flashcard>("/study/flashcards", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  })
}

export async function generateFlashcards(documentId: string, count: number, subjectId?: string): Promise<Flashcard[]> {
  return request<Flashcard[]>("/study/flashcards/generate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ document_id: documentId, count, subject_id: subjectId }),
  })
}

export async function reviewFlashcard(id: string, grade: GradeLabel): Promise<ReviewResult> {
  return request<ReviewResult>(`/study/flashcards/${id}/review`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ grade }),
  })
}

export async function listQuizzes(subjectId?: string): Promise<Quiz[]> {
  return request<Quiz[]>(`/study/quizzes${subjectId ? `?subject_id=${subjectId}` : ""}`)
}

export async function generateQuiz(body: { document_id: string; count: number; types?: QuestionType[]; title?: string }): Promise<Quiz> {
  return request<Quiz>("/study/quizzes/generate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  })
}

export async function startAttempt(quizId: string): Promise<QuizAttemptPublic> {
  return request<QuizAttemptPublic>(`/study/quizzes/${quizId}/attempts`, { method: "POST" })
}

export async function submitAttempt(attemptId: string, answers: Record<string, string>): Promise<AttemptResult> {
  return request<AttemptResult>(`/study/attempts/${attemptId}/submit`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ answers }),
  })
}

export async function listPlans(): Promise<StudyPlan[]> {
  return request<StudyPlan[]>("/study/plans")
}

export async function createPlan(body: { title: string; goal?: string; prerequisites?: string; topics: string[] }): Promise<StudyPlan> {
  return request<StudyPlan>("/study/plans", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  })
}

export async function generatePlan(goal: string): Promise<StudyPlan> {
  return request<StudyPlan>("/study/plans/generate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ goal }),
  })
}

export async function setPlanStatus(planId: string, status: "active" | "completed"): Promise<StudyPlan> {
  return request<StudyPlan>(`/study/plans/${planId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status }),
  })
}

export async function getStudyStats(): Promise<StudyStats> {
  return request<StudyStats>("/study/stats")
}

/* --- Mapa de conocimientos (Fase 8, §14) --- */

import type {
  GraphConcept,
  GraphRelationOut,
  KnowledgeGraph,
  GraphNodeType,
  GraphRelationType,
} from "@/types/api"

export async function getKnowledgeGraph(params?: { include_pending?: boolean; origins?: string }): Promise<KnowledgeGraph> {
  const query = new URLSearchParams()
  if (params?.include_pending) query.set("include_pending", "true")
  if (params?.origins) query.set("origins", params.origins)
  const suffix = query.toString() ? `?${query.toString()}` : ""
  return request<KnowledgeGraph>(`/graph${suffix}`)
}

export async function listGraphConcepts(): Promise<GraphConcept[]> {
  return request<GraphConcept[]>("/graph/concepts")
}

export async function createGraphConcept(body: { name: string; summary?: string; aliases?: string[] }): Promise<GraphConcept> {
  return request<GraphConcept>("/graph/concepts", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  })
}

export async function deleteGraphConcept(id: string): Promise<{ deleted: boolean; relations_removed: number }> {
  return request(`/graph/concepts/${id}`, { method: "DELETE" })
}

export async function createGraphRelation(body: {
  source_type: GraphNodeType
  source_id: string
  target_type: GraphNodeType
  target_id: string
  relation_type: GraphRelationType
  explanation?: string
}): Promise<GraphRelationOut> {
  return request<GraphRelationOut>("/graph/relations", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  })
}

export async function suggestGraphRelations(conceptId: string, maxCandidates = 6): Promise<GraphRelationOut[]> {
  return request<GraphRelationOut[]>("/graph/suggestions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ concept_id: conceptId, max_candidates: maxCandidates }),
  })
}

export async function approveGraphRelation(id: string): Promise<GraphRelationOut> {
  return request<GraphRelationOut>(`/graph/relations/${id}/approve`, { method: "POST" })
}

export async function deleteGraphRelation(id: string): Promise<{ deleted: boolean }> {
  return request(`/graph/relations/${id}`, { method: "DELETE" })
}

/* --- Mantenimiento y evaluación (Fase 9, §21/§22) --- */

import type { BackupSummary, BenchmarkOut, EvalCase, EvalRun, IndexStatus, MemoryInfo } from "@/types/api"

export async function createBackup(label?: string): Promise<BackupSummary> {
  const suffix = label ? `?label=${encodeURIComponent(label)}` : ""
  return request<BackupSummary>(`/system/backup${suffix}`, { method: "POST" })
}

export async function listBackups(): Promise<BackupSummary[]> {
  return request<BackupSummary[]>("/system/backups")
}

export async function restoreBackup(name: string): Promise<{ restored: string; integrity_check: string; documents_files: number }> {
  return request("/system/restore", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  })
}

export async function getIndexStatus(): Promise<IndexStatus> {
  return request<IndexStatus>("/system/indexes")
}

export async function reindexIndexes(reembed = false): Promise<{ fts: Record<string, unknown>; qdrant: Record<string, unknown> }> {
  return request("/system/reindex", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reembed }),
  })
}

export async function runBenchmark(queries = 10, topK = 8): Promise<BenchmarkOut> {
  return request<BenchmarkOut>("/system/benchmark", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ queries, top_k: topK }),
  })
}

export async function listBenchmarks(limit = 5): Promise<BenchmarkOut[]> {
  return request<BenchmarkOut[]>(`/system/benchmarks?limit=${limit}`)
}

export async function getMemoryInfo(): Promise<MemoryInfo> {
  return request<MemoryInfo>("/system/memory")
}

export async function unloadModels(): Promise<{ unloaded: string; note: string }> {
  return request("/system/memory/unload", { method: "POST" })
}

export async function listEvalCases(): Promise<EvalCase[]> {
  return request<EvalCase[]>("/eval/cases")
}

export async function createEvalCase(body: { question: string; expected_document_title: string; expected_fragment?: string; notes?: string }): Promise<EvalCase> {
  return request<EvalCase>("/eval/cases", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  })
}

export async function deleteEvalCase(id: string): Promise<{ deleted: boolean }> {
  return request(`/eval/cases/${id}`, { method: "DELETE" })
}

export async function runRagEvaluation(topK = 5, useHybrid = false): Promise<EvalRun> {
  return request<EvalRun>("/eval/run", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ top_k: topK, use_hybrid: useHybrid }),
  })
}

export async function listEvalRuns(limit = 10): Promise<{ id: string; hit_rate: number; mrr: number; citation_precision: number; total_cases: number; top_k: number; hybrid_used: boolean; created_at: string }[]> {
  return request(`/eval/runs?limit=${limit}`)
}

export async function getEvalRun(id: string): Promise<EvalRun> {
  return request<EvalRun>(`/eval/runs/${id}`)
}
