import { useEffect, useRef, useState, type ChangeEvent, type KeyboardEvent } from "react"

import { Link } from "react-router-dom"

import { useQuery } from "@tanstack/react-query"

import {
  AlertTriangle,
  BookMarked,
  BrainCircuit,
  Check,
  Copy,
  GraduationCap,
  Library,
  Loader2,
  MessagesSquare,
  Plus,
  RefreshCw,
  Search as SearchIcon,
  Send,
  Sparkles,
  Square,
  Trash2,
  WandSparkles,
} from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { useSystemModels } from "@/hooks/use-system"
import {
  chatStream,
  createDraftNote,
  deleteConversation,
  getConversation,
  getSettings,
  getVaultStatus,
  listConversations,
  putSettings,
} from "@/lib/api"
import { Markdown } from "@/lib/markdown"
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
  interrupted?: boolean
}

function CitationChips({ citations }: { citations: Citation[] }) {
  if (!citations.length) return null
  return (
    <div className="mt-3 flex flex-wrap gap-1.5 border-t pt-2.5">
      {citations.map((citation) => (
        <Link
          key={`${citation.number}-${citation.chunk_id}`}
          to={`/documents?doc=${citation.document_id}&chunk=${citation.chunk_id}`}
          className="inline-flex max-w-[22rem] items-center gap-1 rounded-md border bg-muted/40 px-2 py-1 text-xs text-muted-foreground hover:bg-accent hover:text-foreground"
          title={
            citation.chapter
              ? `${citation.chapter} · ${citation.section ?? ""} — ver en el explorador`
              : "Ver en el explorador"
          }
        >
          <BookMarked className="h-3 w-3 shrink-0" aria-hidden />
          <span className="font-medium text-foreground">[{citation.number}]</span>
          <span className="truncate">{citation.document_title}</span>
          {citation.chapter && <span className="truncate">· {citation.chapter}</span>}
          {citation.page_start && <span>· p. {citation.page_start}</span>}
        </Link>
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
  const [chatModel, setChatModel] = useState<string | null>(null)
  const [copiedId, setCopiedId] = useState<string | null>(null)
  const bottomRef = useRef<HTMLDivElement>(null)
  const abortRef = useRef<AbortController | null>(null)
  const models = useSystemModels()
  const vault = useQuery({ queryKey: ["obsidian-status"], queryFn: getVaultStatus })
  const [draftStatus, setDraftStatus] = useState<{ id: string; text: string } | null>(null)

  const refreshConversations = () => {
    listConversations(30)
      .then(setConversations)
      .catch(() => setConversations([]))
  }

  useEffect(() => {
    refreshConversations()
    getSettings()
      .then((response) => setChatModel((response.values.chat_model as string) ?? ""))
      .catch(() => setChatModel(null))
  }, [])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" })
  }, [messages])

  const patchAssistant = (assistantId: string, patch: Partial<UiMessage>) =>
    setMessages((prev) =>
      prev.map((message) => (message.id === assistantId ? { ...message, ...patch } : message))
    )

  const runStream = async (text: string, currentConversationId: string | null) => {
    const assistantId = `assistant-${Date.now()}`
    setMessages((prev) => [
      ...prev,
      { id: assistantId, role: "assistant", content: "", streaming: true },
    ])
    setBusy(true)
    setError(null)
    setLastContext(null)

    const controller = new AbortController()
    abortRef.current = controller

    try {
      await chatStream(
        {
          message: text,
          conversation_id: currentConversationId,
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
              patchAssistant(assistantId, { citations: event.sources })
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
              patchAssistant(assistantId, {
                citations: event.citations,
                streaming: false,
                noEvidence: event.no_evidence,
              })
              break
            case "error":
              setError(event.message)
              patchAssistant(assistantId, { streaming: false, interrupted: true })
              break
          }
        },
        controller.signal
      )
      // si el stream terminó sin evento done (interrumpido), marcar honestamente
      setMessages((prev) =>
        prev.map((message) =>
          message.id === assistantId && message.streaming
            ? { ...message, streaming: false, interrupted: true }
            : message
        )
      )
    } catch (streamError) {
      setError(streamError instanceof Error ? streamError.message : "Error inesperado en el chat.")
      patchAssistant(assistantId, { streaming: false, interrupted: true })
    } finally {
      abortRef.current = null
      setBusy(false)
      refreshConversations()
    }
  }

  const send = async () => {
    const text = input.trim()
    if (!text || busy) return
    setMessages((prev) => [...prev, { id: `user-${Date.now()}`, role: "user", content: text }])
    setInput("")
    await runStream(text, conversationId)
  }

  const regenerate = async () => {
    if (busy) return
    const lastUser = [...messages].reverse().find((message) => message.role === "user")
    if (!lastUser) return
    await runStream(lastUser.content, conversationId)
  }

  const stop = () => {
    abortRef.current?.abort()
  }

  const copyMessage = async (message: UiMessage) => {
    try {
      await navigator.clipboard.writeText(message.content)
      setCopiedId(message.id)
      window.setTimeout(() => setCopiedId(null), 1600)
    } catch {
      setError("No se pudo copiar la respuesta al portapapeles.")
    }
  }

  /** Guarda la respuesta como borrador de IA en la bóveda (§11: nunca sobrescribe). */
  const saveAsDraft = async (message: UiMessage) => {
    if (!message.content.trim()) return
    const firstLine = message.content.trim().split("\n")[0].replace(/^#+\s*/, "")
    const title = (firstLine.slice(0, 80) || "Respuesta del chat").trim()
    try {
      const draft = await createDraftNote({ title, content: message.content })
      setDraftStatus({ id: message.id, text: `Borrador creado: ${draft.rel_path}` })
      window.setTimeout(() => setDraftStatus(null), 6000)
    } catch (draftError) {
      setError(
        draftError instanceof Error ? draftError.message : "No se pudo crear el borrador en la bóveda."
      )
    }
  }

  const changeModel = async (next: string) => {
    setChatModel(next)
    try {
      await putSettings({ chat_model: next === "" ? null : next })
    } catch {
      setError("No se pudo cambiar el modelo de chat; revisa la Configuración.")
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

  const lastAssistantId = [...messages].reverse().find((m) => m.role === "assistant")?.id
  const installedModels = models.data?.installed.map((m) => m.name) ?? []

  return (
    <div className="grid flex-1 gap-6 lg:grid-cols-[1fr_16rem]">
      <div className="flex min-h-0 flex-col gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Chat con mi conocimiento</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Respuestas fundamentadas en tu biblioteca con citas verificables, o tutor personal en
            modo Aprendizaje. Las citas se generan desde los metadatos recuperados, nunca inventadas
            por el modelo.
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
          <select
            value={chatModel && installedModels.includes(chatModel) ? chatModel : "__current"}
            onChange={(event) => void changeModel(event.target.value === "__current" ? chatModel ?? "" : event.target.value)}
            className="rounded-md border bg-card px-2 py-1.5 text-sm"
            aria-label="Modelo de chat"
            title="Modelo de generación (se guarda en la configuración)"
          >
            {chatModel && !installedModels.includes(chatModel) && (
              <option value="__current">{chatModel} (no instalado)</option>
            )}
            {installedModels.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>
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
            <BrainCircuit className="h-3.5 w-3.5" aria-hidden /> Tutor personal: usa tu biblioteca
            cuando aporta y marca lo demás como explicación propia.
          </p>
        )}

        <Card className="flex min-h-0 flex-1 flex-col">
          <CardContent className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
            {messages.length === 0 ? (
              <div className="flex h-full min-h-48 flex-col items-center justify-center gap-2 text-center">
                <MessagesSquare className="h-8 w-8 text-muted-foreground/50" aria-hidden />
                <p className="text-sm font-medium text-foreground/80">Empieza una conversación</p>
                <p className="max-w-[46ch] text-xs text-muted-foreground">
                  Pregunta sobre tus documentos importados e indexados. La respuesta llega en
                  streaming con citas que enlazan al fragmento original.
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
                    {message.role === "user" ? (
                      <p className="whitespace-pre-wrap">{message.content}</p>
                    ) : (
                      <Markdown text={message.content || "…"} />
                    )}
                    {message.streaming && (
                      <Loader2 className="mt-1.5 h-3.5 w-3.5 animate-spin text-muted-foreground" aria-hidden />
                    )}
                    {message.interrupted && !message.streaming && (
                      <p className="mt-2 text-xs text-warning">
                        Generación interrumpida (el texto mostrado no se guardó en el historial).
                      </p>
                    )}
                    {message.noEvidence && (
                      <p className="mt-2 flex items-center gap-1.5 text-xs text-warning">
                        <Sparkles className="h-3.5 w-3.5" aria-hidden /> Respuesta sin evidencia en
                        la biblioteca (modo Biblioteca).
                      </p>
                    )}
                    {message.role === "assistant" && <CitationChips citations={message.citations ?? []} />}
                    {message.role === "assistant" && !message.streaming && message.content && (
                      <div className="mt-2 flex flex-wrap items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => void copyMessage(message)}
                          className="flex items-center gap-1 rounded border px-1.5 py-0.5 text-xs text-muted-foreground hover:bg-accent hover:text-foreground"
                          aria-label="Copiar respuesta"
                        >
                          {copiedId === message.id ? (
                            <>
                              <Check className="h-3 w-3" aria-hidden /> Copiada
                            </>
                          ) : (
                            <>
                              <Copy className="h-3 w-3" aria-hidden /> Copiar
                            </>
                          )}
                        </button>
                        {vault.data?.configured && (
                          <button
                            type="button"
                            onClick={() => void saveAsDraft(message)}
                            className="flex items-center gap-1 rounded border px-1.5 py-0.5 text-xs text-muted-foreground hover:bg-accent hover:text-foreground"
                            aria-label="Guardar como borrador en Obsidian"
                            title="Guarda la respuesta en la carpeta de borradores IA de tu bóveda"
                          >
                            <WandSparkles className="h-3 w-3" aria-hidden /> Borrador en Obsidian
                          </button>
                        )}
                        {message.id === lastAssistantId && (
                          <button
                            type="button"
                            onClick={() => void regenerate()}
                            disabled={busy}
                            className="flex items-center gap-1 rounded border px-1.5 py-0.5 text-xs text-muted-foreground hover:bg-accent hover:text-foreground disabled:opacity-50"
                            aria-label="Regenerar respuesta"
                          >
                            <RefreshCw className="h-3 w-3" aria-hidden /> Regenerar
                          </button>
                        )}
                      </div>
                    )}
                    {draftStatus?.id === message.id && (
                      <p className="mt-1.5 text-xs text-success">
                        <WandSparkles className="mr-1 inline h-3 w-3" aria-hidden />
                        {draftStatus.text}
                      </p>
                    )}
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
                Fuentes recuperadas: <Badge variant="secondary">{lastContext.sources}</Badge> ·
                búsqueda <Badge variant="muted">{lastContext.mode}</Badge>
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
              {busy ? (
                <Button onClick={stop} size="icon" variant="destructive" aria-label="Detener generación">
                  <Square className="h-4 w-4" />
                </Button>
              ) : (
                <Button onClick={() => void send()} disabled={!input.trim()} size="icon">
                  <Send className="h-4 w-4" />
                </Button>
              )}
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
                  title={`${conversation.title} · ${conversation.message_count} mensajes`}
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
