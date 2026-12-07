import { useRef, useState, type DragEvent, type ChangeEvent } from "react"

import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  CopyPlus,
  FileText,
  Layers,
  Library,
  Loader2,
  RefreshCw,
  Trash2,
  Upload,
} from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import {
  useDeleteDocument,
  useDocumentChunks,
  useDocumentDetail,
  useDocuments,
  useIngestionJobs,
  useReindexDocument,
  useRetryJob,
  useUploadDocument,
} from "@/hooks/use-library"
import { cn } from "@/lib/utils"
import type { DocumentStatus, DocumentItem, JobItem, JobStatus, ImportResult } from "@/types/api"

const DOC_STATUS: Record<DocumentStatus, { label: string; variant: "secondary" | "warning" | "success" | "destructive" }> = {
  pending: { label: "En cola", variant: "secondary" },
  processing: { label: "Procesando", variant: "warning" },
  processed: { label: "Procesado", variant: "success" },
  indexed: { label: "Indexado", variant: "success" },
  error: { label: "Error", variant: "destructive" },
}

const JOB_STATUS: Record<JobStatus, { label: string; variant: "secondary" | "warning" | "success" | "destructive" | "muted" }> = {
  queued: { label: "En cola", variant: "secondary" },
  running: { label: "En proceso", variant: "warning" },
  completed: { label: "Completado", variant: "success" },
  error: { label: "Error", variant: "destructive" },
  cancelled: { label: "Cancelado", variant: "muted" },
}

function fmtBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

function fmtDate(value: string | null): string {
  return value ? new Date(value).toLocaleString("es-ES", { dateStyle: "short", timeStyle: "short" }) : "—"
}

/* --- Panel de importación -------------------------------------------------- */

