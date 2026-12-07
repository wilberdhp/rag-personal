import { useState } from "react"

import { useQuery, useQueryClient } from "@tanstack/react-query"
import { ClipboardCheck, FileText, Loader2, Sparkles } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { useDocuments } from "@/hooks/use-library"
import { generateQuiz, listQuizzes, startAttempt, submitAttempt } from "@/lib/api"
import { cn } from "@/lib/utils"
import type {
  AttemptResult,
  QuestionType,
  Quiz,
  QuizAttemptPublic,
  QuizQuestionPublic,
} from "@/types/api"

const QUESTION_TYPES: { value: QuestionType; label: string }[] = [
  { value: "multiple_choice", label: "Selección múltiple" },
  { value: "true_false", label: "Verdadero o falso" },
  { value: "short_answer", label: "Respuesta corta" },
  { value: "fill_blank", label: "Completar espacios" },
  { value: "essay", label: "Desarrollo" },
]

const COUNT_OPTIONS = [4, 6, 10]

const INPUT_CLASS =
  "w-full rounded-md border bg-card px-3 py-2 text-sm outline-none focus:ring-1 focus:ring-ring"

function typeLabel(type: QuestionType): string {
  return QUESTION_TYPES.find((option) => option.value === type)?.label ?? type
}

/** «páginas 3, 7» cuando las preguntas traen referencias con páginas. */
function refsPages(refs: AttemptResult["per_question"][number]["refs"]): string | null {
  const pages = [...new Set(refs.flatMap((ref) => ref.pages ?? []))].sort((a, b) => a - b)
  return pages.length > 0 ? `páginas ${pages.join(", ")}` : null
}

function ResultBadge({ correct, needsManualReview }: { correct: boolean | null; needsManualReview: boolean }) {
  if (needsManualReview || correct === null) return <Badge variant="muted">revisión manual</Badge>
  if (correct) return <Badge variant="success">correcta</Badge>
  return <Badge variant="destructive">incorrecta</Badge>
}

function QuestionCard({
  question,
  answer,
  onChange,
}: {
  question: QuizQuestionPublic
  answer: string
  onChange: (value: string) => void
}) {
  const options =
    question.type === "true_false" && (!question.options || question.options.length < 2)
      ? ["Verdadero", "Falso"]
      : question.options

  return (
    <div className="rounded-lg border p-4 text-sm">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <Badge variant="secondary">{typeLabel(question.type)}</Badge>
        {question.topic && <Badge variant="muted">{question.topic}</Badge>}
        <span className="ml-auto text-xs text-muted-foreground">Pregunta {question.position}</span>
      </div>
      <p className="mb-3 whitespace-pre-wrap leading-relaxed">{question.prompt}</p>

      {question.type === "multiple_choice" &&
        (options ? (
          <div className="space-y-2">
            {options.map((option) => (
              <label
                key={option}
                className={cn(
                  "flex cursor-pointer items-start gap-2 rounded-md border p-2 hover:bg-accent/40",
                  answer === option && "border-primary/60 bg-primary/5"
                )}
              >
                <input
                  type="radio"
                  name={`question-${question.id}`}
                  value={option}
                  checked={answer === option}
                  onChange={() => onChange(option)}
                  className="mt-0.5 h-4 w-4 accent-primary"
                />
                <span className="leading-relaxed">{option}</span>
              </label>
            ))}
          </div>
        ) : (
          <p className="text-xs text-muted-foreground">Esta pregunta no tiene opciones disponibles.</p>
        ))}

      {question.type === "true_false" && options && (
        <div className="flex flex-wrap gap-4">
          {options.map((option) => (
            <label key={option} className="flex cursor-pointer items-center gap-2">
              <input
                type="radio"
                name={`question-${question.id}`}
                value={option}
                checked={answer === option}
                onChange={() => onChange(option)}
                className="h-4 w-4 accent-primary"
              />
              {option}
            </label>
          ))}
        </div>
      )}

      {(question.type === "short_answer" || question.type === "fill_blank" || question.type === "essay") && (
        <textarea
          value={answer}
          onChange={(event) => onChange(event.target.value)}
          rows={question.type === "essay" ? 5 : 2}
          placeholder={
            question.type === "essay" ? "Desarrolla tu respuesta con tus propias palabras…" : "Escribe tu respuesta…"
          }
          className="w-full resize-none rounded-md border bg-card px-3 py-2 text-sm outline-none focus:ring-1 focus:ring-ring"
          aria-label={`Respuesta: ${question.prompt}`}
        />
      )}
    </div>
  )
}

