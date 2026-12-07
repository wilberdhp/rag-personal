import { BarChart3 } from "lucide-react"

import { FeaturePlaceholder } from "@/components/feature-placeholder"

export function StatsPage() {
  return (
    <FeaturePlaceholder
      icon={BarChart3}
      title="Estadísticas"
      lead="Seguimiento real de tu actividad de aprendizaje"
      phase={7}
      bullets={[
        "Tiempo dedicado, temas estudiados y evaluaciones realizadas (registrados de verdad, sin datos ficticios).",
        "Resultados, errores frecuentes y temas dominados.",
        "Tarjetas pendientes y objetivos alcanzados.",
        "Historial recuperable tras reiniciar, calculado desde SQLite.",
      ]}
    />
  )
}
