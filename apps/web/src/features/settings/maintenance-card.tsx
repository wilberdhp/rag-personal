import { useQuery, useQueryClient } from "@tanstack/react-query"

import { useState } from "react"

import { Archive, Gauge, HardDriveDownload, Loader2, RotateCcw, ShieldCheck } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import {
  createBackup,
  getMemoryInfo,
  getIndexStatus,
  listBackups,
  listBenchmarks,
  reindexIndexes,
  restoreBackup,
  runBenchmark,
} from "@/lib/api"
import type { BenchmarkOut } from "@/types/api"

/**
 * Mantenimiento (Fase 9, §21/§19): copias de seguridad reales (SQLite +
 * documentos + manifest), restauración con confirmación, reconstrucción de
 * índices, benchmark de latencias y memoria del proceso.
 */
export function MaintenanceCard() {
  const queryClient = useQueryClient()
  const backups = useQuery({ queryKey: ["backups"], queryFn: () => listBackups() })
  const indexes = useQuery({ queryKey: ["index-status"], queryFn: () => getIndexStatus() })
  const memory = useQuery({ queryKey: ["memory-info"], queryFn: () => getMemoryInfo() })
  const benchmarks = useQuery({ queryKey: ["benchmarks"], queryFn: () => listBenchmarks(3) })

  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [confirmRestore, setConfirmRestore] = useState<string | null>(null)

  const run = async (action: () => Promise<string>) => {
    setBusy(true)
    setError(null)
    setMessage(null)
    try {
      setMessage(await action())
    } catch (cardError) {
      setError(cardError instanceof Error ? cardError.message : "La operación falló.")
    } finally {
      setBusy(false)
    }
  }

  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: ["backups"] })
    await queryClient.invalidateQueries({ queryKey: ["index-status"] })
    await queryClient.invalidateQueries({ queryKey: ["memory-info"] })
    await queryClient.invalidateQueries({ queryKey: ["benchmarks"] })
  }

  const latest = (benchmarks.data ?? [])[0] as BenchmarkOut | undefined

  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="flex items-center gap-2 text-base">
          <ShieldCheck className="h-4 w-4" aria-hidden /> Mantenimiento (Fase 9)
        </CardTitle>
        <CardDescription>
          Copias de seguridad reales (base SQLite + documentos + manifest con integridad),
          restauración con confirmación, reconstrucción de índices y mediciones de rendimiento.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4 text-sm">
        {message && <p className="text-xs text-primary">{message}</p>}
        {error && <p className="text-xs text-destructive">{error}</p>}

        {indexes.data && (
          <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
            <Badge variant={indexes.data.fts_consistent ? "secondary" : "destructive"}>
              Índice léxico {indexes.data.fts_consistent ? "consistente" : "inconsistente"}
            </Badge>
            <span>
              {indexes.data.documents} documento(s) · {indexes.data.chunks} fragmento(s) · {indexes.data.fts_rows} entradas FTS
            </span>
          </div>
        )}

        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            variant="outline"
            disabled={busy}
            onClick={() =>
              void run(async () => {
                const created = await createBackup()
                await refresh()
                return `Copia creada: ${created.name} (${created.documents_files} ficheros, integridad ${created.integrity_check}).`
              })
            }
          >
            <Archive className="h-3.5 w-3.5" /> Crear copia ahora
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={busy}
            onClick={() =>
              void run(async () => {
                const result = await reindexIndexes(false)
                await refresh()
                const fts = result.fts as { consistent?: boolean; fts_rows?: number }
                return `Índice léxico reconstruido: ${fts.fts_rows} entradas, consistente=${fts.consistent}. Qdrant: ${
                  (result.qdrant as { note?: string }).note ?? "sin cambios"
                }`
              })
            }
          >
            <RotateCcw className="h-3.5 w-3.5" /> Reconstruir índice léxico
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={busy}
            onClick={() =>
              void run(async () => {
                const result = await runBenchmark(10, 8)
                await refresh()
                return `Benchmark: ${result.queries} consultas · léxica p50 ${result.lexical_p50_ms} ms / p95 ${result.lexical_p95_ms} ms${
                  result.hybrid_available ? ` · híbrida p50 ${result.hybrid_p50_ms} ms` : " · híbrida no disponible"
                }.`
              })
            }
          >
            <Gauge className="h-3.5 w-3.5" /> Medir rendimiento
          </Button>
        </div>

        {latest && (
          <p className="text-xs text-muted-foreground">
            Última medición: {latest.queries} consultas · p50 {latest.lexical_p50_ms} ms · p95 {latest.lexical_p95_ms} ms
            {latest.hybrid_available ? ` · híbrida p50 ${latest.hybrid_p50_ms} ms` : ""}
          </p>
        )}

        <div>
          <p className="text-xs font-semibold">Copias disponibles ({(backups.data ?? []).length})</p>
          {(backups.data ?? []).length === 0 ? (
            <p className="mt-1 text-xs text-muted-foreground">Aún no hay copias de seguridad.</p>
          ) : (
            <ul className="mt-1 space-y-2">
              {(backups.data ?? []).map((backup) => (
                <li key={backup.name} className="flex flex-wrap items-center justify-between gap-2 rounded-md border px-3 py-2">
                  <div className="min-w-0">
                    <p className="truncate text-xs">{backup.name}</p>
                    <p className="text-[10px] text-muted-foreground">
                      {backup.created_at?.slice(0, 19).replace("T", " ") ?? "fecha desconocida"} ·{" "}
                      {Math.round(backup.bytes / 1024)} KB
                      {backup.documents_files !== null && backup.documents_files !== undefined
                        ? ` · ${backup.documents_files} ficheros`
                        : ""}
                      {backup.error ? ` · ${backup.error}` : ""}
                    </p>
                  </div>
                  {confirmRestore === backup.name ? (
                    <div className="flex gap-1.5">
                      <Button
                        size="sm"
                        variant="destructive"
                        disabled={busy}
                        onClick={() =>
                          void run(async () => {
                            const result = await restoreBackup(backup.name)
                            setConfirmRestore(null)
                            await refresh()
                            return `Restaurada ${result.restored}: integridad ${result.integrity_check}, ${result.documents_files} ficheros de documentos.`
                          })
                        }
                      >
                        <HardDriveDownload className="h-3.5 w-3.5" /> Confirmar
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => setConfirmRestore(null)}>
                        Cancelar
                      </Button>
                    </div>
                  ) : (
                    <Button size="sm" variant="ghost" disabled={busy} onClick={() => setConfirmRestore(backup.name)}>
                      Restaurar
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>

        {memory.data && (
          <p className="text-xs text-muted-foreground">
            Memoria del proceso de la API: {memory.data.rss_mb ? `${memory.data.rss_mb} MB` : "no disponible"} ·
            objetos en GC: {memory.data.gc_objects}
            {busy && <Loader2 className="ml-1 inline h-3 w-3 animate-spin" />}
          </p>
        )}
      </CardContent>
    </Card>
  )
}
