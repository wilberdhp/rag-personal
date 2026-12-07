import { Badge } from "@/components/ui/badge"
import type { ConfiguredModelStatus } from "@/types/api"

/** Estado de instalación de un modelo configurado (tres estados honestos). */
export function ModelStatusBadge({ installed }: { installed: boolean | null }) {
  if (installed === true) return <Badge variant="success">Instalado</Badge>
  if (installed === false) return <Badge variant="destructive">No instalado</Badge>
  return <Badge variant="muted">Sin comprobar</Badge>
}

/** Fila etiqueta + tag del modelo + estado (dashboard y ajustes). */
export function ModelStatusRow({ label, model }: { label: string; model: ConfiguredModelStatus }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 border-t py-2.5 first:border-t-0">
      <span className="text-sm text-muted-foreground">{label}</span>
      <span className="flex items-center gap-2">
        <code className="max-w-[16rem] truncate rounded bg-muted px-1.5 py-0.5 font-mono text-xs">
          {model.configured ?? "sin configurar"}
        </code>
        <ModelStatusBadge installed={model.installed} />
      </span>
    </div>
  )
}
