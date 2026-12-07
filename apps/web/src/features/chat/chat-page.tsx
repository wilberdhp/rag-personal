import { useEffect, useRef, useState, type ChangeEvent, type KeyboardEvent } from "react"

import {
  AlertTriangle,
  BookMarked,
  BrainCircuit,
  GraduationCap,
  Library,
  Loader2,
  MessagesSquare,
  Plus,
  Search as SearchIcon,
  Send,
  Sparkles,
  Trash2,
} from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import {
  chatStream,
  deleteConversation,
  getConversation,
  listConversations,
} from "@/lib/api"
import { cn } from "@/lib/utils"
import type {
  ChatMode,
  ChatStreamEvent,
  Citation,
  ConversationItem,
} from "@/types/api"

interface UiMessage {
  id: string
  role: "user" | "assistant"
  content: string
  citations?: Citation[]
  streaming?: boolean
  noEvidence?: boolean
}

function CitationChips({ citations }: { citations: Citation[] }) {
  if (!citations.length) return null
  return (
    <div className="mt-3 flex flex-wrap gap-1.5 border-t pt-2.5">
      {citations.map((citation) => (
        <span
          key={`${citation.number}-${citation.chunk_id}`}
          className="inline-flex max-w-[22rem] items-center gap-1 rounded-md border bg-muted/40 px-2 py-1 text-xs text-muted-foreground"
          title={citation.chapter ? `${citation.chapter} · ${citation.section ?? ""}` : undefined}
        >
          <BookMarked className="h-3 w-3 shrink-0" aria-hidden />
          <span className="font-medium text-foreground">[{citation.number}]</span>
          <span className="truncate">{citation.document_title}</span>
          {citation.chapter && <span className="truncate">· {citation.chapter}</span>}
          {citation.page_start && <span>· p. {citation.page_start}</span>}
        </span>
      ))}
    </div>
  )
}

