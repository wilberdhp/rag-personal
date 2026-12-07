import { create } from "zustand"
import { persist } from "zustand/middleware"

/** Estado global de interfaz (Zustand solo para esto, según especificación). */
type Theme = "dark" | "light"

interface UiState {
  theme: Theme
  /** Panel lateral abierto (overlay móvil) */
  sidebarOpen: boolean
  /** Panel lateral plegado a rail de iconos (escritorio) */
  sidebarCollapsed: boolean
  setTheme: (theme: Theme) => void
  toggleTheme: () => void
  setSidebarOpen: (open: boolean) => void
  toggleSidebarCollapsed: () => void
}

export function applyTheme(theme: Theme) {
  document.documentElement.classList.toggle("dark", theme === "dark")
}

export const useUiStore = create<UiState>()(
  persist(
    (set, get) => ({
      theme: "dark",
      sidebarOpen: false,
      sidebarCollapsed: false,
      setTheme: (theme) => {
        set({ theme })
        applyTheme(theme)
      },
      toggleTheme: () => get().setTheme(get().theme === "dark" ? "light" : "dark"),
      setSidebarOpen: (sidebarOpen) => set({ sidebarOpen }),
      toggleSidebarCollapsed: () =>
        set({ sidebarCollapsed: !get().sidebarCollapsed }),
    }),
    {
      name: "pkai-ui",
      partialize: (state) => ({
        theme: state.theme,
        sidebarCollapsed: state.sidebarCollapsed,
      }),
    }
  )
)

// Aplicar el tema persistido en cuanto se crea el store
applyTheme(useUiStore.getState().theme)
