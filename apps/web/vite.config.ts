import { fileURLToPath, URL } from "node:url"

import react from "@vitejs/plugin-react"
import { defineConfig } from "vite"

// El backend debe estar en 127.0.0.1:8000 (ver services/api/.env.example).
// VITE_API_URL permite apuntar a otra URL sin recompilar.
export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
    // Garantía de una única copia de React en tiempo de resolución: si el
    // árbol contiene react/react-dom en más de un sitio (p. ej. un
    // node_modules antiguo dentro de apps/web junto al del workspace raíz),
    // Vite usaría dos copias y React fallaría con «Invalid hook call» al
    // renderizar providers como QueryClientProvider.
    dedupe: ["react", "react-dom"],
  },
  server: {
    host: "127.0.0.1",
    port: 5173,
  },
})
