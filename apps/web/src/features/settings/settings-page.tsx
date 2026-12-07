import type { ReactNode } from "react"

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { ModelStatusRow } from "@/components/model-status"
import { Badge } from "@/components/ui/badge"
import { useSystemModels, useSystemStatus } from "@/hooks/use-system"
import type { InstalledModel } from "@/types/api"

function InfoRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 border-t py-2.5 first:border-t-0">
      <span className="shrink-0 text-sm text-muted-foreground">{label}</span>
      <span className="min-w-0 max-w-full truncate">{children}</span>
    </div>
  )
}

function ShortCode({ value }: { value: string }) {
  return (
    <code className="max-w-[22rem] truncate rounded bg-muted px-1.5 py-0.5 font-mono text-xs" title={value}>
      {value}
    </code>
  )
}

function InstalledModelsTable({ models }: { models: InstalledModel[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[540px] text-sm">
        <thead>
          <tr className="text-left text-xs text-muted-foreground">
            <th className="py-2 pr-4 font-medium">Modelo</th>
            <th className="py-2 pr-4 font-medium">Parámetros</th>
            <th className="py-2 pr-4 font-medium">Cuantización</th>
            <th className="py-2 pr-4 font-medium">Tamaño</th>
            <th className="py-2 font-medium">Modificado</th>
          </tr>
        </thead>
        <tbody>
          {models.map((model) => (
            <tr key={model.name} className="border-t">
              <td className="py-2 pr-4 font-mono text-xs">{model.name}</td>
              <td className="py-2 pr-4 text-muted-foreground">{model.parameter_size ?? "—"}</td>
              <td className="py-2 pr-4 text-muted-foreground">{model.quantization_level ?? "—"}</td>
              <td className="py-2 pr-4 text-muted-foreground">
                {model.size_mb != null ? `${model.size_mb.toLocaleString("es-ES")} MB` : "—"}
              </td>
              <td className="py-2 text-muted-foreground">
                {model.modified_at
                  ? new Date(model.modified_at).toLocaleString("es-ES", {
                      dateStyle: "short",
                      timeStyle: "short",
                    })
                  : "—"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** Configuración (Fase 1): vista real y de solo lectura de la configuración activa. */
export function SettingsPage() {
  const status = useSystemStatus()
  const models = useSystemModels()

  return (
    <div className="space-y-6 animate-fade-in">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Configuración</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Valores activos leídos directamente del backend. La edición desde la interfaz llega en la
          Fase 4; de momento se gestionan en{" "}
          <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-xs">services/api/.env</code>{" "}
          (plantilla en <code className="font-mono text-xs">.env.example</code>).
        </p>
      </div>

      {status.isError && (
        <Card className="border-destructive/40">
          <CardContent className="p-6 text-sm text-muted-foreground">
            No hay conexión con la API local, por lo que no se puede mostrar la configuración
            activa. Arranca el backend con <code className="font-mono text-xs">npm run dev:api</code>.
          </CardContent>
        </Card>
      )}

      {status.data && (
        <div className="grid gap-4 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Servicios locales</CardTitle>
              <CardDescription>Todos enlazados a localhost; nada expuesto a Internet.</CardDescription>
            </CardHeader>
            <CardContent>
              <InfoRow label="Ollama">
                <span className="flex items-center gap-2">
                  <ShortCode value={status.data.ollama.url} />
                  <Badge variant={status.data.ollama.reachable ? "success" : "destructive"}>
                    {status.data.ollama.reachable ? "conectado" : "sin conexión"}
                  </Badge>
                </span>
              </InfoRow>
              <InfoRow label="Qdrant">
                <span className="flex items-center gap-2">
                  <ShortCode value={status.data.qdrant.url} />
                  <Badge variant={status.data.qdrant.reachable ? "success" : "destructive"}>
                    {status.data.qdrant.reachable ? "conectado" : "sin conexión"}
                  </Badge>
                </span>
              </InfoRow>
              <InfoRow label="Entorno">
                <Badge variant="secondary">{status.data.environment}</Badge>
              </InfoRow>
              <InfoRow label="Versión de la app">
                <span className="font-mono text-xs">{status.data.app_version}</span>
              </InfoRow>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Almacenamiento</CardTitle>
              <CardDescription>
                Directorios configurables fuera del repositorio vía{" "}
                <code className="font-mono text-xs">PKAI_DATA_DIR</code>.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <InfoRow label="Directorio de datos">
                <ShortCode value={status.data.data_dir} />
              </InfoRow>
              <InfoRow label="Base de datos SQLite">
                <ShortCode value={status.data.database.path} />
              </InfoRow>
              <InfoRow label="Estado de la base de datos">
                <Badge variant={status.data.database.ok ? "success" : "destructive"}>
                  {status.data.database.ok ? "operativa" : "con errores"}
                </Badge>
              </InfoRow>
            </CardContent>
          </Card>

          <Card className="lg:col-span-2">
            <CardHeader>
              <CardTitle className="text-base">Modelos configurados</CardTitle>
              <CardDescription>
                Cambiarlos no destruye nada: la colección guarda la identidad del modelo de
                embeddings para permitir reconstrucciones (Fase 3).
              </CardDescription>
            </CardHeader>
            <CardContent>
              <ModelStatusRow label="Chat (generación)" model={status.data.models.chat} />
              <ModelStatusRow label="Chat avanzado (opcional)" model={status.data.models.advanced_chat} />
              <ModelStatusRow label="Embeddings (RAG)" model={status.data.models.embedding} />
              <ModelStatusRow label="Visión (multimodal)" model={status.data.models.vision} />
            </CardContent>
          </Card>

          <Card className="lg:col-span-2">
            <CardHeader>
              <CardTitle className="text-base">Modelos instalados en Ollama</CardTitle>
              <CardDescription>
                Detectados mediante la API de Ollama en tiempo real; nada se asume.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {models.data?.ollama_reachable ? (
                models.data.installed.length > 0 ? (
                  <InstalledModelsTable models={models.data.installed} />
                ) : (
                  <p className="text-sm text-muted-foreground">
                    Ollama responde pero no tiene ningún modelo instalado. Descarga los modelos
                    configurados con <code className="font-mono text-xs">ollama pull &lt;modelo&gt;</code>{" "}
                    (guía en <code className="font-mono text-xs">docs/installation-linux.md</code>).
                  </p>
                )
              ) : (
                <p className="text-sm text-muted-foreground">
                  {models.data?.detail ?? status.data.ollama.detail ?? "Ollama no está accesible."}{" "}
                  Arranca el servicio con <code className="font-mono text-xs">ollama serve</code> y
                  actualiza esta página.
                </p>
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  )
}
