import { NotebookPen } from "lucide-react"

import { FeaturePlaceholder } from "@/components/feature-placeholder"

export function KnowledgePage() {
  return (
    <FeaturePlaceholder
      icon={NotebookPen}
      title="Wiki y conocimientos"
      lead="Integración con tu bóveda Obsidian (archivos Markdown)"
      phase={5}
      bullets={[
        "Selección de la ruta de la bóveda y configuración de carpetas indexadas y excluidas.",
        "Sincronización incremental con watchdog: notas nuevas, modificadas y eliminadas.",
        "Lectura de frontmatter YAML, encabezados y enlaces internos [[...]].",
        "Borradores generados por IA en una carpeta de drafts, sin sobrescribir nunca notas existentes.",
        "Apertura de notas en Obsidian mediante el protocolo obsidian://open.",
      ]}
    />
  )
}
