import type { ReactNode } from "react"

import type { LucideIcon } from "lucide-react"

import { Card, CardContent } from "@/components/ui/card"
import { cn } from "@/lib/utils"

export type ServiceState = "up" | "warn" | "down"

interface StatusCardProps {
  icon: LucideIcon
  title: string
  state: ServiceState
  latencyMs?: number | null
  /** Línea principal (versión, estado agregado...) */
  primary?: string | null
  /** Línea secundaria de detalle o motivo del problema */
  secondary?: string | null
  footer?: ReactNode
}

const STATE_STYLES: Record<ServiceState, { label: string; text: string; dot: string }> = {
  up: { label: "Operativo", text: "text-success", dot: "bg-success" },
  warn: { label: "Degradado", text: "text-warning", dot: "bg-warning" },
  down: { label: "Sin conexión", text: "text-destructive", dot: "bg-destructive" },
}

/** Tarjeta de estado de un servicio del sistema (dashboard). */
export function StatusCard({
  icon: Icon,
  title,
  state,
  latencyMs,
  primary,
  secondary,
  footer,
}: StatusCardProps) {
  const style = STATE_STYLES[state]

  return (
    <Card>
      <CardContent className="p-5">
        <div className="flex items-start justify-between gap-2">
          <div className="flex items-center gap-2">
            <Icon className="h-4 w-4 text-muted-foreground" aria-hidden />
            <h3 className="text-sm font-medium">{title}</h3>
          </div>
          <span className={cn("inline-flex shrink-0 items-center gap-1.5 text-xs", style.text)}>
            <span className={cn("h-2 w-2 rounded-full", style.dot)} aria-hidden />
            {style.label}
          </span>
        </div>

        <p className="mt-3 text-sm font-medium leading-snug">{primary ?? "—"}</p>
        {secondary && (
          <p className="mt-1 text-xs leading-relaxed text-muted-foreground" title={secondary ?? undefined}>
            {secondary}
          </p>
        )}

        <div className="mt-3 flex items-center justify-between gap-2 text-xs text-muted-foreground/80">
          <span className="truncate" title={typeof footer === "string" ? footer : undefined}>
            {footer}
          </span>
          {latencyMs != null && <span className="shrink-0 font-mono">{latencyMs} ms</span>}
        </div>
      </CardContent>
    </Card>
  )
}
