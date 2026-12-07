#!/usr/bin/env bash
# Ejecuta las pruebas del backend con pytest.
# Uso: bash scripts/test-api.sh   (o desde la raíz: npm run test:api)
set -euo pipefail
cd "$(dirname "$0")/../services/api"

if [ ! -d .venv ]; then
  echo "[pkai] Creando entorno virtual e instalando dependencias…"
  python3 -m venv .venv
  .venv/bin/pip install --quiet --upgrade pip
  .venv/bin/pip install --quiet -e ".[dev]"
fi

exec .venv/bin/pytest "$@"
