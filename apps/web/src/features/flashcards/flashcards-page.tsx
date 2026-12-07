import { useState } from "react"

import { useQuery, useQueryClient } from "@tanstack/react-query"
import { Layers, Loader2, PlusCircle, Sparkles } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { useDocuments } from "@/hooks/use-library"
import { createFlashcard, generateFlashcards, listFlashcards, listSubjects, reviewFlashcard } from "@/lib/api"
import type { Flashcard, GradeLabel, ReviewResult } from "@/types/api"

const GRADES: { value: GradeLabel; label: string }[] = [
  { value: "again", label: "Otra vez" },
  { value: "hard", label: "Duro" },
  { value: "good", label: "Bien" },
  { value: "easy", label: "Fácil" },
]

const DIFFICULTY_LABELS: Record<Flashcard["difficulty"], string> = {
  easy: "Fácil",
  medium: "Media",
  hard: "Difícil",
}

const DIFFICULTY_VARIANTS: Record<Flashcard["difficulty"], "success" | "secondary" | "destructive"> = {
  easy: "success",
  medium: "secondary",
  hard: "destructive",
}

const COUNT_OPTIONS = [4, 8, 12]

function formatNextReview(iso: string | null): string {
  if (!iso) return "sin programar"
  return new Date(iso).toLocaleString("es")
}

function formatInterval(days: number): string {
  if (days <= 0) return "próximo repaso hoy"
  if (days === 1) return "próximo repaso en 1 día"
  return `próximo repaso en ${days} días`
}

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback
}

/**
 * Flashcards (Fase 7, §13.D): repetición espaciada SM-2 con cola de
 * vencimiento real. Las tarjetas proceden de la biblioteca (fuente citada)
 * o de creación manual; el repaso registra el resultado en el backend.
 */
