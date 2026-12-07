import { useState } from "react"

import { useQuery, useQueryClient } from "@tanstack/react-query"
import { Loader2, Route, Sparkles } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { createPlan, generatePlan, listPlans, patchTopic, setPlanStatus } from "@/lib/api"
import { cn } from "@/lib/utils"
import type { StudyPlan, StudyPlanTopic } from "@/types/api"

/** Ciclo de estado de cada tema: pendiente → en curso → completada → pendiente. */
const STATUS_CYCLE: Record<StudyPlanTopic["status"], StudyPlanTopic["status"]> = {
  pending: "in_progress",
  in_progress: "completed",
  completed: "pending",
}

const NEXT_ACTION: Record<StudyPlanTopic["status"], string> = {
  pending: "Iniciar",
  in_progress: "Completar",
  completed: "Volver a pendiente",
}

const STATUS_BADGE: Record<
  StudyPlanTopic["status"],
  { label: string; variant: "muted" | "secondary" | "success" }
> = {
  pending: { label: "pendiente", variant: "muted" },
  in_progress: { label: "en curso", variant: "secondary" },
  completed: { label: "completada", variant: "success" },
}

const INPUT_CLASS =
  "w-full rounded-md border bg-card px-3 py-2 text-sm outline-none focus:ring-1 focus:ring-ring"

function PlanCard({
  plan,
  busy,
  onCycleTopic,
  onChangeStatus,
}: {
  plan: StudyPlan
  busy: boolean
  onCycleTopic: (topic: StudyPlanTopic) => void
  onChangeStatus: (status: "active" | "completed") => void
}) {
  const sortedTopics = [...plan.topics].sort((a, b) => a.position - b.position)

  return (
    <Card className="flex flex-col">
      <CardHeader className="pb-3">
        <CardTitle className="flex flex-wrap items-center gap-2 text-base">
          <Route className="h-4 w-4 text-muted-foreground" aria-hidden />
          {plan.title}
          <Badge variant={plan.status === "active" ? "secondary" : "success"}>
            {plan.status === "active" ? "activa" : "completada"}
          </Badge>
        </CardTitle>
        {plan.model && (
          <CardDescription className="text-xs">generada con {plan.model}</CardDescription>
        )}
      </CardHeader>
      <CardContent className="flex-1 space-y-3">
        {plan.goal && (
          <p className="text-sm leading-relaxed">
            <span className="font-medium text-foreground">Objetivo:</span>{" "}
            <span className="text-muted-foreground">{plan.goal}</span>
          </p>
        )}
        {plan.prerequisites && (
          <p className="text-sm leading-relaxed">
            <span className="font-medium text-foreground">Conocimientos previos:</span>{" "}
            <span className="text-muted-foreground">{plan.prerequisites}</span>
          </p>
        )}

        <div>
          <div className="mb-1 flex items-center justify-between text-xs text-muted-foreground">
            <span>Progreso</span>
            <span>{plan.progress_percent}%</span>
          </div>
          <div className="h-2 w-full rounded bg-muted">
            <div
              className="h-full rounded bg-primary transition-all"
              style={{ width: `${plan.progress_percent}%` }}
            />
          </div>
        </div>

        {plan.resources.length > 0 && (
          <div>
            <p className="text-sm font-medium">Recursos</p>
            <ul className="mt-1 space-y-1 text-sm text-muted-foreground">
              {plan.resources.map((resource, index) => (
                <li key={`${plan.id}-resource-${index}`}>
                  {[resource.document_title, resource.note].filter(Boolean).join(" — ") || "Recurso"}
                </li>
              ))}
            </ul>
          </div>
        )}

        <div>
          <p className="text-sm font-medium">Temas</p>
          <div className="mt-2 space-y-2">
            {sortedTopics.map((topic) => {
              const badge = STATUS_BADGE[topic.status]
              return (
                <div
                  key={topic.id}
                  className="flex flex-wrap items-center gap-2 rounded-md border p-2 text-sm"
                >
                  <Badge variant={badge.variant}>{badge.label}</Badge>
                  <span className="min-w-0 flex-1 leading-relaxed">{topic.title}</span>
                  <Button variant="outline" size="sm" disabled={busy} onClick={() => onCycleTopic(topic)}>
                    {NEXT_ACTION[topic.status]}
                  </Button>
                </div>
              )
            })}
            {plan.topics.length === 0 && (
              <p className="text-sm text-muted-foreground">Esta ruta aún no tiene temas.</p>
            )}
          </div>
        </div>

        <div className="flex flex-wrap gap-2">
          {plan.status === "active" ? (
            <Button variant="outline" size="sm" disabled={busy} onClick={() => onChangeStatus("completed")}>
              Marcar ruta completada
            </Button>
          ) : (
            <Button variant="outline" size="sm" disabled={busy} onClick={() => onChangeStatus("active")}>
              Reabrir
            </Button>
          )}
        </div>
      </CardContent>
    </Card>
  )
}

