import type { LucideIcon } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Card, CardContent } from "@/components/ui/card"

interface EmptyStateProps {
  icon: LucideIcon
  title: string
  description: string
  /** Fase en la que llegará este contenido (nada de estadísticas inventadas). */
  phase?: number
}

/** Estado vacío honesto: explica qué faltará y cuándo llega, sin datos falsos. */
export function EmptyState({ icon: Icon, title, description, phase }: EmptyStateProps) {
  return (
    <Card className="flex h-full min-h-[150px] flex-col items-center justify-center border-dashed bg-transparent shadow-none">
      <CardContent className="flex flex-col items-center gap-2 p-6 text-center">
        <Icon className="h-7 w-7 text-muted-foreground/50" aria-hidden />
        <p className="text-sm font-medium text-foreground/80">{title}</p>
        <p className="max-w-[38ch] text-xs leading-relaxed text-muted-foreground">{description}</p>
        {phase !== undefined && <Badge variant="muted">Fase {phase}</Badge>}
      </CardContent>
    </Card>
  )
}
