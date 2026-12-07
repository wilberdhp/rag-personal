/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** URL base de la API local; por defecto http://127.0.0.1:8000/api/v1 */
  readonly VITE_API_URL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