/**
 * Rutas de aprendizaje (Fase 7, §13.F): planes con objetivo, conocimientos
 * previos, recursos y temas ordenados; el progreso se calcula sobre el estado
 * real de cada tema. Las rutas creadas con IA indican el modelo usado.
 */
export function LearningPathsPage() {
  const queryClient = useQueryClient()
  const plansQuery = useQuery({ queryKey: ["study-plans"], queryFn: () => listPlans() })
  const plans = plansQuery.data ?? []

  const [tab, setTab] = useState<"manual" | "ia">("manual")
  const [title, setTitle] = useState("")
  const [goal, setGoal] = useState("")
  const [prerequisites, setPrerequisites] = useState("")
  const [topicsText, setTopicsText] = useState("")
  const [iaGoal, setIaGoal] = useState("")
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState<string | null>(null)
  const [pendingKey, setPendingKey] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  const createManual = async () => {
    const topics = topicsText
      .split("\n")
      .map((line) => line.trim())
      .filter(Boolean)
    if (!title.trim()) {
      setCreateError("Escribe un título para la ruta.")
      return
    }
    if (topics.length === 0) {
      setCreateError("Añade al menos un tema, uno por línea.")
      return
    }
    setCreateError(null)
    setCreating(true)
    try {
      await createPlan({
        title: title.trim(),
        goal: goal.trim() || undefined,
        prerequisites: prerequisites.trim() || undefined,
        topics,
      })
      setTitle("")
      setGoal("")
      setPrerequisites("")
      setTopicsText("")
      await queryClient.invalidateQueries({ queryKey: ["study-plans"] })
    } catch (error) {
      setCreateError(error instanceof Error ? error.message : "No se pudo crear la ruta.")
    } finally {
      setCreating(false)
    }
  }

  const generateWithIa = async () => {
    if (!iaGoal.trim()) {
      setCreateError("Describe tu objetivo de aprendizaje.")
      return
    }
    setCreateError(null)
    setCreating(true)
    try {
      await generatePlan(iaGoal.trim())
      setIaGoal("")
      await queryClient.invalidateQueries({ queryKey: ["study-plans"] })
    } catch (error) {
      // error honesto: el backend responde 503 con mensaje claro si Ollama no está
      setCreateError(error instanceof Error ? error.message : "No se pudo generar la ruta con IA.")
    } finally {
      setCreating(false)
    }
  }

  const cycleTopic = async (plan: StudyPlan, topic: StudyPlanTopic) => {
    setPendingKey(`${plan.id}:${topic.id}`)
    setActionError(null)
    try {
      await patchTopic(topic.id, { status: STATUS_CYCLE[topic.status] })
      await queryClient.invalidateQueries({ queryKey: ["study-plans"] })
      await queryClient.invalidateQueries({ queryKey: ["study-stats"] })
    } catch (error) {
      setActionError(error instanceof Error ? error.message : "No se pudo actualizar el tema.")
    } finally {
      setPendingKey(null)
    }
  }

  const changePlanStatus = async (plan: StudyPlan, status: "active" | "completed") => {
    setPendingKey(`plan:${plan.id}`)
    setActionError(null)
    try {
      await setPlanStatus(plan.id, status)
      await queryClient.invalidateQueries({ queryKey: ["study-plans"] })
      await queryClient.invalidateQueries({ queryKey: ["study-stats"] })
    } catch (error) {
      setActionError(error instanceof Error ? error.message : "No se pudo actualizar el estado de la ruta.")
    } finally {
      setPendingKey(null)
    }
  }

  return (
    <div className="space-y-6 animate-fade-in">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Rutas de aprendizaje</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Planes de estudio con objetivo, conocimientos previos y temas ordenados; el progreso se
          calcula sobre el estado real de cada tema (§13.F).
        </p>
      </div>

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">Nueva ruta</CardTitle>
          <CardDescription>
            Crea la ruta a mano o pide a la IA que la planifique a partir de tu objetivo.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex flex-wrap gap-1.5">
            {(["manual", "ia"] as const).map((option) => (
              <button
                key={option}
                type="button"
                onClick={() => {
                  setTab(option)
                  setCreateError(null)
                }}
                className={cn(
                  "rounded-full border px-3 py-1 text-xs",
                  tab === option
                    ? "border-primary bg-primary/10 text-primary"
                    : "text-muted-foreground hover:bg-accent/40"
                )}
              >
                {option === "manual" ? "Manual" : "Con IA"}
              </button>
            ))}
          </div>

          {tab === "manual" ? (
            <div className="space-y-3">
              <div className="space-y-1.5">
                <label htmlFor="plan-title" className="text-xs text-muted-foreground">
                  Título
                </label>
                <input
                  id="plan-title"
                  value={title}
                  onChange={(event) => setTitle(event.target.value)}
                  placeholder="Ej.: Dominar álgebra lineal"
                  className={INPUT_CLASS}
                />
              </div>
              <div className="space-y-1.5">
                <label htmlFor="plan-goal" className="text-xs text-muted-foreground">
                  Objetivo
                </label>
                <textarea
                  id="plan-goal"
                  rows={2}
                  value={goal}
                  onChange={(event) => setGoal(event.target.value)}
                  placeholder="Ej.: aprobar el examen final de diciembre"
                  className="w-full resize-none rounded-md border bg-card px-3 py-2 text-sm outline-none focus:ring-1 focus:ring-ring"
                />
              </div>
              <div className="space-y-1.5">
                <label htmlFor="plan-prerequisites" className="text-xs text-muted-foreground">
                  Conocimientos previos
                </label>
                <textarea
                  id="plan-prerequisites"
                  rows={2}
                  value={prerequisites}
                  onChange={(event) => setPrerequisites(event.target.value)}
                  placeholder="Ej.: manejo básico de matrices y vectores"
                  className="w-full resize-none rounded-md border bg-card px-3 py-2 text-sm outline-none focus:ring-1 focus:ring-ring"
                />
              </div>
              <div className="space-y-1.5">
                <label htmlFor="plan-topics" className="text-xs text-muted-foreground">
                  Temas (uno por línea, en el orden de estudio)
                </label>
                <textarea
                  id="plan-topics"
                  rows={4}
                  value={topicsText}
                  onChange={(event) => setTopicsText(event.target.value)}
                  placeholder={"Vectores y matrices\nTransformaciones lineales\nAutovalores y autovectores"}
                  className="w-full resize-none rounded-md border bg-card px-3 py-2 text-sm outline-none focus:ring-1 focus:ring-ring"
                />
              </div>
              <Button onClick={() => void createManual()} disabled={creating}>
                {creating && <Loader2 className="h-4 w-4 animate-spin" />}
                Crear ruta
              </Button>
            </div>
          ) : (
            <div className="space-y-3">
              <div className="space-y-1.5">
                <label htmlFor="plan-ia-goal" className="text-xs text-muted-foreground">
                  Objetivo de aprendizaje
                </label>
                <input
                  id="plan-ia-goal"
                  value={iaGoal}
                  onChange={(event) => setIaGoal(event.target.value)}
                  placeholder="Ej.: aprender los fundamentos de estadística en tres semanas"
                  className={INPUT_CLASS}
                />
              </div>
              <p className="text-xs text-muted-foreground">
                La IA ordena los temas y propone conocimientos previos usando tus documentos; si el
                modelo local no está disponible verás el error y podrás crear la ruta manualmente.
              </p>
              <Button onClick={() => void generateWithIa()} disabled={creating}>
                {creating ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
                Generar con IA
              </Button>
            </div>
          )}

          {createError && <p className="text-xs text-destructive">{createError}</p>}
        </CardContent>
      </Card>

      <div className="space-y-3">
        <h2 className="text-sm font-medium text-muted-foreground">Tus rutas</h2>
        {plansQuery.isError && <p className="text-sm text-destructive">{plansQuery.error.message}</p>}
        {plansQuery.isLoading && <p className="text-sm text-muted-foreground">Cargando rutas…</p>}
        {!plansQuery.isLoading && !plansQuery.isError && plans.length === 0 && (
          <Card>
            <CardContent className="pt-4 text-sm text-muted-foreground">
              Aún no hay rutas de aprendizaje: crea la primera arriba, a mano o con IA.
            </CardContent>
          </Card>
        )}
        <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-2">
          {plans.map((plan) => (
            <PlanCard
              key={plan.id}
              plan={plan}
              busy={pendingKey !== null}
              onCycleTopic={(topic) => void cycleTopic(plan, topic)}
              onChangeStatus={(status) => void changePlanStatus(plan, status)}
            />
          ))}
        </div>
        {actionError && <p className="text-xs text-destructive">{actionError}</p>}
      </div>
    </div>
  )
}
