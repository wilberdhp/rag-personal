import { useEffect, useMemo, useState } from "react"

import { Link, useSearchParams } from "react-router-dom"

import {
  FileText,
  Hash,
  ListFilter,
  Loader2,
  MessagesSquare,
  ScanSearch,
  Sheet,
  TerminalSquare,
} from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { useDocumentChunks, useDocumentDetail, useDocuments } from "@/hooks/use-library"
import { cn } from "@/lib/utils"
import type { ChunkItem, DocumentStatus } from "@/types/api"

const STATUS_LABELS: Record<DocumentStatus, string> = {
  pending: "En cola",
  processing: "Procesando",
  processed: "Procesado",
  indexed: "Indexado",
  error: "Error",
}

const CONTENT_TYPE_ICON: Record<string, typeof FileText> = {
  text: FileText,
  table: Sheet,
  code: TerminalSquare,
}

function chunkLocation(chunk: ChunkItem): string {
  const parts = [chunk.chapter, chunk.section !== chunk.chapter ? chunk.section : null].filter(
    (value): value is string => Boolean(value)
  )
  const page = chunk.page_start
    ? `p. ${chunk.page_start}${chunk.page_end && chunk.page_end !== chunk.page_start ? `–${chunk.page_end}` : ""}`
    : null
  return [...parts, page].filter(Boolean).join(" · ")
}

/**
 * Explorador de fuentes (Fase 4, §15): lectura del contenido real de la
 * biblioteca fragmento a fragmento, con filtros, búsqueda dentro del documento
 * y acceso directo desde las citas del chat (?doc=<id>&chunk=<id>).
 */
