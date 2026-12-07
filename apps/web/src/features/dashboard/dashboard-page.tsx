import {
  Activity,
  BarChart3,
  BookOpen,
  BrainCircuit,
  CircleAlert,
  Database,
  FileText,
  Layers,
  MessagesSquare,
  RefreshCw,
  Server,
  Waypoints,
} from "lucide-react"

import { useQueryClient } from "@tanstack/react-query"

import { EmptyState } from "@/components/empty-state"
import { ModelStatusRow } from "@/components/model-status"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { StatusCard } from "@/features/dashboard/components/status-card"
import { useSystemStatus } from "@/hooks/use-system"
import { cn } from "@/lib/utils"
import type { CountsStatus, SystemStatus } from "@/types/api"

function basename(path: string): string {
  return path.split(/[\\/]/).filter(Boolean).pop() ?? path
}

function StatCard({
  icon: Icon,
  label,
  value,
  hint,
}: {
  icon: typeof FileText
  label: string
  value: number
  hint?: string
}) {
  return (
    <Card>
      <CardContent className="p-5">
        <div className="flex items-center gap-2 text-muted-foreground">
          <Icon className="h-4 w-4" aria-hidden />
          <h3 className="text-sm font-medium">{label}</h3>
        </div>
        <p className="mt-2 text-2xl font-semibold tracking-tight">{value.toLocaleString("es-ES")}</p>
        {hint && <p className="mt-1 text-xs text-muted-foreground">{hint}</p>}
      </CardContent>
    </Card>
  )
}

function LibraryStats({ counts }: { counts: CountsStatus }) {
  return (
    <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
      <StatCard icon={FileText} label="Documentos" value={counts.documents} hint="importados a la biblioteca" />
      <StatCard icon={Layers} label="Fragmentos" value={counts.chunks} hint="listos para el RAG de la Fase 3" />
      <StatCard icon={BookOpen} label="Páginas procesadas" value={counts.pages} hint="de documentos procesados" />
      <StatCard icon={Activity} label="Trabajos activos" value={counts.active_jobs} hint="en cola o en proceso" />
    </div>
  )
}

function DashboardSkeleton() {
  return (
    <div className="space-y-4" aria-hidden>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="h-[132px] animate-pulse rounded-lg border bg-muted/40" />
        ))}
      </div>
      <div className="h-[240px] animate-pulse rounded-lg border bg-muted/40" />
    </div>
  )
}

