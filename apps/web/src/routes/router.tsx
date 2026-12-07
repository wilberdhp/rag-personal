import { createBrowserRouter } from "react-router-dom"

import { AppLayout } from "@/layouts/app-layout"
import { ChatPage } from "@/features/chat/chat-page"
import { DashboardPage } from "@/features/dashboard/dashboard-page"
import { DocumentsPage } from "@/features/documents/documents-page"
import { FlashcardsPage } from "@/features/flashcards/flashcards-page"
import { KnowledgeGraphPage } from "@/features/knowledge-graph/knowledge-graph-page"
import { KnowledgePage } from "@/features/obsidian/knowledge-page"
import { LearningPathsPage } from "@/features/learning-paths/learning-paths-page"
import { LibraryPage } from "@/features/library/library-page"
import { QuizzesPage } from "@/features/quizzes/quizzes-page"
import { SearchPage } from "@/features/search/search-page"
import { RagEvalPage } from "@/features/rag-eval/rag-eval-page"
import { SettingsPage } from "@/features/settings/settings-page"
import { StatsPage } from "@/features/stats/stats-page"
import { TutorPage } from "@/features/study/tutor-page"

function NotFound() {
  return (
    <div className="mx-auto flex max-w-md flex-col items-center gap-3 py-24 text-center">
      <p className="text-6xl font-semibold tracking-tight text-muted-foreground/40">404</p>
      <p className="text-sm text-muted-foreground">Esta sección no existe en Personal Knowledge AI.</p>
      <a href="/" className="text-sm font-medium text-foreground underline underline-offset-4">
        Volver al Dashboard
      </a>
    </div>
  )
}

export const router = createBrowserRouter([
  {
    element: <AppLayout />,
    children: [
      { path: "/", element: <DashboardPage /> },
      { path: "/chat", element: <ChatPage /> },
      { path: "/search", element: <SearchPage /> },
      { path: "/library", element: <LibraryPage /> },
      { path: "/documents", element: <DocumentsPage /> },
      { path: "/knowledge", element: <KnowledgePage /> },
      { path: "/graph", element: <KnowledgeGraphPage /> },
      { path: "/tutor", element: <TutorPage /> },
      { path: "/flashcards", element: <FlashcardsPage /> },
      { path: "/quizzes", element: <QuizzesPage /> },
      { path: "/learning-paths", element: <LearningPathsPage /> },
      { path: "/stats", element: <StatsPage /> },
      { path: "/settings", element: <SettingsPage /> },
      { path: "/eval", element: <RagEvalPage /> },
      { path: "*", element: <NotFound /> },
    ],
  },
])
