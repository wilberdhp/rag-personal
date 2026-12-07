import { Waypoints } from "lucide-react"

import { FeaturePlaceholder } from "@/components/feature-placeholder"

export function KnowledgeGraphPage() {
  return (
    <FeaturePlaceholder
      icon={Waypoints}
      title="Mapa de conocimientos"
      lead="Visualización de las relaciones entre conceptos, notas y documentos"
      phase={8}
      bullets={[
        "Grafo navegable de conceptos, temas, asignaturas y documentos.",
        "Relaciones procedentes de enlaces de Obsidian y relaciones manuales, con su origen marcado.",
        "Sugerencias de conexiones por IA, siempre distinguibles de las escritas a mano.",
        "Sin usar similitud vectorial como única prueba de relación entre conceptos.",
      ]}
    />
  )
}
