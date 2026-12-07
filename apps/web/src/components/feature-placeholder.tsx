import type { LucideIcon } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Card, CardContent } from "@/components/ui/card"

interface FeaturePlaceholderProps {
  icon: LucideIcon
  title: string
  lead: string
  /** Fase del plan de entregas en la que se implementa este módulo. */
  phase: number
  bullets: string[]
}

/**
 * Página de sección pendiente: sin botones falsos ni funciones simuladas
 * (reglas de desarrollo nº 11-13). Explica qué incluirá el módulo y en qué
 * fase se entrega; la ruta y el diseño ya quedan enchufados.
 */
export function FeaturePlaceholder({ icon: Icon, title, lead, phase, bullets }: FeaturePlaceholderProps) {
  return (
    <div className="mx-auto max-w-3xl space-y-6 animate-fade-in">
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-lg border bg-card">
          <Icon className="h-5 w-5 text-muted-foreground" aria-hidden />
        </div>
        <div className="min-w-0 flex-1">
          <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
          <p className="text-sm text-muted-foreground">{lead}</p>
        </div>
        <Badge variant="secondary">Fase {phase} del plan</Badge>
      </div>

      <Card>
        <CardContent className="space-y-4 p-6">
          <p className="text-sm leading-relaxed text-muted-foreground">
            Este módulo se implementa en la Fase {phase}. Esta primera entrega (Fase 1:
            infraestructura) deja preparados la ruta, la navegación, el diseño y los contratos de la
            API para que el módulo se conecte sin cambios estructurales.
          </p>
          <div>
            <p className="mb-2 text-sm font-medium">Incluirá:</p>
            <ul className="space-y-2">
              {bullets.map((bullet) => (
                <li key={bullet} className="flex items-start gap-2.5 text-sm text-muted-foreground">
                  <span className="mt-[9px] h-1.5 w-1.5 shrink-0 rounded-full bg-muted-foreground/50" aria-hidden />
                  <span className="leading-relaxed">{bullet}</span>
                </li>
              ))}
            </ul>
          </div>
        </CardContent>
      </Card>
    </div>
  )
}
