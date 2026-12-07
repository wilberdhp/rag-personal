#!/usr/bin/env bash
# Arranca el backend FastAPI en 127.0.0.1:8000 con recarga en caliente.
# Uso: bash scripts/dev-api.sh   (o desde la raíz: npm run dev:api)
set -euo pipefail
cd "$(dirname "$0")/../services/api"

if [ ! -d .venv ]; then
  echo "[pkai] Creando entorno virtual e instalando dependencias…"
  python3 -m venv .venv
  .venv/bin/pip install --quiet --upgrade pip
  .venv/bin/pip install --quiet -e ".[dev]"
fi

exec .venv/bin/uvicorn app.main:app --reload \
  --host "${PKAI_HOST:-127.0.0.1}" --port "${PKAI_PORT:-8000}"