export function FlashcardsPage() {
  const queryClient = useQueryClient()

  const dueQuery = useQuery({
    queryKey: ["study-flashcards-due"],
    queryFn: () => listFlashcards({ due: true }),
  })
  const allQuery = useQuery({
    queryKey: ["study-flashcards"],
    queryFn: () => listFlashcards(),
  })
  const subjectsQuery = useQuery({
    queryKey: ["study-subjects"],
    queryFn: () => listSubjects(),
  })
  const documentsQuery = useDocuments({ limit: 100 })

  /* Repaso: una tarjeta cada vez; la respuesta se revela con estado propio. */
  const [revealedId, setRevealedId] = useState<string | null>(null)
  const [reviewBusy, setReviewBusy] = useState(false)
  const [reviewError, setReviewError] = useState<string | null>(null)
  const [lastReview, setLastReview] = useState<ReviewResult | null>(null)

  /* Creación manual. */
  const [createOpen, setCreateOpen] = useState(false)
  const [question, setQuestion] = useState("")
  const [answer, setAnswer] = useState("")
  const [difficulty, setDifficulty] = useState<Flashcard["difficulty"]>("medium")
  const [subjectId, setSubjectId] = useState("")
  const [createBusy, setCreateBusy] = useState(false)
  const [createError, setCreateError] = useState<string | null>(null)
  const [createOk, setCreateOk] = useState<string | null>(null)

  /* Generación con IA. */
  const [documentId, setDocumentId] = useState("")
  const [count, setCount] = useState(8)
  const [genBusy, setGenBusy] = useState(false)
  const [genError, setGenError] = useState<string | null>(null)
  const [genOk, setGenOk] = useState<string | null>(null)

  /* Lista inferior: fila expandida. */
  const [openCardId, setOpenCardId] = useState<string | null>(null)

  const dueCards = dueQuery.data ?? []
  const allCards = allQuery.data ?? []
  const current = dueCards[0]
  const revealed = !!current && revealedId === current.id
  const availableDocs = (documentsQuery.data?.items ?? []).filter(
    (doc) => doc.status === "processed" || doc.status === "indexed"
  )

  const grade = async (value: GradeLabel) => {
    if (!current || reviewBusy) return
    setReviewBusy(true)
    setReviewError(null)
    try {
      const result = await reviewFlashcard(current.id, value)
      setLastReview(result)
      setRevealedId(null)
      await queryClient.invalidateQueries({ queryKey: ["study-flashcards"] })
      await queryClient.invalidateQueries({ queryKey: ["study-flashcards-due"] })
    } catch (error) {
      setReviewError(errorMessage(error, "No se pudo registrar el repaso."))
    } finally {
      setReviewBusy(false)
    }
  }

  const create = async () => {
    const trimmedQuestion = question.trim()
    const trimmedAnswer = answer.trim()
    if (!trimmedQuestion || !trimmedAnswer || createBusy) return
    setCreateBusy(true)
    setCreateError(null)
    setCreateOk(null)
    try {
      await createFlashcard({
        question: trimmedQuestion,
        answer: trimmedAnswer,
        difficulty,
        subject_id: subjectId || undefined,
      })
      setCreateOk("Tarjeta creada y añadida al mazo.")
      setQuestion("")
      setAnswer("")
      setDifficulty("medium")
      setSubjectId("")
      await queryClient.invalidateQueries({ queryKey: ["study-flashcards"] })
    } catch (error) {
      setCreateError(errorMessage(error, "No se pudo crear la tarjeta."))
    } finally {
      setCreateBusy(false)
    }
  }

  const generate = async () => {
    if (!documentId || genBusy) return
    setGenBusy(true)
    setGenError(null)
    setGenOk(null)
    try {
      const created = await generateFlashcards(documentId, count)
      setGenOk(`Se generaron ${created.length} tarjetas con fuente en el documento.`)
      await queryClient.invalidateQueries({ queryKey: ["study-flashcards"] })
    } catch (error) {
      setGenError(errorMessage(error, "No se pudieron generar las tarjetas."))
    } finally {
      setGenBusy(false)
    }
  }

  return (
    <div className="space-y-6 animate-fade-in">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Flashcards</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Tarjetas con fuente real en tus documentos, repetición espaciada SM-2 y colas por
          vencimiento: cada repaso ajusta el intervalo hasta la próxima revisión.
        </p>
      </div>

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="flex items-center gap-2 text-base">
            <Layers className="h-4 w-4" aria-hidden /> Sesión de repaso
          </CardTitle>
          <CardDescription>
            Una tarjeta vencida cada vez: puntúa tu recall y el algoritmo SM-2 decide cuándo
            volver a mostrarla.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {dueQuery.isLoading ? (
            <p className="flex items-center gap-2 py-6 text-sm text-muted-foreground">
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> Cargando cola de repaso…
            </p>
          ) : dueQuery.isError ? (
            <p className="py-2 text-sm text-destructive">
              {errorMessage(dueQuery.error, "No se pudo cargar la cola de repaso.")}
            </p>
          ) : !current ? (
            <div className="py-6 text-center">
              <p className="text-sm font-medium">Nada pendiente de repasar ahora mismo</p>
              <p className="mt-1 text-xs text-muted-foreground">
                Total de tarjetas en el mazo: {allCards.length}. Crea tarjetas a mano o genera con
                IA para ampliar la cola.
              </p>
            </div>
          ) : (
            <div className="space-y-3">
              <div className="rounded-lg border bg-background/40 p-4">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge variant="muted">Pregunta</Badge>
                  <span className="text-xs text-muted-foreground">
                    {dueCards.length === 1
                      ? "1 tarjeta vencida en la cola"
                      : `${dueCards.length} tarjetas vencidas en la cola`}
                  </span>
                </div>
                <p className="mt-2 whitespace-pre-wrap text-sm leading-relaxed">
                  {current.question}
                </p>
              </div>
              {revealed ? (
                <div className="space-y-3">
                  <div className="rounded-lg border border-primary/30 bg-primary/5 p-4">
                    <Badge variant="secondary">Respuesta</Badge>
                    <p className="mt-2 whitespace-pre-wrap text-sm leading-relaxed">
                      {current.answer}
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    <Badge variant={DIFFICULTY_VARIANTS[current.difficulty]}>
                      dificultad: {DIFFICULTY_LABELS[current.difficulty]}
                    </Badge>
                    <Badge variant={current.source === "ai" ? "secondary" : "muted"}>
                      fuente: {current.source === "ai" ? "IA" : "manual"}
                    </Badge>
                    <Badge variant="muted">repeticiones: {current.repetitions}</Badge>
                    <Badge variant="muted">intervalo: {current.interval_days} d</Badge>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {GRADES.map((option) => (
                      <Button
                        key={option.value}
                        variant="outline"
                        size="sm"
                        disabled={reviewBusy}
                        onClick={() => void grade(option.value)}
                      >
                        {option.label}
                      </Button>
                    ))}
                  </div>
                </div>
              ) : (
                <Button
                  onClick={() => {
                    setRevealedId(current.id)
                    setLastReview(null)
                    setReviewError(null)
                  }}
                >
                  Mostrar respuesta
                </Button>
              )}
              {lastReview && (
                <p className="text-xs text-success">
                  Repaso registrado ({GRADES.find((g) => g.value === lastReview.grade_label)?.label ??
                    lastReview.grade_label}
                  ): {formatInterval(lastReview.interval_days)}.
                </p>
              )}
              {reviewError && <p className="text-xs text-destructive">{reviewError}</p>}
            </div>
          )}
        </CardContent>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2 text-base">
              <PlusCircle className="h-4 w-4" aria-hidden /> Crear tarjeta manual
            </CardTitle>
            <CardDescription>Pregunta y respuesta escritas por ti, sin modelo implicado.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <Button variant="outline" size="sm" onClick={() => setCreateOpen((open) => !open)} aria-expanded={createOpen}>
              {createOpen ? "Ocultar formulario" : "Crear tarjeta manual"}
            </Button>
            {createOpen && (
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <label htmlFor="fc-question" className="text-xs font-medium">
                    Pregunta
                  </label>
                  <textarea
                    id="fc-question"
                    rows={3}
                    value={question}
                    onChange={(event) => setQuestion(event.target.value)}
                    placeholder="¿Qué enuncia la segunda ley de Newton?"
                    className="w-full resize-y rounded-md border bg-card px-3 py-2 text-sm outline-none focus:ring-1 focus:ring-ring"
                  />
                </div>
                <div className="space-y-1.5">
                  <label htmlFor="fc-answer" className="text-xs font-medium">
                    Respuesta
                  </label>
                  <textarea
                    id="fc-answer"
                    rows={3}
                    value={answer}
                    onChange={(event) => setAnswer(event.target.value)}
                    placeholder="La fuerza es igual a la masa por la aceleración…"
                    className="w-full resize-y rounded-md border bg-card px-3 py-2 text-sm outline-none focus:ring-1 focus:ring-ring"
                  />
                </div>
                <div className="space-y-1.5">
                  <label htmlFor="fc-difficulty" className="text-xs font-medium">
                    Dificultad
                  </label>
                  <select
                    id="fc-difficulty"
                    value={difficulty}
                    onChange={(event) => setDifficulty(event.target.value as Flashcard["difficulty"])}
                    className="w-full rounded-md border bg-card px-3 py-2 text-sm outline-none focus:ring-1 focus:ring-ring"
                  >
                    <option value="easy">Fácil</option>
                    <option value="medium">Media</option>
                    <option value="hard">Difícil</option>
                  </select>
                </div>
                <div className="space-y-1.5">
                  <label htmlFor="fc-subject" className="text-xs font-medium">
                    Asignatura (opcional)
                  </label>
                  <select
                    id="fc-subject"
                    value={subjectId}
                    onChange={(event) => setSubjectId(event.target.value)}
                    className="w-full rounded-md border bg-card px-3 py-2 text-sm outline-none focus:ring-1 focus:ring-ring"
                  >
                    <option value="">Sin asignatura</option>
                    {(subjectsQuery.data ?? []).map((subject) => (
                      <option key={subject.id} value={subject.id}>
                        {subject.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="flex flex-wrap items-center gap-2 sm:col-span-2">
                  <Button
                    onClick={() => void create()}
                    disabled={createBusy || !question.trim() || !answer.trim()}
                  >
                    {createBusy && <Loader2 className="h-4 w-4 animate-spin" aria-hidden />} Crear tarjeta
                  </Button>
                  {createOk && <span className="text-xs text-success">{createOk}</span>}
                  {createError && <span className="text-xs text-destructive">{createError}</span>}
                </div>
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2 text-base">
              <Sparkles className="h-4 w-4" aria-hidden /> Generar con IA
            </CardTitle>
            <CardDescription>
              El modelo local crea tarjetas a partir de un documento procesado, con cita de
              fragmento como fuente.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="space-y-1.5">
              <label htmlFor="fc-document" className="text-xs font-medium">
                Documento de la biblioteca
              </label>
              <select
                id="fc-document"
                value={documentId}
                onChange={(event) => setDocumentId(event.target.value)}
                disabled={availableDocs.length === 0}
                className="w-full rounded-md border bg-card px-3 py-2 text-sm outline-none focus:ring-1 focus:ring-ring"
              >
                <option value="">Selecciona un documento procesado…</option>
                {availableDocs.map((doc) => (
                  <option key={doc.id} value={doc.id}>
                    {doc.title}
                  </option>
                ))}
              </select>
              {documentsQuery.isLoading && (
                <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
                  <Loader2 className="h-3 w-3 animate-spin" aria-hidden /> Cargando biblioteca…
                </p>
              )}
              {documentsQuery.isError && (
                <p className="text-xs text-destructive">
                  {errorMessage(documentsQuery.error, "No se pudo cargar la biblioteca.")}
                </p>
              )}
              {!documentsQuery.isLoading && !documentsQuery.isError && availableDocs.length === 0 && (
                <p className="text-xs text-muted-foreground">
                  No hay documentos procesados todavía: importa uno en la biblioteca y espera a que
                  termine la ingesta.
                </p>
              )}
            </div>
            <div className="space-y-1.5">
              <label htmlFor="fc-count" className="text-xs font-medium">
                Número de tarjetas
              </label>
              <select
                id="fc-count"
                value={count}
                onChange={(event) => setCount(Number(event.target.value))}
                className="w-full rounded-md border bg-card px-3 py-2 text-sm outline-none focus:ring-1 focus:ring-ring"
              >
                {COUNT_OPTIONS.map((option) => (
                  <option key={option} value={option}>
                    {option}
                  </option>
                ))}
              </select>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Button onClick={() => void generate()} disabled={!documentId || genBusy}>
                {genBusy ? (
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
                ) : (
                  <Sparkles className="h-4 w-4" aria-hidden />
                )}
                Generar tarjetas
              </Button>
              {genOk && <span className="text-xs text-success">{genOk}</span>}
              {genError && <span className="text-xs text-destructive">{genError}</span>}
            </div>
            <p className="text-xs text-muted-foreground">
              La generación requiere el modelo local en marcha; si falla se muestra el mensaje
              exacto del servidor y no se crea ninguna tarjeta.
            </p>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">Todas las tarjetas ({allCards.length})</CardTitle>
          <CardDescription>Pulsa una fila para ver su respuesta completa.</CardDescription>
        </CardHeader>
        <CardContent>
          {allQuery.isLoading ? (
            <p className="flex items-center gap-2 py-4 text-sm text-muted-foreground">
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> Cargando tarjetas…
            </p>
          ) : allQuery.isError ? (
            <p className="text-sm text-destructive">
              {errorMessage(allQuery.error, "No se pudo cargar la lista de tarjetas.")}
            </p>
          ) : allCards.length === 0 ? (
            <p className="py-4 text-center text-sm text-muted-foreground">
              Todavía no hay tarjetas: crea la primera a mano o genera con IA desde un documento.
            </p>
          ) : (
            <ul className="divide-y">
              {allCards.map((card) => (
                <li key={card.id}>
                  <button
                    type="button"
                    onClick={() => setOpenCardId((open) => (open === card.id ? null : card.id))}
                    aria-expanded={openCardId === card.id}
                    className="w-full py-2 text-left"
                  >
                    <span className="flex flex-wrap items-center gap-2">
                      <span className="min-w-0 flex-1 truncate text-sm">{card.question}</span>
                      <Badge variant={card.source === "ai" ? "secondary" : "muted"}>
                        {card.source === "ai" ? "IA" : "manual"}
                      </Badge>
                      <Badge variant={DIFFICULTY_VARIANTS[card.difficulty]}>
                        {DIFFICULTY_LABELS[card.difficulty]}
                      </Badge>
                      <span className="whitespace-nowrap text-xs text-muted-foreground">
                        próxima revisión: {formatNextReview(card.next_review_at)}
                      </span>
                    </span>
                    {openCardId === card.id && (
                      <span className="mt-2 block whitespace-pre-wrap rounded-md border bg-background/40 p-3 text-sm leading-relaxed">
                        {card.answer}
                      </span>
                    )}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
