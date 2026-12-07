import { GraduationCap } from "lucide-react"

import { FeaturePlaceholder } from "@/components/feature-placeholder"

export function TutorPage() {
  return (
    <FeaturePlaceholder
      icon={GraduationCap}
      title="Tutor de estudio"
      lead="Tutoría personal con distintos niveles y enfoques"
      phase={7}
      bullets={[
        "Modalidades: explicación sencilla, técnica, paso a paso, método socrático y preparación de exámenes.",
        "Configuración de tu nivel de conocimiento previo para cada tema.",
        "Uso de la biblioteca cuando corresponda, indicando qué procede de tus fuentes y qué es explicación generada.",
        "Analogías, ejemplos y ejercicios para consolidar cada concepto.",
      ]}
    />
  )
}
