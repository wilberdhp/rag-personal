import { useMemo } from "react"

import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { RouterProvider } from "react-router-dom"

import { router } from "@/routes/router"

/**
 * Raíz de la aplicación: TanStack Query para el estado de servidor y el
 * enrutador con el layout principal. El tema se inicializa en el store de UI
 * (importado por el layout) y antes del primer render desde index.html.
 */
export default function App() {
  const queryClient = useMemo(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            refetchOnWindowFocus: false,
            retry: 1,
          },
        },
      }),
    []
  )

  return (
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  )
}