function ServiceCards({ data }: { data: SystemStatus }) {
  const ollamaUp = data.ollama.reachable
  const qdrantUp = data.qdrant.reachable

  return (
    <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
      <StatusCard
        icon={Activity}
        title="Sistema"
        state={data.status === "ok" ? "up" : "warn"}
        primary={data.status === "ok" ? "Todos los servicios operativos" : "Servicios degradados"}
        secondary={
          data.status === "ok"
            ? "Aplicación, base de datos, Ollama y Qdrant en línea."
            : "Algunos servicios locales no responden; revisa las tarjetas."
        }
        footer={`v${data.app_version} · entorno ${data.environment}`}
      />
      <StatusCard
        icon={BrainCircuit}
        title="Ollama"
        state={ollamaUp ? "up" : "down"}
        latencyMs={data.ollama.latency_ms}
        primary={
          ollamaUp
            ? `v${data.ollama.version ?? "?"} · ${data.ollama.models_count ?? 0} modelos instalados`
            : "Motor de inferencia local no accesible"
        }
        secondary={ollamaUp ? "Generación, embeddings y visión (Fases 3-6)." : data.ollama.detail}
        footer={data.ollama.url.replace(/^https?:\/\//, "")}
      />
      <StatusCard
        icon={Server}
        title="Qdrant"
        state={qdrantUp ? "up" : "down"}
        latencyMs={data.qdrant.latency_ms}
        primary={
          qdrantUp
            ? `v${data.qdrant.version ?? "?"} · base vectorial lista`
            : "Base vectorial no accesible"
        }
        secondary={
          qdrantUp
            ? "Colección knowledge_chunks en la Fase 3."
            : "Arranca el contenedor: docker compose -f infrastructure/compose.yaml up -d"
        }
        footer={data.qdrant.url.replace(/^https?:\/\//, "")}
      />
      <StatusCard
        icon={Database}
        title="Base de datos"
        state={data.database.ok ? "up" : "down"}
        latencyMs={data.database.latency_ms}
        primary={data.database.ok ? `SQLite — ${basename(data.database.path)}` : "Error de base de datos"}
        secondary={
          data.database.ok
            ? "Fuente de verdad de los metadatos y del progreso de estudio."
            : data.database.detail
        }
        footer={data.database.path}
      />
    </div>
  )
}

function ModelsCard({ data }: { data: SystemStatus }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Modelos de IA</CardTitle>
        <CardDescription>
          Configurados en <code className="font-mono text-xs">services/api/.env</code>; la selección
          desde la interfaz llega en la Fase 4. Sin nombres fijados en el código.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <ModelStatusRow label="Chat (generación)" model={data.models.chat} />
        <ModelStatusRow label="Chat avanzado (opcional)" model={data.models.advanced_chat} />
        <ModelStatusRow label="Embeddings (RAG)" model={data.models.embedding} />
        <ModelStatusRow label="Visión (multimodal)" model={data.models.vision} />
        <p className="mt-3 text-xs text-muted-foreground">
          {data.ollama.reachable
            ? `${data.models.available.length} modelos disponibles en Ollama.`
            : "Con Ollama detenido no se puede comprobar qué modelos están instalados."}
        </p>
      </CardContent>
    </Card>
  )
}

/** Dashboard (Fase 1): estado real del sistema y estados vacíos honestos. */
export function DashboardPage() {
  const status = useSystemStatus()
  const queryClient = useQueryClient()

  return (
    <div className="space-y-6 animate-fade-in">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Dashboard</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Estado de la plataforma local: servicios, modelos y actividad de estudio.
          </p>
        </div>
        <Button
          variant="outline"
          size="sm"
          onClick={() => queryClient.invalidateQueries()}
          disabled={status.isFetching}
        >
          <RefreshCw className={cn("h-4 w-4", status.isFetching && "animate-spin")} />
          Actualizar
        </Button>
      </div>

      {status.isError ? (
        <Card className="border-destructive/40">
          <CardContent className="flex flex-col gap-3 p-6">
            <p className="flex items-center gap-2 text-sm font-medium text-destructive">
              <CircleAlert className="h-4 w-4" />
              No se pudo contactar con la API local
            </p>
            <p className="text-sm leading-relaxed text-muted-foreground">
              Arranca el backend desde la raíz del proyecto con{" "}
              <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-xs">npm run dev:api</code>{" "}
              (o <code className="font-mono text-xs">uvicorn app.main:app</code> desde{" "}
              <code className="rounded bg-muted px-1 py-0.5 font-mono text-xs">services/api</code>) y
              vuelve a intentarlo.
            </p>
            <div>
              <Button size="sm" variant="outline" onClick={() => status.refetch()}>
                Reintentar
              </Button>
            </div>
          </CardContent>
        </Card>
      ) : status.data ? (
        <>
          <ServiceCards data={status.data} />
          <LibraryStats counts={status.data.counts} />
          <ModelsCard data={status.data} />

          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
            <EmptyState
              icon={MessagesSquare}
              title="Últimas conversaciones"
              description="El historial del chat con tu conocimiento aparecerá cuando el motor RAG esté activo."
              phase={4}
            />
            <EmptyState
              icon={Layers}
              title="Próximos repasos"
              description="Las flashcards con repetición espaciada (FSRS) llegan con la plataforma de estudio."
              phase={7}
            />
            <EmptyState
              icon={BarChart3}
              title="Progreso de aprendizaje"
              description="Las estadísticas se calcularán a partir de la actividad real registrada, nunca inventadas."
              phase={7}
            />
            <EmptyState
              icon={Waypoints}
              title="Mapa de conocimientos"
              description="El grafo de notas, conceptos y asignaturas se construirá sobre la wiki Obsidian."
              phase={8}
            />
          </div>
        </>
      ) : (
        <DashboardSkeleton />
      )}
    </div>
  )
}
