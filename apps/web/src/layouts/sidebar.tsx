import type { LucideIcon } from "lucide-react"
import {
  BarChart3,
  ClipboardCheck,
  FileText,
  FlaskConical,
  GraduationCap,
  Layers,
  LayoutDashboard,
  Library,
  MessagesSquare,
  NotebookPen,
  Route,
  Search,
  Settings,
  Waypoints,
} from "lucide-react"

import { NavLink } from "react-router-dom"

import { cn } from "@/lib/utils"
import { useUiStore } from "@/stores/ui-store"

export interface NavItem {
  to: string
  label: string
  icon: LucideIcon
  /** false → la ruta exacta marca el enlace activo (evita "/" activo siempre) */
  end?: boolean
}

export interface NavSection {
  label: string
  items: NavItem[]
}

/** Menú principal con las 12 secciones de la especificación (§15). */
export const NAV_SECTIONS: NavSection[] = [
  {
    label: "Principal",
    items: [{ to: "/", label: "Dashboard", icon: LayoutDashboard, end: true }],
  },
  {
    label: "Conocimiento",
    items: [
      { to: "/chat", label: "Chat con mi conocimiento", icon: MessagesSquare },
      { to: "/search", label: "Búsqueda global", icon: Search },
      { to: "/library", label: "Biblioteca", icon: Library },
      { to: "/documents", label: "Explorador de documentos", icon: FileText },
      { to: "/knowledge", label: "Wiki y conocimientos", icon: NotebookPen },
      { to: "/graph", label: "Mapa de conocimientos", icon: Waypoints },
    ],
  },
  {
    label: "Estudio",
    items: [
      { to: "/tutor", label: "Tutor de estudio", icon: GraduationCap },
      { to: "/flashcards", label: "Flashcards", icon: Layers },
      { to: "/quizzes", label: "Evaluaciones", icon: ClipboardCheck },
      { to: "/learning-paths", label: "Rutas de aprendizaje", icon: Route },
    ],
  },
  {
    label: "Sistema",
    items: [
      { to: "/eval", label: "Evaluación del RAG", icon: FlaskConical },
      { to: "/stats", label: "Estadísticas", icon: BarChart3 },
      { to: "/settings", label: "Configuración", icon: Settings },
    ],
  },
]

export function findCurrentLabel(pathname: string): string {
  for (const section of NAV_SECTIONS) {
    for (const item of section.items) {
      if (item.to === pathname || (item.to !== "/" && pathname.startsWith(item.to))) {
        return item.label
      }
    }
  }
  return "Personal Knowledge AI"
}

export function Sidebar() {
  const collapsed = useUiStore((state) => state.sidebarCollapsed)

  return (
    <nav className="flex-1 space-y-5 overflow-y-auto px-3 py-4" aria-label="Navegación principal">
      {NAV_SECTIONS.map((section) => (
        <div key={section.label}>
          <p
            className={cn(
              "mb-1.5 px-2.5 text-[11px] font-medium uppercase tracking-wider text-muted-foreground/70",
              collapsed && "md:hidden"
            )}
          >
            {section.label}
          </p>
          <ul className="space-y-0.5">
            {section.items.map((item) => (
              <li key={item.to}>
                <NavLink
                  to={item.to}
                  end={item.end}
                  title={collapsed ? item.label : undefined}
                  className={({ isActive }) =>
                    cn(
                      "flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm text-muted-foreground transition-colors hover:bg-accent hover:text-accent-foreground",
                      isActive && "bg-accent font-medium text-accent-foreground"
                    )
                  }
                >
                  <item.icon className="h-4 w-4 shrink-0" aria-hidden />
                  <span className={cn("truncate", collapsed && "md:hidden")}>{item.label}</span>
                </NavLink>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </nav>
  )
}