export function ChatPage() {
  const [messages, setMessages] = useState<UiMessage[]>([])
  const [input, setInput] = useState("")
  const [mode, setMode] = useState<ChatMode>("biblioteca")
  const [subject, setSubject] = useState("")
  const [conversationId, setConversationId] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [lastContext, setLastContext] = useState<{ mode: string; sources: number; warnings: string[] } | null>(null)
  const [conversations, setConversations] = useState<ConversationItem[]>([])
  const bottomRef = useRef<HTMLDivElement>(null)

  const refreshConversations = () => {
    listConversations(30)
      .then(setConversations)
      .catch(() => setConversations([]))
  }

  useEffect(() => {
    refreshConversations()
  }, [])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" })
  }, [messages])

  const send = async () => {
    const text = input.trim()
    if (!text || busy) return
    const assistantId = `assistant-${Date.now()}`
    setMessages((prev) => [
      ...prev,
      { id: `user-${Date.now()}`, role: "user", content: text },
      { id: assistantId, role: "assistant", content: "", streaming: true },
    ])
    setInput("")
    setError(null)
    setBusy(true)
    setLastContext(null)

    const patchAssistant = (patch: Partial<UiMessage>) =>
      setMessages((prev) =>
        prev.map((message) => (message.id === assistantId ? { ...message, ...patch } : message))
      )

    try {
      await chatStream(
        {
          message: text,
          conversation_id: conversationId,
          mode,
          subject: subject || undefined,
        },
        (event: ChatStreamEvent) => {
          switch (event.type) {
            case "meta":
              setConversationId(event.conversation_id)
              break
            case "context":
              setLastContext({
                mode: event.search_mode,
                sources: event.sources.length,
                warnings: event.warnings,
              })
              patchAssistant({ citations: event.sources })
              break
            case "token":
              setMessages((prev) =>
                prev.map((message) =>
                  message.id === assistantId
                    ? { ...message, content: message.content + event.text }
                    : message
                )
              )
              break
            case "done":
              patchAssistant({
                citations: event.citations,
                streaming: false,
                noEvidence: event.no_evidence,
              })
              break
            case "error":
              setError(event.message)
              patchAssistant({ streaming: false })
              break
          }
        }
      )
    } catch (streamError) {
      setError(streamError instanceof Error ? streamError.message : "Error inesperado en el chat.")
    } finally {
      setMessages((prev) =>
        prev.map((message) => (message.streaming ? { ...message, streaming: false } : message))
      )
      setBusy(false)
      refreshConversations()
    }
  }

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault()
      void send()
    }
  }

  const openConversation = async (id: string) => {
    if (busy) return
    try {
      const detail = await getConversation(id)
      setConversationId(id)
      setMode((detail.conversation.mode as ChatMode) ?? "biblioteca")
      setError(null)
      setLastContext(null)
      setMessages(
        detail.messages.map((row) => ({
          id: row.id,
          role: row.role,
          content: row.content,
          citations: row.citations,
        }))
      )
    } catch (loadError) {
      setError(loadError instanceof Error ? loadError.message : "No se pudo cargar la conversación.")
    }
  }

  const removeConversation = async (id: string) => {
    if (!window.confirm("¿Eliminar esta conversación y sus mensajes?")) return
    try {
      await deleteConversation(id)
      if (id === conversationId) {
        setConversationId(null)
        setMessages([])
      }
      refreshConversations()
    } catch (deleteError) {
      setError(deleteError instanceof Error ? deleteError.message : "No se pudo eliminar.")
    }
  }

  const startNew = () => {
    if (busy) return
    setConversationId(null)
    setMessages([])
    setError(null)
    setLastContext(null)
  }

  return (
    <div className="grid flex-1 gap-6 lg:grid-cols-[1fr_16rem]">
      <div className="flex min-h-0 flex-col gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Chat con mi conocimiento</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Preguntas con respuesta fundamentada en tu biblioteca (RAG con citas verificables) o tutor
            personal en modo Aprendizaje. Las citas se generan desde los metadatos reales recuperados,
            nunca inventadas por el modelo.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex overflow-hidden rounded-lg border">
            <button
              type="button"
              onClick={() => setMode("biblioteca")}
              className={cn(
                "flex items-center gap-1.5 px-3 py-1.5 text-sm",
                mode === "biblioteca" ? "bg-primary text-primary-foreground" : "hover:bg-accent"
              )}
            >
              <Library className="h-4 w-4" aria-hidden /> Biblioteca
            </button>
            <button
              type="button"
              onClick={() => setMode("aprendizaje")}
              className={cn(
                "flex items-center gap-1.5 px-3 py-1.5 text-sm",
                mode === "aprendizaje" ? "bg-primary text-primary-foreground" : "hover:bg-accent"
              )}
            >
              <GraduationCap className="h-4 w-4" aria-hidden /> Aprendizaje
            </button>
          </div>
          <input
            value={subject}
            onChange={(event) => setSubject(event.target.value)}
            placeholder="Filtrar por categoría (opcional)"
            className="w-56 rounded-md border bg-card px-2.5 py-1.5 text-sm outline-none focus:ring-1 focus:ring-ring"
            aria-label="Filtrar por categoría"
          />
        </div>

        {mode === "biblioteca" ? (
          <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <Library className="h-3.5 w-3.5" aria-hidden /> Responde solo con tus documentos; sin
            evidencia suficiente lo dirá explícitamente.
          </p>
        ) : (
          <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <BrainCircuit className="h-3.5 w-3.5" aria-hidden /> Tutor personal: usa tu biblioteca cuando
            aporta y marca lo demás como explicación propia del modelo.
          </p>
        )}

        <Card className="flex min-h-0 flex-1 flex-col">
          <CardContent className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
            {messages.length === 0 ? (
              <div className="flex h-full min-h-48 flex-col items-center justify-center gap-2 text-center">
                <MessagesSquare className="h-8 w-8 text-muted-foreground/50" aria-hidden />
                <p className="text-sm font-medium text-foreground/80">Empieza una conversación</p>
                <p className="max-w-[46ch] text-xs text-muted-foreground">
                  Pregunta sobre tus documentos importados y indexados. La respuesta incluirá citas
                  con documento, capítulo y página.
                </p>
              </div>
            ) : (
              messages.map((message) => (
                <div
                  key={message.id}
                  className={cn("flex", message.role === "user" ? "justify-end" : "justify-start")}
                >
                  <div
                    className={cn(
                      "max-w-[85%] rounded-lg px-3.5 py-2.5 text-sm leading-relaxed",
                      message.role === "user"
                        ? "bg-primary text-primary-foreground"
                        : "border bg-card"
                    )}
                  >
                    <p className="whitespace-pre-wrap">{message.content || "…"}</p>
                    {message.streaming && (
                      <Loader2 className="mt-1.5 h-3.5 w-3.5 animate-spin text-muted-foreground" aria-hidden />
                    )}
                    {message.noEvidence && (
                      <p className="mt-2 flex items-center gap-1.5 text-xs text-warning">
                        <Sparkles className="h-3.5 w-3.5" aria-hidden /> Respuesta sin evidencia en la
                        biblioteca (modo Biblioteca).
                      </p>
                    )}
                    {message.role === "assistant" && <CitationChips citations={message.citations ?? []} />}
                  </div>
                </div>
              ))
            )}
            <div ref={bottomRef} />
          </CardContent>
          <CardContent className="border-t p-3">
            {lastContext && (
              <p className="mb-2 flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
                <SearchIcon className="h-3.5 w-3.5" aria-hidden />
                Fuentes recuperadas: <Badge variant="secondary">{lastContext.sources}</Badge> · búsqueda{" "}
                <Badge variant="muted">{lastContext.mode}</Badge>
                {lastContext.warnings.map((warning) => (
                  <span key={warning} className="text-warning">· {warning}</span>
                ))}
              </p>
            )}
            {error && (
              <p className="mb-2 flex items-start gap-2 rounded-md border border-destructive/40 bg-destructive/10 p-2.5 text-xs text-destructive">
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden /> {error}
              </p>
            )}
            <div className="flex items-end gap-2">
              <textarea
                value={input}
                onChange={(event: ChangeEvent<HTMLTextAreaElement>) => setInput(event.target.value)}
                onKeyDown={onKeyDown}
                rows={2}
                placeholder={
                  mode === "biblioteca"
                    ? "Pregunta sobre tus documentos… (Enter para enviar)"
                    : "Pide una explicación, analogía o ejercicios… (Enter para enviar)"
                }
                className="min-h-[2.6rem] flex-1 resize-none rounded-md border bg-card px-3 py-2 text-sm outline-none focus:ring-1 focus:ring-ring"
                aria-label="Mensaje para el asistente"
              />
              <Button onClick={() => void send()} disabled={busy || !input.trim()} size="icon">
                {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>

      <aside className="hidden flex-col gap-2 lg:flex">
        <Button variant="outline" size="sm" onClick={startNew} disabled={busy}>
          <Plus className="h-4 w-4" /> Nueva conversación
        </Button>
        <p className="mt-2 text-xs font-medium text-muted-foreground">Historial (persistente)</p>
        <div className="space-y-1 overflow-y-auto">
          {conversations.length === 0 ? (
            <p className="text-xs text-muted-foreground">Sin conversaciones todavía.</p>
          ) : (
            conversations.map((conversation) => (
              <div
                key={conversation.id}
                className={cn(
                  "group flex items-center gap-1 rounded-md border px-2 py-1.5 text-xs",
                  conversation.id === conversationId ? "border-primary bg-accent" : "hover:bg-accent/60"
                )}
              >
                <button
                  type="button"
                  className="min-w-0 flex-1 truncate text-left"
                  onClick={() => void openConversation(conversation.id)}
                  title={conversation.title}
                >
                  {conversation.title}
                </button>
                <button
                  type="button"
                  className="opacity-0 transition-opacity group-hover:opacity-100"
                  onClick={() => void removeConversation(conversation.id)}
                  aria-label={`Eliminar conversación: ${conversation.title}`}
                >
                  <Trash2 className="h-3.5 w-3.5 text-destructive" />
                </button>
              </div>
            ))
          )}
        </div>
      </aside>
    </div>
  )
}