function ImportPanel({ subject }: { subject: string }) {
  const upload = useUploadDocument()
  const inputRef = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)
  const [results, setResults] = useState<ImportResult[]>([])

  const sendFiles = async (files: FileList | File[]) => {
    const collected: ImportResult[] = []
    for (const file of Array.from(files)) {
      try {
        collected.push(await upload.mutateAsync({ file, subject: subject || undefined }))
      } catch (error) {
        collected.push({
          status: "error",
          message: error instanceof Error ? error.message : "Error inesperado al importar.",
        })
      }
    }
    setResults(collected)
  }

  const onDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault()
    setDragging(false)
    if (event.dataTransfer.files.length) void sendFiles(event.dataTransfer.files)
  }

  const onPick = (event: ChangeEvent<HTMLInputElement>) => {
    if (event.target.files?.length) void sendFiles(event.target.files)
    event.target.value = ""
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Importar documentos</CardTitle>
        <CardDescription>
          PDF, Markdown (.md) e imágenes (.png, .jpg, .webp, .gif, .bmp, .tif) — Fases 2 y 6: las imágenes se procesan con OCR y visión.
          Se detectan duplicados por SHA-256; los originales nunca se modifican.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div
          role="button"
          tabIndex={0}
          onClick={() => inputRef.current?.click()}
          onKeyDown={(event) => event.key === "Enter" && inputRef.current?.click()}
          onDragOver={(event) => {
            event.preventDefault()
            setDragging(true)
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          className={cn(
            "flex cursor-pointer flex-col items-center justify-center gap-2 rounded-lg border border-dashed p-8 text-center transition-colors",
            dragging ? "border-primary bg-accent" : "hover:bg-accent/50"
          )}
        >
          {upload.isPending ? (
            <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" aria-hidden />
          ) : (
            <Upload className="h-6 w-6 text-muted-foreground" aria-hidden />
          )}
          <p className="text-sm font-medium">
            {upload.isPending ? "Subiendo…" : "Arrastra archivos aquí o haz clic para seleccionar"}
          </p>
          <p className="text-xs text-muted-foreground">Individual o por lotes · límite configurable (100 MB por defecto)</p>
          <input
            ref={inputRef}
            type="file"
            multiple
            accept=".pdf,.md,.markdown,.png,.jpg,.jpeg,.webp,.gif,.bmp,.tif,.tiff"
            className="hidden"
            onChange={onPick}
          />
        </div>

        {results.length > 0 && (
          <ul className="space-y-2">
            {results.map((result, index) => (
              <li key={index} className="flex items-start gap-2 rounded-md border p-3 text-sm">
                {result.status === "created" ? (
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-success" aria-hidden />
                ) : result.status === "duplicate" ? (
                  <CopyPlus className="mt-0.5 h-4 w-4 shrink-0 text-warning" aria-hidden />
                ) : (
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-destructive" aria-hidden />
                )}
                <span className="text-muted-foreground">
                  <span className="font-medium text-foreground">
                    {result.status === "created"
                      ? "Importado:"
                      : result.status === "duplicate"
                        ? "Duplicado:"
                        : "Error:"}
                  </span>{" "}
                  {result.message}
                </span>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  )
}

/* --- Tabla de documentos ---------------------------------------------------- */

function DocumentRow({
  document,
  expanded,
  onToggle,
  onDelete,
  onReindex,
  busy,
}: {
  document: DocumentItem
  expanded: boolean
  onToggle: () => void
  onDelete: (purgeFile: boolean) => void
  onReindex: () => void
  busy: boolean
}) {
  const status = DOC_STATUS[document.status]

  return (
    <>
      <tr className="border-t hover:bg-accent/40">
        <td className="py-2.5 pl-2 pr-3">
          <button
            type="button"
            onClick={onToggle}
            className="flex items-center gap-2 text-left"
            aria-expanded={expanded}
          >
            {expanded ? (
              <ChevronDown className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
            ) : (
              <ChevronRight className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
            )}
            <span className="max-w-[16rem] truncate font-medium md:max-w-[24rem]">{document.title}</span>
          </button>
        </td>
        <td className="px-3 py-2.5">
          <Badge variant="secondary" className="uppercase">{document.format}</Badge>
        </td>
        <td className="px-3 py-2.5">
          <Badge variant={status.variant}>{status.label}</Badge>
        </td>
        <td className="px-3 py-2.5 text-muted-foreground">{document.chunks_count}</td>
        <td className="hidden px-3 py-2.5 text-muted-foreground md:table-cell">
          {document.page_count ?? "—"}
        </td>
        <td className="hidden px-3 py-2.5 text-muted-foreground lg:table-cell">{fmtBytes(document.size_bytes)}</td>
        <td className="hidden px-3 py-2.5 text-muted-foreground lg:table-cell">{fmtDate(document.imported_at)}</td>
        <td className="py-2.5 pr-2">
          <div className="flex justify-end gap-1">
            <Button variant="ghost" size="icon" title="Reprocesar" onClick={onReindex} disabled={busy}>
              <RefreshCw className={cn("h-4 w-4", busy && "animate-spin")} />
            </Button>
            <Button
              variant="ghost"
              size="icon"
              title="Eliminar (conserva el original)"
              onClick={() => {
                if (window.confirm(`¿Eliminar «${document.title}» de la biblioteca? El archivo original se conserva.`)) {
                  onDelete(false)
                }
              }}
            >
              <Trash2 className="h-4 w-4 text-destructive" />
            </Button>
          </div>
        </td>
      </tr>
      {expanded && <DocumentDetailRow documentId={document.id} errorMessage={document.error_message} />}
    </>
  )
}

function DocumentDetailRow({ documentId, errorMessage }: { documentId: string; errorMessage: string | null }) {
  const detail = useDocumentDetail(documentId)
  const chunks = useDocumentChunks(documentId)

  return (
    <tr className="bg-muted/30">
      <td colSpan={7} className="p-4">
        {detail.data && (
          <dl className="mb-4 grid grid-cols-2 gap-x-6 gap-y-1.5 text-xs md:grid-cols-4">
            <div><dt className="text-muted-foreground">Archivo</dt><dd className="truncate font-mono">{detail.data.original_name}</dd></div>
            <div><dt className="text-muted-foreground">Autor</dt><dd className="truncate">{detail.data.author ?? "—"}</dd></div>
            <div><dt className="text-muted-foreground">Idioma</dt><dd>{detail.data.language ?? "—"}</dd></div>
            <div><dt className="text-muted-foreground">Categoría</dt><dd className="truncate">{detail.data.subject ?? "—"}</dd></div>
            <div><dt className="text-muted-foreground">Fragmentos</dt><dd>{detail.data.chunks_count} ({detail.data.total_tokens.toLocaleString("es-ES")} tokens)</dd></div>
            <div><dt className="text-muted-foreground">Páginas</dt><dd>{detail.data.page_count ?? "—"}</dd></div>
            <div><dt className="text-muted-foreground">Importado</dt><dd>{fmtDate(detail.data.imported_at)}</dd></div>
            <div><dt className="text-muted-foreground">Procesado</dt><dd>{fmtDate(detail.data.processed_at)}</dd></div>
            <div className="col-span-2 md:col-span-4"><dt className="text-muted-foreground">SHA-256</dt><dd className="truncate font-mono">{detail.data.sha256}</dd></div>
          </dl>
        )}
        {errorMessage && (
          <p className="mb-3 flex items-start gap-2 rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
            {errorMessage}
          </p>
        )}
        {chunks.data && chunks.data.total > 0 && (
          <div className="space-y-2">
            <p className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
              <Layers className="h-3.5 w-3.5" aria-hidden /> Primeros {chunks.data.items.length} de {chunks.data.total} fragmentos
            </p>
            <ul className="space-y-1.5">
              {chunks.data.items.map((chunk) => (
                <li key={chunk.id} className="rounded-md border p-2.5 text-xs">
                  <p className="mb-1 flex flex-wrap items-center gap-1.5 text-muted-foreground">
                    <Badge variant="muted">#{chunk.seq + 1}</Badge>
                    <Badge variant="muted">{chunk.content_type}</Badge>
                    <span>{chunk.token_count} tokens</span>
                    {chunk.page_start && <span>· p. {chunk.page_start}{chunk.page_end !== chunk.page_start ? `–${chunk.page_end}` : ""}</span>}
                    {chunk.heading_path && <span className="truncate">· {chunk.heading_path}</span>}
                  </p>
                  <p className="line-clamp-3 leading-relaxed text-foreground/80">{chunk.content}</p>
                </li>
              ))}
            </ul>
          </div>
        )}
      </td>
    </tr>
  )
}

/* --- Trabajos recientes ------------------------------------------------------ */

function JobsPanel() {
  const jobs = useIngestionJobs({ limit: 8 })
  const retry = useRetryJob()

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Cola de procesamiento</CardTitle>
        <CardDescription>
          Trabajos recientes (importación y reprocesado). La cola persiste en SQLite y se recupera al reiniciar.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {jobs.data && jobs.data.items.length > 0 ? (
          <ul className="space-y-2">
            {jobs.data.items.map((job: JobItem) => {
              const status = JOB_STATUS[job.status]
              return (
                <li key={job.id} className="flex flex-wrap items-center gap-2 rounded-md border p-2.5 text-sm">
                  <Badge variant={status.variant}>{status.label}</Badge>
                  <span className="text-muted-foreground">
                    {job.job_type === "reindex" ? "Reprocesado" : "Importación"} · intento {job.attempts}
                  </span>
                  {job.detail && <span className="truncate text-xs text-muted-foreground">· {job.detail}</span>}
                  {job.error_message && (
                    <span className="w-full truncate text-xs text-destructive" title={job.error_message}>
                      ⚠ {job.error_message}
                    </span>
                  )}
                  <span className="ml-auto flex gap-1">
                    {(job.status === "error" || job.status === "cancelled") && (
                      <Button variant="outline" size="sm" onClick={() => retry.mutate(job.id)} disabled={retry.isPending}>
                        <RefreshCw className="h-3.5 w-3.5" /> Reintentar
                      </Button>
                    )}
                  </span>
                </li>
              )
            })}
          </ul>
        ) : (
          <p className="text-sm text-muted-foreground">No hay trabajos registrados todavía.</p>
        )}
      </CardContent>
    </Card>
  )
}

/* --- Página ------------------------------------------------------------------ */

export function LibraryPage() {
  const [statusFilter, setStatusFilter] = useState("")
  const [formatFilter, setFormatFilter] = useState("")
  const [search, setSearch] = useState("")
  const [subject, setSubject] = useState("")
  const [expandedId, setExpandedId] = useState<string | null>(null)
  const documents = useDocuments({
    status: (statusFilter || undefined) as DocumentStatus | undefined,
    format: (formatFilter || undefined) as "pdf" | "markdown" | undefined,
    q: search || undefined,
    limit: 100,
  })
  const deleteDoc = useDeleteDocument()
  const reindex = useReindexDocument()

  const handleDelete = (id: string, purgeFile: boolean) => deleteDoc.mutate({ id, purgeFile })

  return (
    <div className="space-y-6 animate-fade-in">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Biblioteca</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Importa, administra y reprocesa tus fuentes. Un documento solo se marca como procesado
          cuando la extracción y la fragmentación terminaron con éxito.
        </p>
      </div>

      <div className="flex items-center gap-2 text-xs text-muted-foreground">
        <Library className="h-4 w-4" aria-hidden />
        <label htmlFor="subject-input" className="sr-only">Categoría para la próxima importación</label>
        <input
          id="subject-input"
          value={subject}
          onChange={(event) => setSubject(event.target.value)}
          placeholder="Categoría opcional para importar (p. ej. Física)"
          className="w-72 rounded-md border bg-card px-2.5 py-1.5 text-sm text-foreground outline-none focus:ring-1 focus:ring-ring"
        />
      </div>

      <ImportPanel subject={subject} />

      <Card>
        <CardHeader className="pb-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <FileText className="h-4 w-4 text-muted-foreground" aria-hidden />
              <CardTitle className="text-base">Documentos</CardTitle>
              {documents.data && (
                <Badge variant="secondary">{documents.data.total}</Badge>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <input
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Buscar por título…"
                className="w-44 rounded-md border bg-card px-2.5 py-1.5 text-sm outline-none focus:ring-1 focus:ring-ring"
                aria-label="Buscar por título"
              />
              <select
                value={statusFilter}
                onChange={(event) => setStatusFilter(event.target.value)}
                className="rounded-md border bg-card px-2 py-1.5 text-sm"
                aria-label="Filtrar por estado"
              >
                <option value="">Estado: todos</option>
                <option value="pending">En cola</option>
                <option value="processing">Procesando</option>
                <option value="processed">Procesados (sin indexar)</option>
                <option value="indexed">Indexados (RAG listo)</option>
                <option value="error">Con error</option>
              </select>
              <select
                value={formatFilter}
                onChange={(event) => setFormatFilter(event.target.value)}
                className="rounded-md border bg-card px-2 py-1.5 text-sm"
                aria-label="Filtrar por formato"
              >
                <option value="">Formato: todos</option>
                <option value="pdf">PDF</option>
                <option value="markdown">Markdown</option>
              </select>
            </div>
          </div>
        </CardHeader>
        <CardContent className="pb-4">
          {documents.isLoading ? (
            <div className="h-40 animate-pulse rounded-md bg-muted/40" aria-hidden />
          ) : documents.isError ? (
            <p className="flex items-center gap-2 p-4 text-sm text-destructive">
              <AlertTriangle className="h-4 w-4" aria-hidden />
              No se pudo cargar la biblioteca: {documents.error instanceof Error ? documents.error.message : "error desconocido"}
            </p>
          ) : documents.data && documents.data.items.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[640px] text-sm">
                <thead>
                  <tr className="text-left text-xs text-muted-foreground">
                    <th className="pb-2 pl-2 font-medium">Título</th>
                    <th className="px-3 pb-2 font-medium">Formato</th>
                    <th className="px-3 pb-2 font-medium">Estado</th>
                    <th className="px-3 pb-2 font-medium">Fragmentos</th>
                    <th className="hidden px-3 pb-2 font-medium md:table-cell">Páginas</th>
                    <th className="hidden px-3 pb-2 font-medium lg:table-cell">Tamaño</th>
                    <th className="hidden px-3 pb-2 font-medium lg:table-cell">Importado</th>
                    <th className="pb-2 pr-2 text-right font-medium">Acciones</th>
                  </tr>
                </thead>
                <tbody>
                  {documents.data.items.map((document) => (
                    <DocumentRow
                      key={document.id}
                      document={document}
                      expanded={expandedId === document.id}
                      onToggle={() => setExpandedId(expandedId === document.id ? null : document.id)}
                      onDelete={(purgeFile) => handleDelete(document.id, purgeFile)}
                      onReindex={() => reindex.mutate(document.id)}
                      busy={reindex.isPending && reindex.variables === document.id}
                    />
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="flex flex-col items-center gap-2 py-10 text-center">
              <Library className="h-8 w-8 text-muted-foreground/50" aria-hidden />
              <p className="text-sm font-medium text-foreground/80">Tu biblioteca está vacía</p>
              <p className="max-w-[40ch] text-xs text-muted-foreground">
                Importa tus primeros PDF o apuntes Markdown con el panel de arriba.
              </p>
            </div>
          )}
        </CardContent>
      </Card>

      <JobsPanel />
    </div>
  )
}
