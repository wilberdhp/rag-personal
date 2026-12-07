import { useCallback, useEffect, useState } from "react"

import { AlertTriangle, ArrowUpRight, FileText, Loader2, Search as SearchIcon } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { runSearch, searchHistory } from "@/lib/api"
import type { SearchHistoryItem, SearchResponse } from "@/types/api"

function scorePercent(score: number | null): number {
  if (score == null) return 0
  // los scores RRF no son porcentajes: se muestra una barra relativa suavizada
  return Math.min(100, Math.round((score / (score + 1)) * 100))
}

function HitCard({ hit }: { hit: SearchResponse["items"][number] }) {
  const location = [
    hit.chapter,
    hit.section !== hit.chapter ? hit.section : null,
    hit.page_start ? `p. ${hit.page_start}${hit.page_end && hit.page_end !== hit.page_start ? `–${hit.page_end}` : ""}` : null,
  ].filter(Boolean)

  return (
    <div className="rounded-lg border p-4">
      <div className="mb-1.5 flex flex-wrap items-center gap-2">
        <span className="flex items-center gap-1.5 text-sm font-medium">
          <FileText className="h-4 w-4 text-muted-foreground" aria-hidden />
          {hit.document_title}
        </span>
        <Badge variant="muted">{hit.content_type}</Badge>
        {hit.format && <Badge variant="secondary" className="uppercase">{hit.format}</Badge>}
        {hit.subject && <Badge variant="secondary">{hit.subject}</Badge>}
        <Badge variant="muted">{hit.sources.join(" + ")}</Badge>
        <span className="ml-auto text-xs text-muted-foreground">
          score {hit.score.toFixed(4)}
          {hit.score_semantic != null && ` · sem ${hit.score_semantic.toFixed(3)}`}
          {hit.score_lexical != null && ` · lex ${hit.score_lexical.toFixed(3)}`}
        </span>
      </div>
      {location.length > 0 && (
        <p className="mb-2 text-xs text-muted-foreground">{location.join(" · ")}</p>
      )}
      <div className="mb-2 h-1 w-full overflow-hidden rounded-full bg-muted">
        <div className="h-full rounded-full bg-primary/70" style={{ width: `${scorePercent(hit.score_semantic ?? hit.score)}%` }} />
      </div>
      <p className="line-clamp-4 whitespace-pre-wrap text-sm leading-relaxed text-foreground/80">
        {hit.content}
      </p>
    </div>
  )
}

export function SearchPage() {
  const [query, setQuery] = useState("")
  const [subject, setSubject] = useState("")
  const [format, setFormat] = useState("")
  const [results, setResults] = useState<SearchResponse | null>(null)
  const [history, setHistory] = useState<SearchHistoryItem[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const refreshHistory = useCallback(() => {
    searchHistory(10)
      .then(setHistory)
      .catch(() => setHistory([]))
  }, [])

  useEffect(() => {
    refreshHistory()
  }, [refreshHistory])

  const run = async (overrideQuery?: string) => {
    const effective = (overrideQuery ?? query).trim()
    if (!effective || busy) return
    setQuery(effective)
    setBusy(true)
    setError(null)
    try {
      const response = await runSearch({
        query: effective,
        subject: subject || undefined,
        format: (format || undefined) as "pdf" | "markdown" | undefined,
      })
      setResults(response)
      refreshHistory()
    } catch (searchError) {
      setError(searchError instanceof Error ? searchError.message : "Error inesperado en la búsqueda.")
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-6 animate-fade-in">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Búsqueda global</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Búsqueda híbrida sobre tu biblioteca: semántica (embeddings en Qdrant) + léxica (BM25 con
          SQLite FTS5), fusionadas con Reciprocal Rank Fusion y filtrables por metadatos.
        </p>
      </div>

      <Card>
        <CardContent className="p-4">
          <div className="flex flex-col gap-2 md:flex-row">
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              onKeyDown={(event) => event.key === "Enter" && void run()}
              placeholder="Busca en tu biblioteca… (Enter para buscar)"
              className="flex-1 rounded-md border bg-card px-3 py-2 text-sm outline-none focus:ring-1 focus:ring-ring"
              aria-label="Consulta de búsqueda"
            />
            <input
              value={subject}
              onChange={(event) => setSubject(event.target.value)}
              placeholder="Categoría"
              className="w-32 rounded-md border bg-card px-2.5 py-2 text-sm outline-none focus:ring-1 focus:ring-ring"
              aria-label="Filtrar por categoría"
            />
            <select
              value={format}
              onChange={(event) => setFormat(event.target.value)}
              className="rounded-md border bg-card px-2 py-2 text-sm"
              aria-label="Filtrar por formato"
            >
              <option value="">Formato</option>
              <option value="pdf">PDF</option>
              <option value="markdown">Markdown</option>
            </select>
            <Button onClick={() => void run()} disabled={busy || !query.trim()}>
              {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <SearchIcon className="h-4 w-4" />}
              Buscar
            </Button>
          </div>
        </CardContent>
      </Card>

      {error && (
        <p className="flex items-start gap-2 rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden /> {error}
        </p>
      )}

      {results && (
        <Card>
          <CardHeader className="pb-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <CardTitle className="text-base">
                Resultados para «{results.query}» ·{" "}
                <span className="text-muted-foreground">{results.total}</span>
              </CardTitle>
              <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
                <Badge variant="muted">{results.mode_used}</Badge>
                <span>{results.took_ms.toFixed(0)} ms</span>
              </div>
            </div>
            {results.warnings.length > 0 && (
              <CardDescription className="flex flex-col gap-1 pt-1 text-warning">
                {results.warnings.map((warning) => (
                  <span key={warning}>{warning}</span>
                ))}
              </CardDescription>
            )}
          </CardHeader>
          <CardContent className="space-y-3">
            {results.items.length === 0 ? (
              <p className="py-6 text-center text-sm text-muted-foreground">
                Sin resultados. Importa e indexa documentos con contenido relacionado, o prueba otros
                términos.
              </p>
            ) : (
              results.items.map((hit) => <HitCard key={hit.chunk_id} hit={hit} />)
            )}
          </CardContent>
        </Card>
      )}

      {history.length > 0 && (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base">Búsquedas recientes</CardTitle>
            <CardDescription>Historial persistente (últimas {history.length}).</CardDescription>
          </CardHeader>
          <CardContent className="space-y-1.5">
            {history.map((entry) => (
              <button
                key={entry.id}
                type="button"
                onClick={() => void run(entry.query)}
                className="flex w-full items-center gap-2 rounded-md border px-2.5 py-1.5 text-left text-sm hover:bg-accent/60"
              >
                <ArrowUpRight className="h-3.5 w-3.5 shrink-0 text-muted-foreground" aria-hidden />
                <span className="min-w-0 flex-1 truncate">{entry.query}</span>
                <Badge variant="muted">{entry.results_count}</Badge>
                <span className="hidden text-xs text-muted-foreground sm:inline">
                  {new Date(entry.created_at).toLocaleString("es-ES", { dateStyle: "short", timeStyle: "short" })}
                </span>
              </button>
            ))}
          </CardContent>
        </Card>
      )}
    </div>
  )
}
