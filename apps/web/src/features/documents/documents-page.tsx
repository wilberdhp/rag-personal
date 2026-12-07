import { FileText } from "lucide-react"

import { FeaturePlaceholder } from "@/components/feature-placeholder"

export function DocumentsPage() {
  return (
    <FeaturePlaceholder
      icon={FileText}
      title="Explorador de documentos"
      lead="Navegación por el contenido original de tu biblioteca"
      phase={4}
      bullets={[
        "Vista de páginas y capítulos conservando el orden de lectura del original.",
        "Acceso directo desde una respuesta del chat a la página concreta del PDF.",
        "Consulta de fragmentos indexados por documento (chunking estructural).",
        "Visualización de tablas, fórmulas e imágenes extraídas con su página de origen.",
      ]}
    />
  )
}
