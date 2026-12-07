import { Layers } from "lucide-react"

import { FeaturePlaceholder } from "@/components/feature-placeholder"

export function FlashcardsPage() {
  return (
    <FeaturePlaceholder
      icon={Layers}
      title="Flashcards"
      lead="Tarjetas de memoria con repetición espaciada"
      phase={7}
      bullets={[
        "Creación manual y generación mediante IA a partir de tus documentos, siempre con fuente.",
        "Algoritmo de repetición espaciada (FSRS o equivalente validado) con historial de repaso.",
        "Nivel de dificultad, tema y próxima fecha de revisión por tarjeta.",
        "Sesiones de repaso con progreso real registrado en SQLite.",
      ]}
    />
  )
}
