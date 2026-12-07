import { useEffect, useMemo, useState, type ReactNode } from "react"

import { Check, Loader2, RefreshCw, Save, TriangleAlert } from "lucide-react"

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { ModelStatusRow } from "@/components/model-status"
import { useQuery } from "@tanstack/react-query"

import { useSystemModels, useSystemStatus } from "@/hooks/use-system"
import { getMultimodalProbe, getSettings, putSettings } from "@/lib/api"
import { cn } from "@/lib/utils"

import { MaintenanceCard } from "./maintenance-card"
import type {
  InstalledModel,
  SettingFieldMeta,
  SettingsResponse,
  SettingValue,
} from "@/types/api"

const SECTION_TITLES: Record<SettingFieldMeta["section"], { title: string; description: string }> = {
  modelos: {
    title: "Modelos",
    description:
      "Cambio de modelo, temperatura y contexto. Al guardar se reconstruyen los servicios y el estado se comprueba contra los instalados en Ollama.",
  },
  rag: {
    title: "RAG",
    description:
      "Fragmentación, recuperación, umbral de similitud, búsqueda híbrida (RRF) y límite de contexto. Surte efecto de inmediato.",
  },
  sistema: {
    title: "Servicios locales",
    description:
      "URLs de Ollama y Qdrant. Solo se aceptan servicios locales (127.0.0.1 / localhost) según la política de privacidad (§19).",
  },
  privacidad: {
    title: "Privacidad",
    description:
      "Búsqueda externa (opcional, desactivada por defecto; sin efecto hasta que exista proveedor) y confirmación de operaciones destructivas.",
  },
  multimodal: {
    title: "Multimodal (imágenes y OCR)",
    description:
      "OCR local con tesseract y límites de RAM (§12/§997). El modelo de visión se elige en «Modelos»: si Ollama no lo tiene, la app sigue con OCR y nunca inventa descripciones.",
  },
}

function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="flex flex-wrap items-center justify-between gap-3 border-t py-2.5 first:border-t-0">
      <span className="min-w-0">
        <span className="block text-sm">{label}</span>
        {hint && <span className="block text-xs text-muted-foreground">{hint}</span>}
      </span>
      <span className="flex min-w-0 items-center gap-2">{children}</span>
    </label>
  )
}

const inputClass =
  "w-44 rounded-md border bg-card px-2.5 py-1.5 text-sm outline-none focus:ring-1 focus:ring-ring"

function ModelSelect({
  value,
  installed,
  onChange,
}: {
  value: string
  installed: string[]
  onChange: (next: string) => void
}) {
  const known = installed.includes(value) || value === ""
  return (
    <span className="flex items-center gap-2">
      <select
        value={known ? value : "__custom"}
        onChange={(event) => onChange(event.target.value === "__custom" ? "" : event.target.value)}
        className="w-52 rounded-md border bg-card px-2 py-1.5 text-sm"
        aria-label="Seleccionar modelo instalado"
      >
        <option value="">— sin modelo —</option>
        {installed.map((name) => (
          <option key={name} value={name}>
            {name}
          </option>
        ))}
        {!known && <option value="__custom">personalizado…</option>}
      </select>
      {!known && (
        <input
          value={value}
          onChange={(event) => onChange(event.target.value)}
          placeholder="modelo personalizado"
          className={inputClass}
        />
      )}
    </span>
  )
}

