import { useQuery } from "@tanstack/react-query"

import { api } from "@/lib/api"

/** Salud de la API: sondeo ligero cada 15 s para la pill del topbar. */
export function useHealth() {
  return useQuery({
    queryKey: ["health"],
    queryFn: api.health,
    refetchInterval: 15_000,
    retry: 1,
    staleTime: 10_000,
  })
}

/** Estado completo del sistema (servicios + modelos) cada 30 s. */
export function useSystemStatus() {
  return useQuery({
    queryKey: ["system-status"],
    queryFn: api.systemStatus,
    refetchInterval: 30_000,
    retry: 1,
    staleTime: 20_000,
  })
}

/** Modelos instalados en Ollama cada 60 s. */
export function useSystemModels() {
  return useQuery({
    queryKey: ["system-models"],
    queryFn: api.systemModels,
    refetchInterval: 60_000,
    retry: 1,
    staleTime: 30_000,
  })
}
