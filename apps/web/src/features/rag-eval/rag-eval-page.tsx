import { useState } from "react"

import { useQuery, useQueryClient } from "@tanstack/react-query"

import { ClipboardCheck, FlaskConical, Loader2, Plus, Trash2 } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { createEvalCase, deleteEvalCase, listEvalCases, listEvalRuns, runRagEvaluation } from "@/lib/api"
import type { EvalResultItem, EvalRun } from "@/types/api"

/**
 * Evaluación del RAG (Fase 9, §22): casos con fuente esperada, recuperación
 * real y métricas estándar (hit@k, MRR, precisión de citas). Sirve para
 * comparar configuraciones; nunca embellece resultados.
 */
export function RagEvalPage() {
  const queryClient = useQueryClient()
  const cases = useQuery({ queryKey: ["eval-cases"], queryFn: () => listEvalCases() })
  const runs = useQuery({ queryKey: ["eval-runs"], queryFn: () => listEvalRuns() })

  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [lastRun, setLastRun] = useState<EvalRun | null>(null)
  const [topK, setTopK] = useState(5)
  const [useHybrid, setUseHybrid] = useState(false)
  const [creating, setCreating] = useState(false)
  const [question, setQuestion] = useState("")
  const [expectedTitle, setExpectedTitle] = useState("")
  const [expectedFragment, setExpectedFragment] = useState("")

  const run = async (action: () => Promise<string>) => {
    setBusy(true)
    setError(null)
    setMessage(null)
    try {
      setMessage(await action())
    } catch (pageError) {
      setError(pageError instanceof Error ? pageError.message : "La operación falló.")
    } finally {
      setBusy(false)
    }
  }

  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: ["eval-cases"] })
    await queryClient.invalidateQueries({ queryKey: ["eval-runs"] })
  }

  const caseList = cases.data ?? []

  return (
    <div className="space-y-6 animate-fade-in">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Evaluación del RAG</h1>
        <p className="mt-1 max-w-3xl text-sm text-muted-foreground">
          Conjunto de preguntas con su fuente esperada (§22): cada corrida recupera resultados reales
          y registra hit@k, MRR y precisión de citas, junto con la coincidencia del fragmento
          esperado. Útil para comparar configuraciones antes y después de un cambio.
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <label className="flex items-center gap-2 text-sm">
          top-k
          <select
            value={topK}
            onChange={(event) => setTopK(Number(event.target.value))}
            className="rounded-md border bg-card px-2 py-1.5 text-sm"
            aria-label="Top k de recuperación"
          >
            {[3, 5, 8, 10, 15].map((value) => (
              <option key={value} value={value}>{value}</option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={useHybrid} onChange={(event) => setUseHybrid(event.target.checked)} />
          Usar híbrida (requiere Ollama y Qdrant)
        </label>
        <Button
          size="sm"
          disabled={busy || caseList.length === 0}
          onClick={() =>
            void run(async () => {
              const finished = await runRagEvaluation(topK, useHybrid)
              setLastRun(finished)
              await refresh()
              return `Corrida completada: ${finished.hits}/${finished.total_cases} aciertos (hit@${finished.top_k}=${finished.hit_rate}).`
            })
          }
        >
          {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <FlaskConical className="h-3.5 w-3.5" />}
          Ejecutar evaluación
        </Button>
        {message && <span className="text-xs text-primary">{message}</span>}
        {error && <span className="text-xs text-destructive">{error}</span>}
      </div>

      {lastRun && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-base">Última corrida ({lastRun.created_at?.slice(0, 19).replace("T", " ") ?? "—"})</CardTitle>
            <CardDescription>
              {lastRun.hybrid_used ? "Búsqueda híbrida" : "Vía léxica (FTS5/BM25)"} · top-k {lastRun.top_k} · {lastRun.total_cases} casos
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <Metric label={`hit@${lastRun.top_k}`} value={lastRun.hit_rate} />
              <Metric label="MRR" value={lastRun.mrr} />
              <Metric label="Precisión de citas" value={lastRun.citation_precision} />
              <Metric
                label="Fragmento esperado"
                value={lastRun.fragment_match_rate ?? null}
                caption={lastRun.fragment_match_rate === null ? "sin fragmentos definidos" : undefined}
              />
            </div>
            {lastRun.warnings.length > 0 && (
              <ul className="space-y-1 text-xs text-muted-foreground">
                {lastRun.warnings.map((warning) => (
                  <li key={warning}>· {warning}</li>
                ))}
              </ul>
            )}
            <div className="overflow-x-auto">
              <table className="w-full min-w-[560px] text-sm">
                <thead>
                  <tr className="border-b text-left text-xs text-muted-foreground">
                    <th className="py-1.5 pr-3">Pregunta</th>
                    <th className="py-1.5 pr-3">Fuente esperada</th>
                    <th className="py-1.5 pr-3">Acierto</th>
                    <th className="py-1.5 pr-3">Rango</th>
                    <th className="py-1.5 pr-3">Precisión</th>
                    <th className="py-1.5">Recuperados</th>
                  </tr>
                </thead>
                <tbody>
                  {(lastRun.results as EvalResultItem[]).map((item) => (
                    <tr key={item.case_id} className="border-b last:border-0">
                      <td className="py-1.5 pr-3">{item.question}</td>
                      <td className="py-1.5 pr-3">{item.expected_document_title}</td>
                      <td className="py-1.5 pr-3">
                        {item.found ? (
                          <Badge variant="secondary">sí</Badge>
                        ) : (
                          <Badge variant="destructive">no</Badge>
                        )}
                      </td>
                      <td className="py-1.5 pr-3">{item.rank ?? "—"}</td>
                      <td className="py-1.5 pr-3">{item.citation_precision.toFixed(2)}</td>
                      <td className="py-1.5 text-xs text-muted-foreground">
                        {item.retrieved.map((hit) => hit.document_title).slice(0, 3).join(", ") || "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="flex items-center gap-2 text-base">
            <ClipboardCheck className="h-4 w-4" aria-hidden /> Casos de evaluación ({caseList.length})
          </CardTitle>
          <CardDescription>Pregunta, fuente esperada y fragmento esperado (§22).</CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {!creating && (
            <Button size="sm" variant="outline" onClick={() => setCreating(true)}>
              <Plus className="h-3.5 w-3.5" /> Añadir caso
            </Button>
          )}
          {creating && (
            <div className="space-y-2 rounded-md border p-3">
              <input
                value={question}
                onChange={(event) => setQuestion(event.target.value)}
                placeholder="Pregunta (como la escribirías en el chat)"
                className="w-full rounded-md border bg-card px-2.5 py-1.5 text-sm"
                aria-label="Pregunta del caso"
              />
              <input
                value={expectedTitle}
                onChange={(event) => setExpectedTitle(event.target.value)}
                placeholder="Título del documento que debería recuperarse"
                className="w-full rounded-md border bg-card px-2.5 py-1.5 text-sm"
                aria-label="Fuente esperada"
              />
              <textarea
                value={expectedFragment}
                onChange={(event) => setExpectedFragment(event.target.value)}
                placeholder="Fragmento esperado (opcional)"
                rows={2}
                className="w-full resize-none rounded-md border bg-card px-2.5 py-1.5 text-sm"
                aria-label="Fragmento esperado"
              />
              <div className="flex gap-2">
                <Button
                  size="sm"
                  disabled={busy || question.trim().length < 3 || !expectedTitle.trim()}
                  onClick={() =>
                    void run(async () => {
                      await createEvalCase({
                        question: question.trim(),
                        expected_document_title: expectedTitle.trim(),
                        expected_fragment: expectedFragment.trim() || undefined,
                      })
                      setQuestion("")
                      setExpectedTitle("")
                      setExpectedFragment("")
                      setCreating(false)
                      await refresh()
                      return "Caso añadido."
                    })
                  }
                >
                  Guardar caso
                </Button>
                <Button size="sm" variant="ghost" onClick={() => setCreating(false)}>Cancelar</Button>
              </div>
            </div>
          )}
          {caseList.length === 0 && !creating ? (
            <p className="text-sm text-muted-foreground">
              Aún no hay casos: añade preguntas basadas en tus documentos para poder evaluar.
            </p>
          ) : (
            <ul className="space-y-2">
              {caseList.map((item) => (
                <li key={item.id} className="flex items-start justify-between gap-3 rounded-md border px-3 py-2">
                  <div className="min-w-0">
                    <p className="truncate text-sm">{item.question}</p>
                    <p className="text-xs text-muted-foreground">
                      Esperado: {item.expected_document_title}
                      {item.expected_fragment ? ` · fragmento «${item.expected_fragment.slice(0, 40)}…»` : ""}
                    </p>
                  </div>
                  <Button
                    size="icon"
                    variant="ghost"
                    aria-label={`Eliminar caso ${item.question}`}
                    disabled={busy}
                    onClick={() =>
                      void run(async () => {
                        await deleteEvalCase(item.id)
                        await refresh()
                        return "Caso eliminado."
                      })
                    }
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      {(runs.data ?? []).length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-base">Historial de corridas</CardTitle>
            <CardDescription>Para comparar configuraciones (p. ej. antes y después de reindexar).</CardDescription>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            <table className="w-full min-w-[520px] text-sm">
              <thead>
                <tr className="border-b text-left text-xs text-muted-foreground">
                  <th className="py-1.5 pr-3">Fecha</th>
                  <th className="py-1.5 pr-3">Modo</th>
                  <th className="py-1.5 pr-3">top-k</th>
                  <th className="py-1.5 pr-3">Casos</th>
                  <th className="py-1.5 pr-3">hit@k</th>
                  <th className="py-1.5 pr-3">MRR</th>
                  <th className="py-1.5">Precisión</th>
                </tr>
              </thead>
              <tbody>
                {(runs.data ?? []).map((runEntry) => (
                  <tr key={runEntry.id} className="border-b last:border-0">
                    <td className="py-1.5 pr-3">{runEntry.created_at.slice(0, 19).replace("T", " ")}</td>
                    <td className="py-1.5 pr-3">{runEntry.hybrid_used ? "híbrida" : "léxica"}</td>
                    <td className="py-1.5 pr-3">{runEntry.top_k}</td>
                    <td className="py-1.5 pr-3">{runEntry.total_cases}</td>
                    <td className="py-1.5 pr-3">{runEntry.hit_rate.toFixed(2)}</td>
                    <td className="py-1.5 pr-3">{runEntry.mrr.toFixed(2)}</td>
                    <td className="py-1.5">{runEntry.citation_precision.toFixed(2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      )}
    </div>
  )
}

function Metric({ label, value, caption }: { label: string; value: number | null; caption?: string }) {
  return (
    <div className="rounded-md border px-3 py-2">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="text-lg font-semibold">{value === null ? "—" : value.toFixed(2)}</p>
      {caption && <p className="text-[10px] text-muted-foreground">{caption}</p>}
    </div>
  )
}
