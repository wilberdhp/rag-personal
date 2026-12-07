import { useMemo, useState } from "react"

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"

import {
  BookOpenCheck,
  ExternalLink,
  FileText,
  FolderCog,
  Link2Off,
  Loader2,
  NotebookPen,
  RefreshCw,
  Save,
  Tags,
  TriangleAlert,
  WandSparkles,
} from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import {
  configureVault,
  createDraftNote,
  getObsidianNote,
  getVaultStatus,
  listObsidianNotes,
  syncVault,
} from "@/lib/api"
import { Markdown } from "@/lib/markdown"
import { cn } from "@/lib/utils"
import type { ObsidianNoteItem, VaultStatus } from "@/types/api"

const STATUS_LABELS: Record<string, string> = {
  pending: "En cola",
  processing: "Procesando",
  processed: "Procesado",
  indexed: "Indexado",
  error: "Error",
}

const STATUS_VARIANT: Record<string, "secondary" | "warning" | "success" | "destructive" | "muted"> = {
  pending: "secondary",
  processing: "warning",
  processed: "secondary",
  indexed: "success",
  error: "destructive",
}

function inputToList(value: string): string[] {
  return value
    .split(",")
    .map((part) => part.trim())
    .filter(Boolean)
}

/** Formulario de configuración de la bóveda (§11: ruta existente + reglas). */
function VaultConfigForm({ onDone }: { onDone: () => void }) {
  const [path, setPath] = useState("")
  const [includeDirs, setIncludeDirs] = useState("")
  const [excludeDirs, setExcludeDirs] = useState(".obsidian, attachments")
  const [draftsDir, setDraftsDir] = useState("04-Notas-IA")
  const [autoSync, setAutoSync] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const submit = async () => {
    if (!path.trim() || busy) return
    setBusy(true)
    setError(null)
    try {
      await configureVault({
        path: path.trim(),
        include_dirs: inputToList(includeDirs),
        exclude_dirs: inputToList(excludeDirs),
        drafts_dir: draftsDir.trim() || "04-Notas-IA",
        auto_sync: autoSync,
      })
      onDone()
    } catch (configureError) {
      setError(configureError instanceof Error ? configureError.message : "No se pudo configurar la bóveda.")
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          <FolderCog className="h-4 w-4" aria-hidden /> Conecta tu bóveda Obsidian
        </CardTitle>
        <CardDescription>
          Ruta de una carpeta existente con notas Markdown (p. ej.{" "}
          <code className="font-mono text-xs">C:\Users\yo\MiConocimiento</code> o{" "}
          <code className="font-mono text-xs">~/Documentos/MiConocimiento</code>). La aplicación
          lee las notas y solo escribe en la carpeta de borradores: nunca modifica tus notas.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <label className="block">
          <span className="text-sm font-medium">Ruta de la bóveda</span>
          <input
            value={path}
            onChange={(event) => setPath(event.target.value)}
            placeholder="/home/usuario/MiConocimiento"
            className="mt-1 w-full rounded-md border bg-card px-3 py-2 font-mono text-sm outline-none focus:ring-1 focus:ring-ring"
            aria-label="Ruta de la bóveda"
          />
        </label>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block">
            <span className="text-sm font-medium">Carpetas a indexar</span>
            <input
              value={includeDirs}
              onChange={(event) => setIncludeDirs(event.target.value)}
              placeholder="vacío = toda la bóveda"
              className="mt-1 w-full rounded-md border bg-card px-3 py-2 text-sm outline-none focus:ring-1 focus:ring-ring"
              aria-label="Carpetas a indexar (separadas por comas)"
            />
          </label>
          <label className="block">
            <span className="text-sm font-medium">Carpetas excluidas</span>
            <input
              value={excludeDirs}
              onChange={(event) => setExcludeDirs(event.target.value)}
              className="mt-1 w-full rounded-md border bg-card px-3 py-2 text-sm outline-none focus:ring-1 focus:ring-ring"
              aria-label="Carpetas excluidas (separadas por comas)"
            />
          </label>
          <label className="block">
            <span className="text-sm font-medium">Carpeta de borradores IA</span>
            <input
              value={draftsDir}
              onChange={(event) => setDraftsDir(event.target.value)}
              className="mt-1 w-full rounded-md border bg-card px-3 py-2 text-sm outline-none focus:ring-1 focus:ring-ring"
              aria-label="Carpeta de borradores de IA"
            />
          </label>
          <label className="flex items-end gap-2 pb-2">
            <input
              type="checkbox"
              checked={autoSync}
              onChange={(event) => setAutoSync(event.target.checked)}
              className="h-4 w-4"
              aria-label="Sincronización automática"
            />
            <span className="text-sm">
              Sincronización automática{" "}
              <span className="text-muted-foreground">(vigilancia por sondeo)</span>
            </span>
          </label>
        </div>
        {error && (
          <p className="flex items-start gap-2 rounded-md border border-destructive/40 bg-destructive/10 p-2.5 text-sm text-destructive">
            <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden /> {error}
          </p>
        )}
        <Button onClick={() => void submit()} disabled={busy || !path.trim()}>
          {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
          Conectar bóveda
        </Button>
      </CardContent>
    </Card>
  )
}

/** Detalle de nota: contenido real, enlaces rotos y apertura en Obsidian. */
function NoteDetailPanel({ documentId, onClose }: { documentId: string; onClose: () => void }) {
  const detail = useQuery({
    queryKey: ["obsidian-note", documentId],
    queryFn: () => getObsidianNote(documentId),
  })

  return (
    <Card className="border-primary/40">
      <CardHeader className="pb-2">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <CardTitle className="text-base">{detail.data?.title ?? "Nota"}</CardTitle>
          <div className="flex items-center gap-2">
            {detail.data && (
              <a
                href={detail.data.obsidian_url}
                className="flex items-center gap-1 rounded-md border px-2 py-1 text-xs hover:bg-accent"
                title="Abrir en Obsidian (protocolo obsidian://open)"
              >
                <ExternalLink className="h-3 w-3" aria-hidden /> Abrir en Obsidian
              </a>
            )}
            <Button variant="outline" size="sm" onClick={onClose}>
              Cerrar
            </Button>
          </div>
        </div>
        {detail.data && (
          <CardDescription className="flex flex-wrap items-center gap-1.5">
            <code className="font-mono text-xs">{detail.data.rel_path}</code>
            {detail.data.broken_links.length > 0 && (
              <Badge variant="destructive">
                <Link2Off className="mr-1 h-3 w-3" aria-hidden />
                {detail.data.broken_links.length} enlace(s) roto(s)
              </Badge>
            )}
          </CardDescription>
        )}
      </CardHeader>
      <CardContent>
        {detail.isLoading ? (
          <p className="flex items-center gap-2 text-sm text-muted-foreground">
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> Leyendo la nota…
          </p>
        ) : detail.data ? (
          <>
            {detail.data.broken_links.length > 0 && (
              <p className="mb-3 text-xs text-warning">
                Destinos sin nota: {detail.data.broken_links.join(", ")}
              </p>
            )}
            <div className="max-h-96 overflow-y-auto rounded-md border bg-background/40 p-3">
              <Markdown text={detail.data.content} />
            </div>
          </>
        ) : (
          <p className="text-sm text-destructive">
            No se pudo leer la nota (¿se movió o borró en la bóveda?). Sincroniza de nuevo.
          </p>
        )}
      </CardContent>
    </Card>
  )
}

/** Creación manual de un borrador de IA (además del botón del chat). */
function DraftCreator() {
  const [title, setTitle] = useState("")
  const [content, setContent] = useState("")
  const [created, setCreated] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const submit = async () => {
    if (!title.trim() || busy) return
    setBusy(true)
    setError(null)
    try {
      const draft = await createDraftNote({ title: title.trim(), content })
      setCreated(draft.rel_path)
      setTitle("")
      setContent("")
    } catch (draftError) {
      setError(draftError instanceof Error ? draftError.message : "No se pudo crear el borrador.")
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="flex items-center gap-2 text-base">
          <WandSparkles className="h-4 w-4" aria-hidden /> Borrador de IA en Obsidian
        </CardTitle>
        <CardDescription>
          Se guarda en <code className="font-mono text-xs">04-Notas-IA</code> con etiqueta{" "}
          <code className="font-mono text-xs">ia/borrador</code>; espera tu revisión y jamás
          sobrescribe notas existentes (§11).
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <input
          value={title}
          onChange={(event) => setTitle(event.target.value)}
          placeholder="Título del borrador"
          className="w-full rounded-md border bg-card px-3 py-2 text-sm outline-none focus:ring-1 focus:ring-ring"
          aria-label="Título del borrador"
        />
        <textarea
          value={content}
          onChange={(event) => setContent(event.target.value)}
          rows={4}
          placeholder="Contenido Markdown del borrador…"
          className="w-full resize-none rounded-md border bg-card px-3 py-2 text-sm outline-none focus:ring-1 focus:ring-ring"
          aria-label="Contenido del borrador"
        />
        {error && <p className="text-sm text-destructive">{error}</p>}
        {created && (
          <p className="text-sm text-success">
            Borrador creado: <code className="font-mono text-xs">{created}</code>
          </p>
        )}
        <Button onClick={() => void submit()} disabled={busy || !title.trim()} size="sm">
          {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <WandSparkles className="h-4 w-4" />}
          Crear borrador
        </Button>
      </CardContent>
    </Card>
  )
}

/** Wiki y conocimientos (Fase 5): integración con la bóveda Obsidian (§11). */
export function KnowledgePage() {
  const queryClient = useQueryClient()
  const status = useQuery({ queryKey: ["obsidian-status"], queryFn: getVaultStatus })
  const notes = useQuery({
    queryKey: ["obsidian-notes"],
    queryFn: () => listObsidianNotes(),
    enabled: status.data?.configured === true,
  })
  const [openNote, setOpenNote] = useState<string | null>(null)
  const [syncError, setSyncError] = useState<string | null>(null)

  const syncMutation = useMutation({
    mutationFn: syncVault,
    onSuccess: () => {
      setSyncError(null)
      queryClient.invalidateQueries({ queryKey: ["obsidian-status"] })
      queryClient.invalidateQueries({ queryKey: ["obsidian-notes"] })
      queryClient.invalidateQueries({ queryKey: ["documents"] })
      queryClient.invalidateQueries({ queryKey: ["system-status"] })
    },
    onError: (syncFail) => {
      setSyncError(syncFail instanceof Error ? syncFail.message : "La sincronización falló.")
    },
  })

  const vault: VaultStatus | undefined = status.data
  const noteItems: ObsidianNoteItem[] = useMemo(() => notes.data ?? [], [notes.data])
  const brokenCount = useMemo(
    () => noteItems.filter((note) => note.broken_links.length > 0).length,
    [noteItems]
  )
  const indexedCount = vault?.note_counts.indexed ?? 0

  const invalidateVault = () => {
    queryClient.invalidateQueries({ queryKey: ["obsidian-status"] })
    queryClient.invalidateQueries({ queryKey: ["obsidian-notes"] })
  }

  return (
    <div className="space-y-6 animate-fade-in">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Wiki y conocimientos</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Tu bóveda Obsidian como wiki personal: notas sincronizadas con frontmatter, etiquetas,
          enlaces internos <code className="font-mono text-xs">[[…]]</code> y borradores de IA.
        </p>
      </div>

      {status.isLoading ? (
        <Card>
          <CardContent className="flex items-center gap-2 p-6 text-sm text-muted-foreground">
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> Comprobando la bóveda…
          </CardContent>
        </Card>
      ) : !vault?.configured ? (
        <VaultConfigForm onDone={invalidateVault} />
      ) : (
        <>
          <Card>
            <CardHeader className="pb-3">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <CardTitle className="flex items-center gap-2 text-base">
                    <BookOpenCheck className="h-4 w-4" aria-hidden /> Bóveda «{vault.name}»
                    {vault.auto_sync && <Badge variant="success">auto-sync</Badge>}
                  </CardTitle>
                  <CardDescription className="flex flex-wrap items-center gap-1.5">
                    <code className="font-mono text-xs">{vault.path}</code>
                    <span>
                      · borradores: <code className="font-mono text-xs">{vault.drafts_dir}</code>
                      {vault.drafts_dir_exists ? "" : " (no existe)"}
                    </span>
                  </CardDescription>
                </div>
                <div className="flex items-center gap-2">
                  <Button
                    size="sm"
                    onClick={() => syncMutation.mutate()}
                    disabled={syncMutation.isPending}
                  >
                    {syncMutation.isPending ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <RefreshCw className="h-4 w-4" />
                    )}
                    Sincronizar ahora
                  </Button>
                  <Button size="sm" variant="outline" onClick={() => queryClient.resetQueries({ queryKey: ["obsidian-status"] })}>
                    <FolderCog className="h-4 w-4" /> Reconfigurar
                  </Button>
                </div>
              </div>
            </CardHeader>
            <CardContent className="space-y-2">
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <Badge variant="muted">{noteItems.length} notas</Badge>
                <Badge variant="success">{indexedCount} indexadas</Badge>
                {(vault.note_counts.pending ?? 0) > 0 && (
                  <Badge variant="secondary">{vault.note_counts.pending} en cola</Badge>
                )}
                {brokenCount > 0 && (
                  <Badge variant="destructive">
                    <Link2Off className="mr-1 h-3 w-3" aria-hidden /> {brokenCount} con enlaces rotos
                  </Badge>
                )}
              </div>
              {vault.last_sync_summary && (
                <p className="text-xs text-muted-foreground">
                  Última sincronización:{" "}
                  {vault.last_sync_at
                    ? new Date(vault.last_sync_at).toLocaleString("es-ES", {
                        dateStyle: "short",
                        timeStyle: "short",
                      })
                    : "—"}{" "}
                  · +{vault.last_sync_summary.added.length} nuevas · ~
                  {vault.last_sync_summary.updated.length} modificadas · -
                  {vault.last_sync_summary.removed.length} eliminadas ·{" "}
                  {vault.last_sync_summary.unchanged} sin cambios
                  {vault.last_sync_summary.skipped_duplicates.length > 0 &&
                    ` · ${vault.last_sync_summary.skipped_duplicates.length} omitidas por duplicado`}
                </p>
              )}
              {!vault.auto_sync && (
                <p className="text-xs text-muted-foreground">
                  La sincronización automática está apagada: pulsa «Sincronizar ahora» o actívala
                  al reconfigurar la bóveda.
                </p>
              )}
              {syncError && (
                <p className="flex items-start gap-2 rounded-md border border-destructive/40 bg-destructive/10 p-2.5 text-sm text-destructive">
                  <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden /> {syncError}
                </p>
              )}
            </CardContent>
          </Card>

          <div className="grid gap-5 lg:grid-cols-[1fr_20rem]">
            <Card>
              <CardHeader className="pb-3">
                <CardTitle className="text-base">
                  Notas de la bóveda{" "}
                  <span className="text-muted-foreground">({noteItems.length})</span>
                </CardTitle>
                <CardDescription>
                  Metadatos leídos del frontmatter YAML; el contenido indexado alimenta el RAG.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-1.5">
                {notes.isLoading ? (
                  <p className="flex items-center gap-2 text-sm text-muted-foreground">
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> Cargando notas…
                  </p>
                ) : noteItems.length === 0 ? (
                  <p className="rounded-md border border-dashed p-4 text-center text-sm text-muted-foreground">
                    Sin notas sincronizadas todavía: pulsa «Sincronizar ahora».
                  </p>
                ) : (
                  noteItems.map((note) => (
                    <div
                      key={note.document_id}
                      className={cn(
                        "rounded-md border px-3 py-2",
                        openNote === note.document_id ? "border-primary/60" : "hover:bg-accent/40"
                      )}
                    >
                      <button
                        type="button"
                        className="flex w-full flex-wrap items-center gap-2 text-left"
                        onClick={() => setOpenNote(openNote === note.document_id ? null : note.document_id)}
                        aria-expanded={openNote === note.document_id}
                      >
                        <NotebookPen className="h-3.5 w-3.5 shrink-0 text-muted-foreground" aria-hidden />
                        <span className="min-w-0 flex-1 truncate text-sm font-medium">
                          {note.title ?? note.rel_path}
                        </span>
                        <Badge variant={STATUS_VARIANT[note.document.status] ?? "muted"}>
                          {STATUS_LABELS[note.document.status] ?? note.document.status}
                        </Badge>
                        {note.broken_links.length > 0 && (
                          <Badge variant="destructive">
                            <Link2Off className="mr-1 h-3 w-3" aria-hidden />
                            {note.broken_links.length}
                          </Badge>
                        )}
                        {note.tags.slice(0, 3).map((tag) => (
                          <Badge key={tag} variant="secondary">
                            <Tags className="mr-1 h-3 w-3" aria-hidden />
                            {tag}
                          </Badge>
                        ))}
                      </button>
                      <p className="mt-1 text-xs text-muted-foreground">
                        <code className="font-mono">{note.rel_path}</code> · {note.links.length}{" "}
                        enlace(s) interno(s)
                        {note.headings.length > 0 && ` · ${note.headings.length} encabezados`}
                      </p>
                    </div>
                  ))
                )}
              </CardContent>
            </Card>

            <div className="space-y-4">
              <DraftCreator />
              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="text-sm">Enlaces internos</CardTitle>
                </CardHeader>
                <CardContent>
                  <p className="text-xs text-muted-foreground">
                    Los <code className="font-mono">[[enlaces]]</code> se resuelven entre notas de
                    la bóveda. Los destinos sin nota se marcan como rotos (§11) para que los
                    revises en Obsidian.
                  </p>
                  {brokenCount === 0 && noteItems.length > 0 && (
                    <p className="mt-2 flex items-center gap-1.5 text-xs text-success">
                      <FileText className="h-3.5 w-3.5" aria-hidden /> Ningún enlace roto detectado.
                    </p>
                  )}
                </CardContent>
              </Card>
            </div>
          </div>

          {openNote && (
            <NoteDetailPanel documentId={openNote} onClose={() => setOpenNote(null)} />
          )}

          <p className="text-xs text-muted-foreground">
            ¿Bóveda distinta? «Reconfigurar» la reemplaza; las notas anteriores de la wiki se
            eliminan de la biblioteca al sincronizar (los archivos de la bóveda jamás se borran).
          </p>
        </>
      )}
    </div>
  )
}