/** Configuración (Fase 4, §20): valores efectivos editables, validados y persistidos. */
export function SettingsPage() {
  const status = useSystemStatus()
  const models = useSystemModels()
  const probe = useQuery({ queryKey: ["multimodal-probe"], queryFn: getMultimodalProbe })
  const [settings, setSettings] = useState<SettingsResponse | null>(null)
  const [draft, setDraft] = useState<Record<string, SettingValue>>({})
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [saved, setSaved] = useState(false)

  useEffect(() => {
    getSettings()
      .then((response) => {
        setSettings(response)
        setDraft(response.values)
      })
      .catch(() => setError("No se pudo cargar la configuración desde la API."))
  }, [])

  const installedNames = useMemo(() => models.data?.installed.map((m) => m.name) ?? [], [models.data])

  const setField = (key: string, value: SettingValue) => {
    setDraft((prev) => ({ ...prev, [key]: value }))
    setSaved(false)
  }

  const save = async () => {
    if (!settings || busy) return
    setBusy(true)
    setError(null)
    setSaved(false)
    try {
      const response = await putSettings(draft)
      setSettings(response)
      setDraft(response.values)
      setSaved(true)
    } catch (saveError) {
      const message =
        saveError instanceof Error ? saveError.message : "No se pudo guardar la configuración."
      setError(message)
    } finally {
      setBusy(false)
    }
  }

  const grouped = useMemo(() => {
    const bySection: Record<SettingFieldMeta["section"], string[]> = {
      modelos: [],
      rag: [],
      sistema: [],
      privacidad: [],
      multimodal: [],
    }
    if (!settings) return bySection
    for (const [key, meta] of Object.entries(settings.meta)) {
      bySection[meta.section].push(key)
    }
    return bySection
  }, [settings])

  const renderField = (key: string) => {
    const meta = settings?.meta[key]
    const value = draft[key]
    if (!meta) return null
    const modelKeys = ["chat_model", "advanced_chat_model", "embedding_model", "vision_model"]
    const input =
      meta.type === "bool" ? (
        <input
          type="checkbox"
          checked={value === true}
          onChange={(event) => setField(key, event.target.checked)}
          className="h-4 w-4"
          aria-label={key}
        />
      ) : modelKeys.includes(key) ? (
        <ModelSelect
          value={String(value ?? "")}
          installed={installedNames}
          onChange={(next) => setField(key, next === "" ? null : next)}
        />
      ) : meta.type === "int" || meta.type === "float" ? (
        <input
          type="number"
          step={meta.type === "float" ? "0.1" : "1"}
          value={String(value ?? "")}
          onChange={(event) =>
            setField(key, meta.type === "float" ? Number(event.target.value) : Number.parseInt(event.target.value, 10))
          }
          className={inputClass}
          aria-label={key}
        />
      ) : (
        <input
          value={String(value ?? "")}
          onChange={(event) => setField(key, event.target.value)}
          className={cn(inputClass, key.includes("prefix") && "w-72 font-mono text-xs")}
          aria-label={key}
        />
      )
    return (
      <Field
        key={key}
        label={key}
        hint={meta.rebuild ? "al guardar se reconstruyen los servicios" : undefined}
      >
        {input}
        {meta.rebuild && <Badge variant="muted">rebuild</Badge>}
      </Field>
    )
  }

  const dirty =
    settings != null &&
    JSON.stringify(Object.keys(settings.values).sort().map((k) => draft[k])) !==
      JSON.stringify(Object.keys(settings.values).sort().map((k) => settings.values[k]))

  return (
    <div className="space-y-6 animate-fade-in">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Configuración</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Valores efectivos (base del <code className="font-mono text-xs">.env</code> + ajustes
            guardados). Se validan contra las mismas restricciones que el entorno y persisten tras
            reiniciar.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {saved && (
            <span className="flex items-center gap-1 text-sm text-success">
              <Check className="h-4 w-4" aria-hidden /> Guardado
            </span>
          )}
          {dirty && !saved && (
            <span className="flex items-center gap-1 text-sm text-muted-foreground">
              <TriangleAlert className="h-4 w-4" aria-hidden /> Cambios sin guardar
            </span>
          )}
          <Button onClick={() => void save()} disabled={busy || !settings} size="sm">
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
            Guardar
          </Button>
        </div>
      </div>

      {error && (
        <p className="flex items-start gap-2 rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive">
          <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden /> {error}
        </p>
      )}

      {!settings ? (
        <Card>
          <CardContent className="flex items-center gap-2 p-6 text-sm text-muted-foreground">
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> Cargando configuración…
          </CardContent>
        </Card>
      ) : (
        <>
          <Card>
            <CardHeader>
              <CardTitle className="text-base">{SECTION_TITLES.modelos.title}</CardTitle>
              <CardDescription>{SECTION_TITLES.modelos.description}</CardDescription>
            </CardHeader>
            <CardContent>
              {grouped.modelos.map(renderField)}
              <div className="mt-3 border-t pt-3">
                {status.data && (
                  <>
                    <ModelStatusRow label="Chat (generación)" model={status.data.models.chat} />
                    <ModelStatusRow label="Chat avanzado (opcional)" model={status.data.models.advanced_chat} />
                    <ModelStatusRow label="Embeddings (RAG)" model={status.data.models.embedding} />
                    <ModelStatusRow label="Visión (multimodal)" model={status.data.models.vision} />
                  </>
                )}
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">{SECTION_TITLES.rag.title}</CardTitle>
              <CardDescription>{SECTION_TITLES.rag.description}</CardDescription>
            </CardHeader>
            <CardContent>{grouped.rag.map(renderField)}</CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">{SECTION_TITLES.sistema.title}</CardTitle>
              <CardDescription>{SECTION_TITLES.sistema.description}</CardDescription>
            </CardHeader>
            <CardContent>
              {grouped.sistema.map(renderField)}
              {status.data && (
                <p className="mt-3 border-t pt-3 text-xs text-muted-foreground">
                  Estado en vivo: Ollama{" "}
                  <Badge variant={status.data.ollama.reachable ? "success" : "destructive"}>
                    {status.data.ollama.reachable ? "conectado" : "sin conexión"}
                  </Badge>{" "}
                  · Qdrant{" "}
                  <Badge variant={status.data.qdrant.reachable ? "success" : "destructive"}>
                    {status.data.qdrant.reachable ? "conectado" : "sin conexión"}
                  </Badge>{" "}
                  · SQLite{" "}
                  <Badge variant={status.data.database.ok ? "success" : "destructive"}>
                    {status.data.database.ok ? "operativa" : "con errores"}
                  </Badge>
                </p>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">{SECTION_TITLES.privacidad.title}</CardTitle>
              <CardDescription>{SECTION_TITLES.privacidad.description}</CardDescription>
            </CardHeader>
            <CardContent>{grouped.privacidad.map(renderField)}</CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">{SECTION_TITLES.multimodal.title}</CardTitle>
              <CardDescription>{SECTION_TITLES.multimodal.description}</CardDescription>
            </CardHeader>
            <CardContent>
              {grouped.multimodal.map(renderField)}
              {probe.data && (
                <div className="mt-3 border-t pt-3 text-xs text-muted-foreground">
                  <p className="font-medium text-foreground/80">Compatibilidad real verificada (§12)</p>
                  <p className="mt-1">
                    Ollama:{" "}
                    {probe.data.ollama_version ? (
                      <Badge variant="success">v{probe.data.ollama_version}</Badge>
                    ) : (
                      <Badge variant="destructive">sin conexión</Badge>
                    )}{" "}
                    · Visión instalada:{" "}
                    {probe.data.vision_models.length > 0 ? (
                      <Badge variant="secondary">{probe.data.vision_models.join(", ")}</Badge>
                    ) : (
                      <Badge variant="muted">ninguna</Badge>
                    )}{" "}
                    · Embeddings:{" "}
                    {probe.data.embed_test_ok ? (
                      <Badge variant="success">verificados (dim {probe.data.embed_dimensions})</Badge>
                    ) : (
                      <Badge variant="muted">sin verificar</Badge>
                    )}
                  </p>
                  {probe.data.notes.map((note) => (
                    <p key={note} className="mt-1">
                      · {note}
                    </p>
                  ))}
                  <p className="mt-1">
                    Estrategia de reserva: {probe.data.fallback_strategy}
                  </p>
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Modelos instalados en Ollama</CardTitle>
              <CardDescription>Detectados en tiempo real; nada se asume.</CardDescription>
            </CardHeader>
            <CardContent>
              {models.data?.ollama_reachable ? (
                <p className="text-sm text-muted-foreground">
                  {models.data.installed.length} modelo(s) instalado(s):{" "}
                  {models.data.installed.map((m) => m.name).join(", ") || "ninguno"}.
                </p>
              ) : (
                <p className="text-sm text-muted-foreground">
                  {models.data?.detail ?? "Ollama no está accesible."} Arranca{" "}
                  <code className="font-mono text-xs">ollama serve</code> y actualiza.
                </p>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Obsidian y almacenamiento</CardTitle>
              <CardDescription>
                La bóveda se configura en{" "}
                <a href="/knowledge" className="underline underline-offset-2">
                  Wiki y conocimientos
                </a>{" "}
                (ruta, carpetas y sincronización automática — Fase 5).
              </CardDescription>
            </CardHeader>
            <CardContent>
              {status.data && (
                <p className="text-sm text-muted-foreground">
                  Directorio de datos:{" "}
                  <code className="font-mono text-xs">{status.data.data_dir}</code> · Base SQLite:{" "}
                  <code className="font-mono text-xs">{status.data.database.path}</code>
                </p>
              )}
              <p className="mt-2 text-xs text-muted-foreground">
                La búsqueda externa permanece desactivada por diseño (§10) y las operaciones
                destructivas piden confirmación en la interfaz.
              </p>
            </CardContent>
          </Card>
        </>
      )}

      <MaintenanceCard />

      <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
        <RefreshCw className="h-3 w-3" aria-hidden /> Los cambios de modelo/URL reconstruyen los
        servicios al instante; los datos y el índice no se destruyen nunca al guardar.
      </p>
      {installedNames.length === 0 && status.data?.ollama.reachable && (
        <p className="text-xs text-warning">
          Ollama está activo pero no tiene modelos instalados: descarga{" "}
          <code className="font-mono text-xs">embeddinggemma</code> y un modelo de chat.
        </p>
      )}
      {models.data && models.data.installed.length > 0 && (
        <p className="sr-only">
          {models.data.installed.map((m: InstalledModel) => m.name).join(", ")}
        </p>
      )}
    </div>
  )
}
