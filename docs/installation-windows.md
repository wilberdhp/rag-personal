# Guía de configuración en Windows

Personal Knowledge AI se desarrolla sobre Linux pero funciona en Windows con Docker Desktop,
Ollama para Windows y Python/Node nativos. Todo sigue enlazado a `127.0.0.1`.

## 1. Requisitos previos

1. **Python ≥ 3.10** — instalador de [python.org](https://www.python.org/downloads/).
   ⚠️ Marca **"Add python.exe to PATH"** durante la instalación.
2. **Node.js ≥ 20 LTS** — instalador de [nodejs.org](https://nodejs.org/) (o `winget install OpenJS.NodeJS.LTS`).
3. **Docker Desktop** — [docker.com](https://www.docker.com/products/docker-desktop/), con el
   backend WSL2 activado; arráncalo antes de usar Compose.
4. **Ollama para Windows** — instalador de [ollama.com/download](https://ollama.com/download);
   se queda como servicio en segundo plano (`127.0.0.1:11434`).

Comprobación en PowerShell:

```powershell
python --version; node --version; docker compose version; ollama --version
```

## 2. Obtener el proyecto

```powershell
cd C:\Users\<tu-usuario>\Proyectos
# coloca aquí la carpeta personal-knowledge-ai
cd personal-knowledge-ai
git init
```

## 3. Qdrant

```powershell
docker compose -f infrastructure/compose.yaml up -d
curl.exe http://127.0.0.1:6333/healthz
```

## 4. Modelos de Ollama

```powershell
ollama pull gemma4:12b       # usa la etiqueta real que prefieras
ollama pull embeddinggemma
ollama list
```

Ajusta `PKAI_CHAT_MODEL`, `PKAI_ADVANCED_CHAT_MODEL` y `PKAI_EMBEDDING_MODEL` al paso 5 para que
coincidan con `ollama list`.

## 5. Configuración del backend

```powershell
cd services\api
Copy-Item .env.example .env
notepad .env          # ajusta modelos y, si quieres, PKAI_DATA_DIR (p. ej. D:\pkai-data)
cd ..\..
```

## 6. Arrancar el backend

PowerShell no ejecuta los `.sh` de `scripts/`; usa los comandos directamente:

```powershell
cd services\api
python -m venv .venv
.\.venv\Scripts\pip install -e ".[dev]"
.\.venv\Scripts\uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Comprueba http://127.0.0.1:8000/docs y `curl.exe http://127.0.0.1:8000/api/v1/health`.

## 7. Arrancar el frontend

Otra terminal de PowerShell:

```powershell
cd apps\web
npm install
npm run dev
```

Abre **http://127.0.0.1:5173** y verifica el mismo criterio de éxito que en Linux: pill verde
*API local*, SQLite operativa y Ollama/Qdrant en verde si están arrancados.

## 8. Notas específicas de Windows

- **Rutas**: la configuración usa `pathlib` y funciona igual con `C:\...`; en `.env` escribe las
  rutas de Windows normales (`PKAI_DATA_DIR=D:\pkai-data`).
- **Firewall**: Windows puede pedir permiso la primera vez; concede acceso solo en redes privadas.
  Los servicios escuchan en `127.0.0.1`, así que no queda expuesto nada a la red.
- **Rendimiento (WSL2)**: Docker Desktop reserva memoria en WSL; con 32 GB de RAM basta el ajuste
  por defecto. Si afinas, crea `%USERPROFILE%\.wslconfig` con `memory=8GB`.
- **Scripts opcionales**: si usas Git Bash o WSL, los `scripts/*.sh` funcionan tal cual.

## 9. Detener todo

- Backend / frontend: `Ctrl+C`.
- Ollama: cierra el proceso desde la bandeja del sistema.
- Qdrant: `docker compose -f infrastructure/compose.yaml down`.
