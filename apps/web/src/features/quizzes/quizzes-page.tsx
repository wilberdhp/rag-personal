import { ClipboardCheck } from "lucide-react"

import { FeaturePlaceholder } from "@/components/feature-placeholder"

export function QuizzesPage() {
  return (
    <FeaturePlaceholder
      icon={ClipboardCheck}
      title="Evaluaciones"
      lead="Cuestionarios generados sobre tu material con resultados reales"
      phase={7}
      bullets={[
        "Tipos: selección múltiple, verdadero o falso, respuesta corta, desarrollo y completar espacios.",
        "Calificación automática con respuestas correctas y explicación de los errores.",
        "Fuentes del contenido evaluado y detección de temas que necesitan refuerzo.",
        "Intentos y resultados guardados para el historial de aprendizaje.",
      ]}
    />
  )
}
