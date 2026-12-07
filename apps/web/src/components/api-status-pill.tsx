import { useHealth } from "@/hooks/use-system"
import { cn } from "@/lib/utils"

/** Indicador de conexión con la API local (sondeo cada 15 s). */
export function ApiStatusPill() {
  const { data, isLoading, isError } = useHealth()

  const label = isError
    ? "API sin conexión"
    : isLoading
      ? "Conectando…"
      : "API local"
  const color = isError
    ? "bg-destructive"
    : isLoading
      ? "bg-warning"
      : "bg-success"

  return (
    <span
      className="inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs text-muted-foreground"
      title={isError ? "Arranca el backend: npm run dev:api" : `Backend en ${data?.status ?? "…"} · v${data?.app_version ?? ""}`}
    >
      <span className={cn("h-2 w-2 rounded-full", color, !isError && !isLoading && "animate-pulse")} aria-hidden />
      {label}
    </span>
  )
}
