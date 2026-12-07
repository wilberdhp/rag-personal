import { useQuery, useQueryClient } from "@tanstack/react-query"
import {
  AlarmClock,
  AlertTriangle,
  BadgeCheck,
  BarChart3,
  BookOpen,
  CalendarDays,
  ClipboardCheck,
  Eye,
  Layers,
  Loader2,
  Percent,
  RefreshCw,
  RotateCcw,
  Route,
  Trophy,
} from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { getStudyStats } from "@/lib/api"

interface Metric {
  icon: typeof Layers
  label: string
  value: string
  hint?: string
  alert?: boolean
}

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback
}

/**
 * Estadísticas de estudio (Fase 7, §13.G): solo actividad real registrada en
 * SQLite. Si no hay actividad se lo dice claramente; nunca se muestran
 * números estimados ni relleno.
 */
export function StatsPage() {
  const queryClient = useQueryClient()
  const stats = useQuery({
    queryKey: ["study-stats"],
    queryFn: getStudyStats,
  })

  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: ["study-stats"] })
  }

  const data = stats.data
  const metrics: Metric[] = data
    ? [
        { icon: Layers, label: "Flashcards totales", value: String(data.flashcards_total) },
        {
          icon: AlarmClock,
          label: "Vencidas ahora",
          value: String(data.flashcards_due),
          alert: data.flashcards_due > 0,
        },
        {
          icon: Trophy,
          label: "Dominadas",
          value: String(data.flashcards_mastered),
          hint: "≥3 repeticiones e intervalo ≥21 días",
        },
        { icon: RotateCcw, label: "Repases totales", value: String(data.reviews_total) },
        { icon: CalendarDays, label: "Repases últimos 7 días", value: String(data.reviews_last_7_days) },
        { icon: ClipboardCheck, label: "Evaluaciones", value: String(data.quizzes_total) },
        { icon: BadgeCheck, label: "Intentos con nota", value: String(data.attempts_graded) },
        {
          icon: Percent,
          label: "Nota media",
          value: data.average_score !== null ? `${data.average_score}%` : "—",
          hint: "media de los intentos calificados",
        },
        {
          icon: Eye,
          label: "Intentos pendientes de revisión manual",
          value: String(data.attempts_needing_review),
          alert: data.attempts_needing_review > 0,
        },
        {
          icon: BookOpen,
          label: "Temas completados",
          value: `${data.topics_completed} de ${data.topics_total}`,
        },
        {
          icon: Route,
          label: "Rutas completadas",
          value: `${data.plans_completed} de ${data.plans_total}`,
        },
      ]
    : []

  return (
    <div className="space-y-6 animate-fade-in">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Estadísticas</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Actividad real registrada en SQLite: solo se muestran datos medidos, nunca estimados
            (§13.G).
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={() => void refresh()} disabled={stats.isFetching}>
          {stats.isFetching ? (
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
          ) : (
            <RefreshCw className="h-4 w-4" aria-hidden />
          )}
          Actualizar
        </Button>
      </div>

      {stats.isLoading && (
        <p className="flex items-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> Cargando estadísticas…
        </p>
      )}

      {stats.isError && (
        <Card>
          <CardContent className="pt-4 text-sm text-destructive">
            {errorMessage(stats.error, "No se pudieron cargar las estadísticas.")}
          </CardContent>
        </Card>
      )}

      {data && data.empty && (
        <Card>
          <CardContent className="py-10 text-center">
            <BarChart3 className="mx-auto h-8 w-8 text-muted-foreground/50" aria-hidden />
            <p className="mx-auto mt-3 max-w-md text-sm text-muted-foreground">
              Aún no hay actividad registrada: repasa tarjetas, haz una evaluación o marca temas
              como completados.
            </p>
          </CardContent>
        </Card>
      )}

      {data && !data.empty && (
        <>
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
            {metrics.map((metric) => (
              <Card key={metric.label}>
                <CardContent className="p-4">
                  <div className="flex items-center gap-2">
                    <metric.icon
                      className={`h-4 w-4 ${metric.alert ? "text-warning" : "text-muted-foreground"}`}
                      aria-hidden
                    />
                    <p className="text-xs text-muted-foreground">{metric.label}</p>
                  </div>
                  <p className="mt-2 text-2xl font-semibold">{metric.value}</p>
                  {metric.hint && (
                    <p className="mt-1 text-xs text-muted-foreground">{metric.hint}</p>
                  )}
                </CardContent>
              </Card>
            ))}
          </div>

          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="flex items-center gap-2 text-base">
                <AlertTriangle className="h-4 w-4" aria-hidden /> Errores frecuentes por tema
              </CardTitle>
              <CardDescription>
                Temas donde fallas más, calculado desde tus intentos reales de evaluación.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {data.frequent_errors.length === 0 ? (
                <p className="text-sm text-muted-foreground">Sin errores registrados todavía.</p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="border-b text-left text-xs text-muted-foreground">
                        <th scope="col" className="py-2 pr-4 font-medium">
                          Tema
                        </th>
                        <th scope="col" className="py-2 text-right font-medium">
                          Fallos
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.frequent_errors.map((entry) => (
                        <tr key={entry.topic} className="border-b last:border-b-0">
                          <td className="py-2 pr-4">{entry.topic}</td>
                          <td className="py-2 text-right">
                            <Badge variant="destructive">{entry.errors}</Badge>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </CardContent>
          </Card>
        </>
      )}
    </div>
  )
}
