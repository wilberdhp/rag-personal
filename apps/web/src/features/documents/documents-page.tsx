import { useEffect, useMemo, useState } from "react"

import { Link, useSearchParams } from "react-router-dom"

import { useQuery, useQueryClient } from "@tanstack/react-query"

import {
  BookMarked,
  FileText,
  Hash,
  ImageIcon,
  ListFilter,
  Loader2,
  MessagesSquare,
  ScanSearch,
  Sheet,
  TerminalSquare,
  WandSparkles,
} from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { useDocumentChunks, useDocumentDetail, useDocuments } from "@/hooks/use-library"
import {
  analyzeImage,
  createTopic,
  generateSummary,
  imageFileUrl,
  imageThumbnailUrl,
  listDocumentImages,
  listSummaries,
  listTopics,
  patchTopic,
} from "@/lib/api"
import { cn } from "@/lib/utils"
import type {
  ChunkItem,
  DocumentFormat,
  DocumentStatus,
  ImageAssetItem,
  StudySummary,
  SummaryKind,
} from "@/types/api"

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

const SUMMARY_KINDS: { value: SummaryKind; label: string }[] = [
  { value: "general", label: "Resumen general" },
  { value: "chapter", label: "Por capítulo" },
  { value: "section", label: "Por sección" },
  { value: "scheme", label: "Esquema" },
  { value: "key_concepts", label: "Conceptos clave" },
  { value: "glossary", label: "Glosario" },
  { value: "comparison", label: "Comparaciones" },
  { value: "study_guide", label: "Guía de estudio" },
]

function summaryPages(summary: StudySummary): string {
  const pages = [...new Set(summary.source_refs.flatMap((ref) => ref.pages ?? []))].sort((a, b) => a - b)
  return pages.length ? `páginas ${pages.join(", ")}` : "sin páginas registradas"
}

