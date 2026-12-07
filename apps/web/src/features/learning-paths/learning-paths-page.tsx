import { Route } from "lucide-react"

import { FeaturePlaceholder } from "@/components/feature-placeholder"

export function LearningPathsPage() {
  return (
    <FeaturePlaceholder
      icon={Route}
      title="Rutas de aprendizaje"
      lead="Planes de estudio para dominar temas nuevos"
      phase={7}
      bullets={[
        "Objetivo, conocimientos previos y orden recomendado de temas.",
        "Recursos de estudio, ejercicios y evaluaciones vinculados a cada tema.",
        "Progreso y estado de finalización calculados sobre actividades reales.",
        "Integración con el tutor, las flashcards y las evaluaciones.",
      ]}
    />
  )
}
