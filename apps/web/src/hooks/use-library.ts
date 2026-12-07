import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"

import { api } from "@/lib/api"
import type {
  ChunkItem,
  DocumentFilters,
  DocumentItem,
  JobItem,
  Paginated,
} from "@/types/api"

/** Sondeo rápido solo mientras haya trabajo pendiente o en proceso. */
function busyInterval<T extends { items: Array<{ status: string }> }>(
  query: { state: { data?: T } },
  pace = 1500
): number | false {
  const data = query.state.data
  const busy = data?.items.some(
    (item) => item.status === "pending" || item.status === "processing" || item.status === "queued" || item.status === "running"
  )
  return busy ? pace : false
}

export function useDocuments(filters: DocumentFilters) {
  return useQuery({
    queryKey: ["documents", filters],
    queryFn: () => api.documents.list(filters),
    refetchInterval: (query) => busyInterval<Paginated<DocumentItem>>(query),
  })
}

export function useDocumentDetail(documentId: string | null) {
  return useQuery({
    queryKey: ["document", documentId],
    queryFn: () => api.documents.detail(documentId as string),
    enabled: !!documentId,
  })
}

export function useDocumentChunks(documentId: string | null, limit = 20) {
  return useQuery({
    queryKey: ["chunks", documentId, limit],
    queryFn: () => api.documents.chunks(documentId as string, limit, 0),
    enabled: !!documentId,
  })
}

export function useIngestionJobs(filters: { limit?: number } = {}) {
  return useQuery({
    queryKey: ["ingestion-jobs", filters],
    queryFn: () => api.ingestion.jobs(filters),
    refetchInterval: (query) => busyInterval<Paginated<JobItem>>(query, 2000),
  })
}

/** Invalida todo lo que depende de los datos de la biblioteca (y el dashboard). */
function useInvalidateLibrary() {
  const queryClient = useQueryClient()
  return () => {
    queryClient.invalidateQueries({ queryKey: ["documents"] })
    queryClient.invalidateQueries({ queryKey: ["document"] })
    queryClient.invalidateQueries({ queryKey: ["chunks"] })
    queryClient.invalidateQueries({ queryKey: ["ingestion-jobs"] })
    queryClient.invalidateQueries({ queryKey: ["system-status"] })
  }
}

export function useUploadDocument() {
  const invalidate = useInvalidateLibrary()
  return useMutation({
    mutationFn: (input: { file: File; subject?: string }) =>
      api.documents.upload(input.file, input.subject),
    onSuccess: () => invalidate(),
  })
}

export function useDeleteDocument() {
  const invalidate = useInvalidateLibrary()
  return useMutation({
    mutationFn: (input: { id: string; purgeFile: boolean }) =>
      api.documents.remove(input.id, input.purgeFile),
    onSuccess: () => invalidate(),
  })
}

export function useReindexDocument() {
  const invalidate = useInvalidateLibrary()
  return useMutation({
    mutationFn: (id: string) => api.documents.reindex(id),
    onSuccess: () => invalidate(),
  })
}

export function useRetryJob() {
  const invalidate = useInvalidateLibrary()
  return useMutation({
    mutationFn: (jobId: string) => api.ingestion.retry(jobId),
    onSuccess: () => invalidate(),
  })
}

export function useCancelJob() {
  const invalidate = useInvalidateLibrary()
  return useMutation({
    mutationFn: (jobId: string) => api.ingestion.cancel(jobId),
    onSuccess: () => invalidate(),
  })
}

export type { ChunkItem }
