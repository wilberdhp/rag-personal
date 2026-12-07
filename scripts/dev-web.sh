#!/usr/bin/env bash
# Arranca el frontend Vite en 127.0.0.1:5173 (el backend debe estar en el 8000).
# Uso: bash scripts/dev-web.sh   (o desde la raíz: npm run dev:web)
set -euo pipefail
cd "$(dirname "$0")/../apps/web"

if [ ! -d node_modules ]; then
  echo "[pkai] Instalando dependencias de npm…"
  npm install --no-audit --no-fund
fi

exec npm run dev
