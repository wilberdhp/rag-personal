import { useRef, useState } from "react"

import { GraduationCap, Loader2, Send } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { chatStream } from "@/lib/api"
import { cn } from "@/lib/utils"
import type { KnowledgeLevel, TutorMode } from "@/types/api"

interface TutorMessage {
  id: string
  role: "user" | "assistant"
  content: string
  streaming?: boolean
  interrupted?: boolean
}

const MODES: { value: TutorMode; label: string }[] = [
  { value: "simple", label: "Explicación sencilla" },
  { value: "technical", label: "Explicación técnica" },
  { value: "step_by_step", label: "Paso a paso" },
  { value: "socratic", label: "Método socrático" },
  { value: "problem_solving", label: "Resolución de problemas" },
  { value: "exam_prep", label: "Preparación de exámenes" },
  { value: "review", label: "Repaso de lo aprendido" },
]

const LEVELS: { value: KnowledgeLevel; label: string }[] = [
  { value: "beginner", label: "Principiante" },
  { value: "intermediate", label: "Intermedio" },
  { value: "advanced", label: "Avanzado" },
]

/**
 * Tutor personal (Fase 7, §13.B): chat en modo «aprendizaje» con modalidad de
 * tutoría y nivel declarado por el usuario; usa la biblioteca cuando aporta y
 * distingue las fuentes citadas [n] de la explicación generada.
 */
export function TutorPage() {
  const [mode, setMode] = useState<TutorMode>("simple")
  const [level, setLevel] = useState<KnowledgeLevel>("beginner")
  const [messages, setMessages] = useState<TutorMessage[]>([])
  const [input, setInput] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const listRef = useRef<HTMLDivElement>(null)

  const send = async () => {
    const text = input.trim()
    if (!text || busy) return
    setError(null)
    setBusy(true)
    setInput("")
    const userId = `u${Date.now()}`
    const assistantId = `a${Date.now()}`
    setMessages((previous) => [
      ...previous,
      { id: userId, role: "user", content: text },
      { id: assistantId, role: "assistant", content: "", streaming: true },
    ])
    const controller = new AbortController()
    abortRef.current = controller
    const finish = (interrupted: boolean) =>
      setMessages((previous) =>
        previous.map((message) =>
          message.id === assistantId && message.streaming
            ? { ...message, streaming: false, interrupted: interrupted || message.interrupted }
            : message
        )
      )
    try {
      await chatStream(
        {
          message: text,
          mode: "aprendizaje",
          tutor_mode: mode,
          knowledge_level: level,
        },
        (event) => {
          if (event.type === "token") {
            setMessages((previous) =>
              previous.map((message) =>
                message.id === assistantId ? { ...message, content: message.content + event.text } : message
              )
            )
            listRef.current?.scrollTo({ top: listRef.current.scrollHeight })
          } else if (event.type === "error") {
            setError(event.message)
            finish(true)
          }
        },
        controller.signal
      )
    } catch (streamError) {
      setError(streamError instanceof Error ? streamError.message : "Error inesperado en el tutor.")
      finish(true)
    } finally {
      setBusy(false)
      finish(true)
    }
  }

  return (
    <div className="space-y-6 animate-fade-in">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Tutor de estudio</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Tutoría personal sobre tus fuentes: el tutor usa la biblioteca cuando aporta, cita lo que
          procede de tus documentos [n] y distingue la explicación generada.
        </p>
      </div>

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="flex items-center gap-2 text-base">
            <GraduationCap className="h-4 w-4" aria-hidden /> Modalidad y nivel
          </CardTitle>
          <CardDescription>
            Elige cómo quieres estudiar y declara tu nivel de conocimiento previo (§13.B).
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex flex-wrap gap-1.5">
            {MODES.map((option) => (
              <button
                key={option.value}
                type="button"
                onClick={() => setMode(option.value)}
                className={cn(
                  "rounded-full border px-3 py-1 text-xs",
                  mode === option.value
                    ? "border-primary bg-primary/10 text-primary"
                    : "text-muted-foreground hover:bg-accent/40"
                )}
              >
                {option.label}
              </button>
            ))}
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-xs text-muted-foreground">Mi nivel:</span>
            {LEVELS.map((option) => (
              <button
                key={option.value}
                type="button"
                onClick={() => setLevel(option.value)}
                className={cn(
                  "rounded-full border px-3 py-1 text-xs",
                  level === option.value
                    ? "border-primary bg-primary/10 text-primary"
                    : "text-muted-foreground hover:bg-accent/40"
                )}
              >
                {option.label}
              </button>
            ))}
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="pt-4">
          <div ref={listRef} className="max-h-[50vh] space-y-3 overflow-y-auto pr-1">
            {messages.length === 0 && (
              <p className="py-8 text-center text-sm text-muted-foreground">
                Pregunta algo de tus fuentes: «Explícame la conservación del momentum» o
                «Prepárame un examen de este capítulo».
              </p>
            )}
            {messages.map((message) => (
              <div
                key={message.id}
                className={cn(
                  "rounded-lg border p-3 text-sm",
                  message.role === "user" ? "bg-primary/5" : "bg-background/40"
                )}
              >
                <div className="mb-1 flex items-center gap-2">
                  <Badge variant={message.role === "user" ? "secondary" : "muted"}>
                    {message.role === "user" ? "Tú" : "Tutor"}
                  </Badge>
                  {message.interrupted && <Badge variant="destructive">interrumpido</Badge>}
                </div>
                <p className="whitespace-pre-wrap leading-relaxed">
                  {message.content || (message.streaming ? "…" : "")}
                </p>
              </div>
            ))}
          </div>
          {error && <p className="mt-2 text-xs text-destructive">{error}</p>}
          <div className="mt-3 flex gap-2">
            <textarea
              value={input}
              onChange={(event) => setInput(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault()
                  void send()
                }
              }}
              rows={2}
              placeholder="Escribe tu pregunta para el tutor…"
              className="w-full resize-none rounded-md border bg-card px-3 py-2 text-sm outline-none focus:ring-1 focus:ring-ring"
              aria-label="Mensaje para el tutor"
            />
            <Button onClick={() => void send()} disabled={busy || !input.trim()}>
              {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
              Enviar
            </Button>
          </div>
          {busy && (
            <Button
              variant="outline"
              size="sm"
              className="mt-2"
              onClick={() => abortRef.current?.abort()}
            >
              Interrumpir generación
            </Button>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
