import { MessagesSquare } from "lucide-react"

import { FeaturePlaceholder } from "@/components/feature-placeholder"

export function ChatPage() {
  return (
    <FeaturePlaceholder
      icon={MessagesSquare}
      title="Chat con mi conocimiento"
      lead="Preguntas con respuesta fundamentada en tus documentos (RAG)"
      phase={4}
      bullets={[
        "Dos modos claros: Biblioteca (solo tus fuentes, con citas) y Aprendizaje (tutor con explicaciones generadas).",
        "Fuentes citadas a partir de los metadatos recuperados, con acceso a la página original del documento.",
        "Selector de modo, modelo y filtros por asignatura, documento o categoría.",
        "Respuestas en Markdown con bloques de código, tablas y fórmulas matemáticas.",
        "Indicación visible de cuándo se recuperan documentos y cuándo se genera la respuesta.",
      ]}
    />
  )
}