/** Estudio del documento (Fase 7, §13.A/§13.C): resúmenes con referencias y temas con estado. */
function DocumentStudyPanel({ documentId }: { documentId: string }) {
  const queryClient = useQueryClient()
  const summaries = useQuery({
    queryKey: ["study-summaries", documentId],
    queryFn: () => listSummaries(documentId),
  })
  const topics = useQuery({
    queryKey: ["study-topics", documentId],
    queryFn: () => listTopics({ document_id: documentId }),
  })
  const [kind, setKind] = useState<SummaryKind>("general")
  const [scope, setScope] = useState("")
  const [generating, setGenerating] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [openSummary, setOpenSummary] = useState<string | null>(null)
  const [newTopic, setNewTopic] = useState("")
  const [topicBusy, setTopicBusy] = useState(false)

  const run = async (action: () => Promise<void>) => {
    setError(null)
    try {
      await action()
    } catch (panelError) {
      setError(panelError instanceof Error ? panelError.message : "La operación falló.")
    }
  }

  const generate = async () => {
    setGenerating(true)
    await run(async () => {
      await generateSummary(documentId, kind, scope.trim() || undefined)
      await queryClient.invalidateQueries({ queryKey: ["study-summaries", documentId] })
    })
    setGenerating(false)
  }

  const addTopic = async () => {
    if (!newTopic.trim()) return
    setTopicBusy(true)
    await run(async () => {
      await createTopic({ title: newTopic.trim(), document_id: documentId })
      setNewTopic("")
      await queryClient.invalidateQueries({ queryKey: ["study-topics", documentId] })
    })
    setTopicBusy(false)
  }

  const cycleStatus = async (topicId: string, current: string) => {
    const next = current === "pending" ? "in_progress" : current === "in_progress" ? "completed" : "pending"
    await run(async () => {
      await patchTopic(topicId, { status: next })
      await queryClient.invalidateQueries({ queryKey: ["study-topics", documentId] })
    })
  }

  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="flex items-center gap-2 text-base">
          <BookMarked className="h-4 w-4" aria-hidden /> Estudio
        </CardTitle>
        <CardDescription>
          Resúmenes generados desde el contenido real (conservan las páginas de origen) y temas con
          tu estado y notas (Fase 7).
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex flex-wrap items-center gap-1.5">
          <select
            value={kind}
            onChange={(event) => setKind(event.target.value as SummaryKind)}
            className="rounded-md border bg-card px-2 py-1.5 text-sm"
            aria-label="Tipo de resumen"
          >
            {SUMMARY_KINDS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
          <input
            value={scope}
            onChange={(event) => setScope(event.target.value)}
            placeholder="Capítulo o sección (opcional)"
            className="min-w-0 flex-1 rounded-md border bg-card px-2.5 py-1.5 text-sm sm:max-w-xs"
            aria-label="Alcance del resumen"
          />
          <Button size="sm" onClick={() => void generate()} disabled={generating}>
            {generating ? <Loader2 className="h-4 w-4 animate-spin" /> : <WandSparkles className="h-4 w-4" />}
            Generar
          </Button>
        </div>
        {error && <p className="text-xs text-destructive">{error}</p>}

        {summaries.data && summaries.data.length > 0 && (
          <div className="space-y-1.5">
            {summaries.data.map((summary) => (
              <div key={summary.id} className="rounded-md border">
                <button
                  type="button"
                  onClick={() => setOpenSummary(openSummary === summary.id ? null : summary.id)}
                  className="flex w-full flex-wrap items-center gap-2 px-3 py-2 text-left text-sm hover:bg-accent/40"
                >
                  <Badge variant="secondary">
                    {SUMMARY_KINDS.find((option) => option.value === summary.kind)?.label ?? summary.kind}
                  </Badge>
                  <span className="text-xs text-muted-foreground">{summaryPages(summary)}</span>
                  {summary.scope && <span className="text-xs text-muted-foreground">· {summary.scope}</span>}
                  <span className="ml-auto text-[10px] text-muted-foreground">{summary.model ?? ""}</span>
                </button>
                {openSummary === summary.id && (
                  <p className="whitespace-pre-wrap border-t bg-background/40 px-3 py-2 text-sm">
                    {summary.content}
                  </p>
                )}
              </div>
            ))}
          </div>
        )}

        <div className="border-t pt-3">
          <p className="mb-2 text-xs font-semibold">Temas de este documento</p>
          <div className="space-y-1.5">
            {(topics.data ?? []).map((topic) => (
              <div key={topic.id} className="flex flex-wrap items-center gap-2 text-sm">
                <button
                  type="button"
                  onClick={() => void cycleStatus(topic.id, topic.status)}
                  className="flex min-w-0 flex-1 items-center gap-2 text-left"
                  title="Cambiar estado: pendiente → en curso → completado"
                >
                  <Badge
                    variant={
                      topic.status === "completed" ? "success" : topic.status === "in_progress" ? "secondary" : "muted"
                    }
                  >
                    {topic.status === "completed" ? "completado" : topic.status === "in_progress" ? "en curso" : "pendiente"}
                  </Badge>
                  <span className="min-w-0 flex-1 truncate">{topic.title}</span>
                </button>
              </div>
            ))}
            {topics.data?.length === 0 && (
              <p className="text-xs text-muted-foreground">Sin temas todavía; añade los que quieras seguir.</p>
            )}
          </div>
          <div className="mt-2 flex gap-1.5">
            <input
              value={newTopic}
              onChange={(event) => setNewTopic(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") void addTopic()
              }}
              placeholder="Nuevo tema (p. ej. «Cinemática»)"
              className="min-w-0 flex-1 rounded-md border bg-card px-2.5 py-1.5 text-sm"
              aria-label="Nuevo tema"
            />
            <Button size="sm" variant="outline" onClick={() => void addTopic()} disabled={topicBusy || !newTopic.trim()}>
              Añadir
            </Button>
          </div>
        </div>
      </CardContent>
    </Card>
  )
}
/** Galería multimodal del documento: miniaturas, OCR y análisis con visión (Fase 6, §12). */
function ImageGalleryPanel({ documentId }: { documentId: string }) {
  const images = useQuery({
    queryKey: ["document-images", documentId],
    queryFn: () => listDocumentImages(documentId),
  })
  const [selected, setSelected] = useState<ImageAssetItem | null>(null)
  const [question, setQuestion] = useState("")
  const [analysis, setAnalysis] = useState<{ text: string; saved: boolean } | null>(null)
  const [analyzing, setAnalyzing] = useState(false)
  const [error, setError] = useState<string | null>(null)

  if (images.isLoading) {
    return null
  }
  const items = images.data ?? []
  if (items.length === 0) {
    return null
  }

  const runAnalysis = async (asset: ImageAssetItem) => {
    setAnalyzing(true)
    setError(null)
    setAnalysis(null)
    try {
      const result = await analyzeImage(asset.id, question)
      setAnalysis({ text: result.answer, saved: result.saved_as_description })
    } catch (analyzeError) {
      setError(
        analyzeError instanceof Error
          ? analyzeError.message
          : "El análisis visual no está disponible ahora mismo."
      )
    } finally {
      setAnalyzing(false)
    }
  }

  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="flex items-center gap-2 text-base">
          <ImageIcon className="h-4 w-4" aria-hidden /> Imágenes{" "}
          <span className="text-muted-foreground">({items.length})</span>
        </CardTitle>
        <CardDescription>
          Originales conservados con su texto OCR y descripción del modelo de visión (Fase 6).
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-4">
          {items.map((asset) => (
            <button
              key={asset.id}
              type="button"
              onClick={() => {
                setSelected(asset)
                setAnalysis(null)
                setError(null)
              }}
              className={cn(
                "overflow-hidden rounded-md border text-left",
                selected?.id === asset.id ? "border-primary" : "hover:bg-accent/40"
              )}
            >
              <img
                src={imageThumbnailUrl(asset.id)}
                alt={asset.description ?? `Imagen${asset.page ? ` de la página ${asset.page}` : ""}`}
                loading="lazy"
                className="h-24 w-full bg-muted object-cover"
              />
              <span className="flex flex-wrap items-center gap-1 px-2 py-1.5 text-[10px] text-muted-foreground">
                {asset.page != null && <Badge variant="muted">p. {asset.page}</Badge>}
                {asset.ocr_text && <Badge variant="secondary">OCR</Badge>}
                {asset.description && <Badge variant="success">visión</Badge>}
              </span>
            </button>
          ))}
        </div>

        {selected && (
          <div className="space-y-3 rounded-md border p-3">
            <div className="grid gap-3 md:grid-cols-2">
              <a href={imageFileUrl(selected.id)} target="_blank" rel="noreferrer" className="block">
                <img
                  src={imageFileUrl(selected.id)}
                  alt={selected.description ?? "Imagen original"}
                  className="max-h-72 w-full rounded-md border bg-muted object-contain"
                />
              </a>
              <div className="space-y-2.5">
                <p className="text-xs text-muted-foreground">
                  <code className="font-mono">{selected.rel_path.split("/").slice(-1)[0]}</code> ·{" "}
                  {selected.width}×{selected.height}
                  {selected.location ? ` · ubicación ${selected.location}` : ""}
                </p>
                {selected.ocr_text && (
                  <div>
                    <p className="text-xs font-semibold">Texto OCR</p>
                    <p className="max-h-32 overflow-y-auto whitespace-pre-wrap rounded-md border bg-background/40 p-2 text-xs">
                      {selected.ocr_text}
                    </p>
                  </div>
                )}
                {selected.description && (
                  <div>
                    <p className="text-xs font-semibold">
                      Descripción ({selected.description_model ?? "visión"})
                    </p>
                    <p className="whitespace-pre-wrap rounded-md border bg-background/40 p-2 text-xs">
                      {selected.description}
                    </p>
                  </div>
                )}
                <div className="flex gap-1.5">
                  <input
                    value={question}
                    onChange={(event) => setQuestion(event.target.value)}
                    placeholder="¿Qué representa esta imagen?"
                    className="w-full rounded-md border bg-card px-2.5 py-1.5 text-sm outline-none focus:ring-1 focus:ring-ring"
                    aria-label="Pregunta para el modelo de visión"
                  />
                  <Button size="sm" onClick={() => void runAnalysis(selected)} disabled={analyzing}>
                    {analyzing ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <WandSparkles className="h-4 w-4" />
                    )}
                    Analizar
                  </Button>
                </div>
                {error && <p className="text-xs text-destructive">{error}</p>}
                {analysis && (
                  <div className="rounded-md border border-primary/40 bg-primary/5 p-2.5">
                    <p className="whitespace-pre-wrap text-sm">{analysis.text}</p>
                    {analysis.saved && (
                      <p className="mt-1 text-[10px] text-muted-foreground">
                        Guardada como descripción de la imagen.
                      </p>
                    )}
                  </div>
                )}
              </div>
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  )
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
    format: (formatFilter || undefined) as DocumentFormat | undefined,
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
                  <option value="image">Imagen</option>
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
                    {item.format === "image" ? (
                      <ImageIcon className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
                    ) : (
                      <FileText className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
                    )}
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

              <ImageGalleryPanel documentId={documentId} />

              <DocumentStudyPanel documentId={documentId} />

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