/**
 * Evaluaciones (Fase 7, §13.E): generación con IA desde tus documentos y
 * corrección determinista. El desarrollo no se autocalifica: se marca para
 * revisión manual (honesto, sin simular un corrector).
 */
export function QuizzesPage() {
  const queryClient = useQueryClient()
  const quizzesQuery = useQuery({ queryKey: ["study-quizzes"], queryFn: () => listQuizzes() })
  const documentsQuery = useDocuments({ limit: 100 })

  // Generación
  const [documentId, setDocumentId] = useState("")
  const [count, setCount] = useState(4)
  const [types, setTypes] = useState<QuestionType[]>(["multiple_choice", "true_false", "short_answer"])
  const [generating, setGenerating] = useState(false)
  const [generateError, setGenerateError] = useState<string | null>(null)

  // Resolver y resultado
  const [active, setActive] = useState<{ quiz: Quiz; attempt: QuizAttemptPublic } | null>(null)
  const [answers, setAnswers] = useState<Record<string, string>>({})
  const [result, setResult] = useState<AttemptResult | null>(null)
  const [solving, setSolving] = useState(false)
  const [solveError, setSolveError] = useState<string | null>(null)

  const quizzes = quizzesQuery.data ?? []
  const usableDocuments = (documentsQuery.data?.items ?? []).filter(
    (doc) => doc.status === "processed" || doc.status === "indexed"
  )
  const answered = Object.values(answers).filter((value) => value.trim() !== "").length

  const generate = async () => {
    if (!documentId) {
      setGenerateError("Elige primero un documento de tu biblioteca.")
      return
    }
    if (types.length === 0) {
      setGenerateError("Marca al menos un tipo de pregunta.")
      return
    }
    setGenerateError(null)
    setGenerating(true)
    try {
      await generateQuiz({ document_id: documentId, count, types })
      await queryClient.invalidateQueries({ queryKey: ["study-quizzes"] })
    } catch (error) {
      // error honesto: el backend responde 503 con mensaje claro si Ollama no está
      setGenerateError(error instanceof Error ? error.message : "No se pudo generar la evaluación.")
    } finally {
      setGenerating(false)
    }
  }

  const begin = async (quiz: Quiz) => {
    setSolveError(null)
    setResult(null)
    setSolving(true)
    try {
      const attempt = await startAttempt(quiz.id)
      setAnswers({})
      setActive({ quiz, attempt })
      await queryClient.invalidateQueries({ queryKey: ["study-quizzes"] })
    } catch (error) {
      setSolveError(error instanceof Error ? error.message : "No se pudo iniciar el intento.")
    } finally {
      setSolving(false)
    }
  }

  const submit = async () => {
    if (!active) return
    setSolveError(null)
    setSolving(true)
    try {
      const outcome = await submitAttempt(active.attempt.id, answers)
      setResult(outcome)
      await queryClient.invalidateQueries({ queryKey: ["study-quizzes"] })
      await queryClient.invalidateQueries({ queryKey: ["study-stats"] })
    } catch (error) {
      setSolveError(error instanceof Error ? error.message : "No se pudo entregar el intento.")
    } finally {
      setSolving(false)
    }
  }

  const backToList = () => {
    setActive(null)
    setResult(null)
    setSolveError(null)
  }

  return (
    <div className="space-y-6 animate-fade-in">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Evaluaciones</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Cuestionarios generados desde tus documentos con corrección determinista; el desarrollo y
          la revisión de respuestas abiertas quedan marcados para revisión manual (§13.E).
        </p>
      </div>

      {active && !result && (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2 text-base">
              <ClipboardCheck className="h-4 w-4" aria-hidden /> {active.quiz.title}
            </CardTitle>
            <CardDescription>
              Responde y entrega para ver la corrección. Respondidas {answered} de{" "}
              {active.quiz.questions.length}; las preguntas sin responder se califican como incorrectas.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {[...active.quiz.questions]
              .sort((a, b) => a.position - b.position)
              .map((question) => (
                <QuestionCard
                  key={question.id}
                  question={question}
                  answer={answers[question.id] ?? ""}
                  onChange={(value) => setAnswers((previous) => ({ ...previous, [question.id]: value }))}
                />
              ))}
            {solveError && <p className="text-xs text-destructive">{solveError}</p>}
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => void submit()} disabled={solving}>
                {solving && <Loader2 className="h-4 w-4 animate-spin" />}
                Entregar
              </Button>
              <Button variant="outline" size="sm" onClick={backToList} disabled={solving}>
                Cancelar intento
              </Button>
            </div>
          </CardContent>
        </Card>
      )}

      {active && result && (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base">Resultado · {active.quiz.title}</CardTitle>
            <CardDescription>
              Corrección determinista; las preguntas de desarrollo quedan pendientes de revisión manual.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="flex flex-wrap items-center gap-4">
              <p className="text-4xl font-semibold tracking-tight">
                {result.score !== null ? `${result.score}%` : "pendiente de revisión manual"}
              </p>
              <div className="flex flex-col items-start gap-1 text-sm text-muted-foreground">
                <span>
                  {result.correct_count} de {result.total_count} aciertos
                </span>
                {result.needs_manual_review && (
                  <Badge variant="destructive">requiere revisión manual</Badge>
                )}
              </div>
            </div>

            <div className="space-y-3">
              {result.per_question
                .map((questionResult) => ({
                  questionResult,
                  question: active.quiz.questions.find((item) => item.id === questionResult.id) ?? null,
                }))
                .sort((a, b) => (a.question?.position ?? 0) - (b.question?.position ?? 0))
                .map(({ questionResult, question }) => {
                  const pages = refsPages(questionResult.refs)
                  return (
                    <div key={questionResult.id} className="rounded-lg border p-4 text-sm">
                      <div className="mb-2 flex flex-wrap items-center gap-2">
                        {question && <Badge variant="secondary">{typeLabel(question.type)}</Badge>}
                        <ResultBadge
                          correct={questionResult.correct}
                          needsManualReview={questionResult.needs_manual_review}
                        />
                        {questionResult.topic && <Badge variant="muted">{questionResult.topic}</Badge>}
                      </div>
                      <p className="mb-2 whitespace-pre-wrap leading-relaxed">
                        {question?.prompt ?? questionResult.id}
                      </p>
                      <p className="text-xs text-muted-foreground">
                        Tu respuesta:{" "}
                        <span className="text-foreground">{questionResult.given || "—"}</span>
                      </p>
                      {questionResult.explanation && (
                        <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
                          Explicación:{" "}
                          <span className="text-foreground/90">{questionResult.explanation}</span>
                        </p>
                      )}
                      {pages && (
                        <p className="mt-1 text-xs text-muted-foreground">Referencias: {pages}</p>
                      )}
                    </div>
                  )
                })}
            </div>

            <div className="rounded-lg border p-4">
              <p className="mb-2 text-sm font-medium">Temas que necesitan refuerzo</p>
              {result.reinforcement_topics.length === 0 ? (
                <p className="text-sm text-muted-foreground">Sin errores: todo correcto.</p>
              ) : (
                <ul className="space-y-1.5 text-sm">
                  {result.reinforcement_topics.map((entry) => (
                    <li key={entry.topic} className="flex flex-wrap items-center gap-2">
                      <Badge variant="destructive">
                        {entry.errors} {entry.errors === 1 ? "error" : "errores"}
                      </Badge>
                      <span>{entry.topic}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            {solveError && <p className="text-xs text-destructive">{solveError}</p>}
            <Button variant="outline" size="sm" onClick={backToList}>
              Volver a la lista
            </Button>
          </CardContent>
        </Card>
      )}

      {!active && (
        <>
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="flex items-center gap-2 text-base">
                <Sparkles className="h-4 w-4" aria-hidden /> Generar evaluación
              </CardTitle>
              <CardDescription>
                La IA crea las preguntas a partir del contenido del documento; la corrección es
                automática y determinista para los tipos objetivos.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <label htmlFor="quiz-document" className="text-xs text-muted-foreground">
                    Documento
                  </label>
                  <select
                    id="quiz-document"
                    value={documentId}
                    onChange={(event) => setDocumentId(event.target.value)}
                    className={INPUT_CLASS}
                  >
                    <option value="">Elige un documento…</option>
                    {usableDocuments.map((doc) => (
                      <option key={doc.id} value={doc.id}>
                        {doc.title}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="space-y-1.5">
                  <label htmlFor="quiz-count" className="text-xs text-muted-foreground">
                    Número de preguntas
                  </label>
                  <select
                    id="quiz-count"
                    value={count}
                    onChange={(event) => setCount(Number(event.target.value))}
                    className={INPUT_CLASS}
                  >
                    {COUNT_OPTIONS.map((option) => (
                      <option key={option} value={option}>
                        {option} preguntas
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="space-y-1.5">
                <span className="text-xs text-muted-foreground">Tipos de pregunta</span>
                <div className="flex flex-wrap gap-x-4 gap-y-2">
                  {QUESTION_TYPES.map((option) => (
                    <label key={option.value} className="flex cursor-pointer items-center gap-2 text-sm">
                      <input
                        type="checkbox"
                        checked={types.includes(option.value)}
                        onChange={() =>
                          setTypes((previous) =>
                            previous.includes(option.value)
                              ? previous.filter((value) => value !== option.value)
                              : [...previous, option.value]
                          )
                        }
                        className="h-4 w-4 accent-primary"
                      />
                      {option.label}
                    </label>
                  ))}
                </div>
              </div>

              {documentsQuery.isError && (
                <p className="text-xs text-destructive">{documentsQuery.error.message}</p>
              )}
              {usableDocuments.length === 0 && !documentsQuery.isLoading && (
                <p className="text-xs text-muted-foreground">
                  No hay documentos procesados todavía: importa material en la biblioteca y espera a
                  que termine el procesado.
                </p>
              )}
              {generateError && <p className="text-xs text-destructive">{generateError}</p>}
              <Button onClick={() => void generate()} disabled={generating || !documentId}>
                {generating ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
                Generar
              </Button>
            </CardContent>
          </Card>

          <div className="space-y-3">
            <h2 className="text-sm font-medium text-muted-foreground">Tus evaluaciones</h2>
            {quizzesQuery.isError && (
              <p className="text-sm text-destructive">{quizzesQuery.error.message}</p>
            )}
            {quizzesQuery.isLoading && (
              <p className="text-sm text-muted-foreground">Cargando evaluaciones…</p>
            )}
            {!quizzesQuery.isLoading && !quizzesQuery.isError && quizzes.length === 0 && (
              <Card>
                <CardContent className="pt-4 text-sm text-muted-foreground">
                  Aún no hay evaluaciones: genera la primera desde uno de tus documentos.
                </CardContent>
              </Card>
            )}
            <div className="grid gap-3 lg:grid-cols-2">
              {quizzes.map((quiz) => (
                <Card key={quiz.id}>
                  <CardHeader className="pb-3">
                    <CardTitle className="flex flex-wrap items-center gap-2 text-base">
                      <FileText className="h-4 w-4 text-muted-foreground" aria-hidden />
                      {quiz.title}
                      {quiz.source === "ai" && <Badge variant="secondary">IA</Badge>}
                    </CardTitle>
                    {quiz.description && (
                      <CardDescription className="line-clamp-2">{quiz.description}</CardDescription>
                    )}
                  </CardHeader>
                  <CardContent className="flex flex-wrap items-center justify-between gap-2">
                    <p className="text-xs text-muted-foreground">
                      {quiz.questions.length} preguntas ·{" "}
                      {quiz.attempts_count} {quiz.attempts_count === 1 ? "intento" : "intentos"} ·
                      Última nota: {quiz.last_score !== null ? `${quiz.last_score}%` : "—"}
                    </p>
                    <Button variant="outline" size="sm" onClick={() => void begin(quiz)} disabled={solving}>
                      Empezar
                    </Button>
                  </CardContent>
                </Card>
              ))}
            </div>
          </div>
        </>
      )}
    </div>
  )
}
