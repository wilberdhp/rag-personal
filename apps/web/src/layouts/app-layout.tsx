import { Menu, PanelLeftClose, PanelLeftOpen } from "lucide-react"

import { NavLink, Outlet, useLocation } from "react-router-dom"

import { ApiStatusPill } from "@/components/api-status-pill"
import { ThemeToggle } from "@/components/theme-toggle"
import { Button } from "@/components/ui/button"
import { findCurrentLabel, Sidebar } from "@/layouts/sidebar"
import { cn } from "@/lib/utils"
import { useUiStore } from "@/stores/ui-store"

/** Layout principal: sidebar (rail plegable / overlay móvil) + topbar + contenido. */
export function AppLayout() {
  const sidebarOpen = useUiStore((state) => state.sidebarOpen)
  const setSidebarOpen = useUiStore((state) => state.setSidebarOpen)
  const sidebarCollapsed = useUiStore((state) => state.sidebarCollapsed)
  const toggleSidebarCollapsed = useUiStore((state) => state.toggleSidebarCollapsed)
  const location = useLocation()

  return (
    <div className="flex h-screen overflow-hidden">
      {sidebarOpen && (
        <button
          type="button"
          aria-label="Cerrar menú"
          className="fixed inset-0 z-30 bg-black/60 md:hidden"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      <aside
        className={cn(
          "fixed inset-y-0 left-0 z-40 flex w-64 flex-col border-r bg-card transition-transform duration-200",
          "md:static md:translate-x-0",
          sidebarCollapsed ? "md:w-[68px]" : "md:w-64",
          sidebarOpen ? "translate-x-0" : "-translate-x-full"
        )}
      >
        <div
          className={cn(
            "flex h-14 shrink-0 items-center border-b px-4",
            sidebarCollapsed && "md:justify-center md:px-0"
          )}
        >
          <NavLink to="/" className="flex items-center gap-2" onClick={() => setSidebarOpen(false)}>
            <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-primary text-xs font-bold text-primary-foreground">
              PK
            </span>
            <span className={cn("truncate text-sm font-semibold tracking-tight", sidebarCollapsed && "md:hidden")}>
              Personal Knowledge AI
            </span>
          </NavLink>
          <Button
            variant="ghost"
            size="icon"
            className="ml-auto h-8 w-8 md:hidden"
            onClick={() => setSidebarOpen(false)}
            aria-label="Cerrar menú"
          >
            <Menu className="h-4 w-4" />
          </Button>
        </div>

        <Sidebar />
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 shrink-0 items-center gap-2 border-b px-4">
          <Button
            variant="ghost"
            size="icon"
            className="md:hidden"
            onClick={() => setSidebarOpen(true)}
            aria-label="Abrir menú"
          >
            <Menu className="h-5 w-5" />
          </Button>
          <Button
            variant="ghost"
            size="icon"
            className="hidden md:inline-flex"
            onClick={toggleSidebarCollapsed}
            aria-label={sidebarCollapsed ? "Expandir panel lateral" : "Plegar panel lateral"}
          >
            {sidebarCollapsed ? (
              <PanelLeftOpen className="h-4 w-4" />
            ) : (
              <PanelLeftClose className="h-4 w-4" />
            )}
          </Button>
          <h2 className="min-w-0 truncate text-sm font-medium text-muted-foreground">
            {findCurrentLabel(location.pathname)}
          </h2>
          <div className="ml-auto flex items-center gap-2">
            <ApiStatusPill />
            <ThemeToggle />
          </div>
        </header>

        <main className="flex-1 overflow-y-auto">
          <div className="mx-auto w-full max-w-6xl p-4 md:p-6">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  )
}