export function DocumentsPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const documentId = searchParams.get("doc")
  const targetChunk = searchParams.get("chunk")

  const [subjectFilter, setSubjectFilter] = useState("")
  const [formatFilter, setFormatFilter] = useState("")
  const [statusFilter, setStatusFilter] = useState("")
  const [textFilter, setTextFilter] = useState("")
  const [chunkQuery, setChunkQuery] = useState("")
  const [openChunk, setOpenChunk] = useState<string | null>(null)

  const list = useDocuments({
    subject: subjectFilter || undefined,
    format: (formatFilter || undefined) as "pdf" | "markdown" | undefined,
    status: (statusFilter || undefined) as DocumentStatus | undefined,
    limit: 200,
  })
  const detail = useDocumentDetail(documentId)
  const chunks = useDocumentChunks(documentId, 500)

  const subjects = useMemo(() => {
    const set = new Set<string>()
    for (const item of list.data?.items ?? []) {
      if (item.subject) set.add(item.subject)
    }
    return [...set].sort()
  }, [list.data])

  // abre el fragmento solicitado desde una cita del chat
  useEffect(() => {
    if (targetChunk) {
      setOpenChunk(targetChunk)
    }
  }, [targetChunk, chunks.data])

  useEffect(() => {
    if (targetChunk) {
      setSearchParams({}, { replace: true })
    }
  }, [openChunk, targetChunk, setSearchParams])

  const visibleChunks = useMemo(() => {
    const query = chunkQuery.trim().toLowerCase()
    const items = chunks.data?.items ?? []
    if (!query) return items
    return items.filter(
      (chunk) =>
        chunk.content.toLowerCase().includes(query) ||
        (chunk.chapter ?? "").toLowerCase().includes(query) ||
        (chunk.section ?? "").toLowerCase().includes(query)
    )
  }, [chunks.data, chunkQuery])

  return (
    <div className="space-y-6 animate-fade-in">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Explorador de documentos</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Navega por el contenido real de tu biblioteca: fragmentos estructurales con su capítulo,
          sección y página de origen. Las citas del chat enlazan aquí al fragmento concreto.
        </p>
      </div>

      <div className="grid gap-5 lg:grid-cols-[22rem_1fr]">
        {/* --- lista de documentos --- */}
        <div className="space-y-3">
          <Card>
            <CardContent className="space-y-2.5 p-3.5">
              <div className="flex items-center gap-2 text-sm text-muted-foreground">
                <ListFilter className="h-4 w-4" aria-hidden /> Filtros
              </div>
              <input
                value={textFilter}
                onChange={(event) => setTextFilter(event.target.value)}
                placeholder="Buscar por título o archivo…"
                className="w-full rounded-md border bg-card px-2.5 py-1.5 text-sm outline-none focus:ring-1 focus:ring-ring"
                aria-label="Buscar documentos"
              />
              <select
                value={subjectFilter}
                onChange={(event) => setSubjectFilter(event.target.value)}
                className="w-full rounded-md border bg-card px-2 py-1.5 text-sm"
                aria-label="Filtrar por categoría"
              >
                <option value="">Categoría: todas</option>
                {subjects.map((subject) => (
                  <option key={subject} value={subject}>
                    {subject}
                  </option>
                ))}
              </select>
              <div className="flex gap-2">
                <select
                  value={formatFilter}
                  onChange={(event) => setFormatFilter(event.target.value)}
                  className="w-full rounded-md border bg-card px-2 py-1.5 text-sm"
                  aria-label="Filtrar por formato"
                >
                  <option value="">Formato</option>
                  <option value="pdf">PDF</option>
                  <option value="markdown">Markdown</option>
                </select>
                <select
                  value={statusFilter}
                  onChange={(event) => setStatusFilter(event.target.value)}
                  className="w-full rounded-md border bg-card px-2 py-1.5 text-sm"
                  aria-label="Filtrar por estado"
                >
                  <option value="">Estado</option>
                  {Object.entries(STATUS_LABELS).map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
              </div>
            </CardContent>
          </Card>

          <div className="max-h-[28rem] space-y-1.5 overflow-y-auto pr-1">
            {list.isLoading && (
              <p className="flex items-center gap-2 p-3 text-sm text-muted-foreground">
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> Cargando biblioteca…
              </p>
            )}
            {(list.data?.items ?? [])
              .filter(
                (item) =>
                  (!textFilter.trim() ||
                    item.title.toLowerCase().includes(textFilter.trim().toLowerCase()) ||
                    item.original_name.toLowerCase().includes(textFilter.trim().toLowerCase())) &&
                  (!subjectFilter || item.subject === subjectFilter)
              )
              .map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => {
                    setSearchParams({ doc: item.id }, { replace: true })
                    setOpenChunk(null)
                    setChunkQuery("")
                  }}
                  className={cn(
                    "w-full rounded-md border px-3 py-2 text-left transition-colors",
                    item.id === documentId ? "border-primary bg-accent" : "hover:bg-accent/60"
                  )}
                >
                  <span className="flex items-center gap-2 text-sm font-medium">
                    <FileText className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
                    <span className="min-w-0 flex-1 truncate">{item.title}</span>
                  </span>
                  <span className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
                    <Badge variant="muted">{STATUS_LABELS[item.status as DocumentStatus] ?? item.status}</Badge>
                    {item.subject && <Badge variant="secondary">{item.subject}</Badge>}
                    <span className="uppercase">{item.format}</span>
                    <span>· {item.chunks_count} fragmentos</span>
                  </span>
                </button>
              ))}
            {list.data && list.data.items.length === 0 && (
              <p className="rounded-md border border-dashed p-4 text-center text-sm text-muted-foreground">
                Sin documentos que coincidan. Importa archivos en la{" "}
                <Link to="/library" className="underline underline-offset-2">
                  Biblioteca
                </Link>
                .
              </p>
            )}
          </div>
        </div>

        {/* --- contenido del documento --- */}
        <div className="space-y-4">
          {!documentId ? (
            <Card>
              <CardContent className="flex flex-col items-center gap-2 py-16 text-center">
                <ScanSearch className="h-8 w-8 text-muted-foreground/50" aria-hidden />
                <p className="text-sm font-medium text-foreground/80">Elige un documento</p>
                <p className="max-w-[42ch] text-xs text-muted-foreground">
                  Selecciona uno a la izquierda para ver sus fragmentos, o llega aquí desde una cita
                  del chat.
                </p>
                <Button asChild variant="outline" size="sm">
                  <Link to="/chat">
                    <MessagesSquare className="h-4 w-4" aria-hidden /> Ir al chat
                  </Link>
                </Button>
              </CardContent>
            </Card>
          ) : detail.isLoading || chunks.isLoading ? (
            <Card>
              <CardContent className="flex items-center gap-2 p-6 text-sm text-muted-foreground">
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> Cargando documento…
              </CardContent>
            </Card>
          ) : detail.data ? (
            <>
              <Card>
                <CardHeader className="pb-3">
                  <CardTitle className="text-lg">{detail.data.title}</CardTitle>
                  <CardDescription className="flex flex-wrap items-center gap-1.5">
                    <Badge variant="muted">{STATUS_LABELS[detail.data.status as DocumentStatus] ?? detail.data.status}</Badge>
                    <Badge variant="secondary" className="uppercase">{detail.data.format}</Badge>
                    {detail.data.subject && <Badge variant="secondary">{detail.data.subject}</Badge>}
                    {detail.data.author && <span>{detail.data.author}</span>}
                    <span>
                      {detail.data.page_count ? `${detail.data.page_count} páginas · ` : ""}
                      {detail.data.chunks_count} fragmentos ·{" "}
                      {(detail.data.size_bytes / 1024).toFixed(0)} KB
                    </span>
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-1.5 text-xs text-muted-foreground">
                  <p>
                    Archivo: <code className="font-mono">{detail.data.original_name}</code> ·
                    SHA-256: <code className="font-mono">{detail.data.sha256.slice(0, 16)}…</code>
                  </p>
                  {detail.data.embedding_model && (
                    <p>
                      Indexado con{" "}
                      <code className="font-mono">{detail.data.embedding_model}</code>
                      {detail.data.indexing_config && (
                        <>
                          {" "}
                          ·{" "}
                          <code className="font-mono">
                            {(() => {
                              try {
                                const config = JSON.parse(detail.data.indexing_config) as {
                                  collection?: string
                                  vector_size?: number
                                }
                                return `${config.collection ?? "?"} · dim ${config.vector_size ?? "?"}`
                              } catch {
                                return null
                              }
                            })()}
                          </code>
                        </>
                      )}
                    </p>
                  )}
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="pb-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <CardTitle className="text-base">
                      Fragmentos <span className="text-muted-foreground">({visibleChunks.length})</span>
                    </CardTitle>
                    <input
                      value={chunkQuery}
                      onChange={(event) => setChunkQuery(event.target.value)}
                      placeholder="Buscar dentro del documento…"
                      className="w-56 rounded-md border bg-card px-2.5 py-1.5 text-sm outline-none focus:ring-1 focus:ring-ring"
                      aria-label="Buscar dentro del documento"
                    />
                  </div>
                </CardHeader>
                <CardContent className="space-y-2">
                  {visibleChunks.length === 0 ? (
                    <p className="py-4 text-center text-sm text-muted-foreground">
                      {chunkQuery ? "Ningún fragmento coincide con la búsqueda." : "Sin fragmentos: procesa el documento en la Biblioteca."}
                    </p>
                  ) : (
                    visibleChunks.map((chunk) => {
                      const Icon = CONTENT_TYPE_ICON[chunk.content_type] ?? FileText
                      const isOpen = openChunk === chunk.id
                      return (
                        <div
                          key={chunk.id}
                          className={cn(
                            "rounded-lg border",
                            isOpen ? "border-primary/60" : "hover:bg-accent/40",
                            targetChunk === chunk.id && "border-primary"
                          )}
                        >
                          <button
                            type="button"
                            onClick={() => setOpenChunk(isOpen ? null : chunk.id)}
                            className="flex w-full flex-wrap items-center gap-2 px-3 py-2 text-left"
                            aria-expanded={isOpen}
                          >
                            <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
                              <Hash className="h-3 w-3" aria-hidden />
                              {chunk.seq + 1}
                            </span>
                            <Icon className="h-3.5 w-3.5 text-muted-foreground" aria-hidden />
                            <Badge variant="muted">{chunk.content_type}</Badge>
                            <span className="text-xs text-muted-foreground">{chunkLocation(chunk)}</span>
                            <span className="ml-auto text-xs text-muted-foreground">
                              ~{chunk.token_count} tokens
                            </span>
                          </button>
                          {isOpen && (
                            <div className="border-t px-3 py-2.5">
                              <p className="whitespace-pre-wrap text-sm leading-relaxed text-foreground/90">
                                {chunk.content}
                              </p>
                            </div>
                          )}
                        </div>
                      )
                    })
                  )}
                </CardContent>
              </Card>
            </>
          ) : (
            <Card>
              <CardContent className="p-6 text-sm text-destructive">
                No se pudo cargar el documento (puede haber sido eliminado).{" "}
                <Button variant="outline" size="sm" onClick={() => setSearchParams({}, { replace: true })}>
                  Volver
                </Button>
              </CardContent>
            </Card>
          )}
        </div>
      </div>
    </div>
  )
}
