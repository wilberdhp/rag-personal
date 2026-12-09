# Guía de instalación en Linux

Guía completa para dejar Personal Knowledge AI funcionando en Linux (aplicable también a macOS con
variaciones mínimas). Al terminar podrás abrir la interfaz en http://127.0.0.1:5173 y ver el estado
de todos los servicios.

## 1. Requisitos previos

- **Python ≥ 3.10**: `python3 --version` (en Ubuntu/Debian: `sudo apt install python3 python3-venv python3-pip`).
- **Node.js ≥ 20**: `node --version` (recomendado vía [nvm](https://github.com/nvm-sh/nvm): `nvm install 20`).
- **Docker con Compose**: `docker compose version`.
- **Git** para versionar tu copia.

## 2. Obtener el proyecto

```bash
cd ~/proyectos            # tu carpeta de proyectos
# coloca aquí la carpeta personal-knowledge-ai (o clona tu repositorio)
cd personal-knowledge-ai
git init                  # si aún no es un repositorio
```

## 3. Qdrant (base vectorial)

```bash
docker compose -f infrastructure/compose.yaml up -d
curl http://127.0.0.1:6333/healthz     # → {"status":"ok"} (o versiones antiguas: GET /)
```

Los datos se guardan en el volumen Docker `qdrant_storage` y sobreviven a reinicios. El servicio
solo está accesible en `127.0.0.1` (no se publica en la red local).

Para detenerlo: `docker compose -f infrastructure/compose.yaml down`.

## 4. Ollama (inferencia local)

```bash
# Instalación oficial (Linux)
curl -fsSL https://ollama.com/install.sh | sh

# Servicio (el instalador suele dejarlo como servicio systemd; si no)
ollama serve &

# Comprobar
curl http://127.0.0.1:11434/api/version
```

### Descargar los modelos

Los nombres por defecto de la configuración son `gemma4:12b` (chat), `gemma4:26b` (avanzado,
opcional) y `embeddinggemma` (embeddings). **Comprueba qué etiquetas existen y cuáles prefieres**
con `ollama list` tras descargarlas; el tamaño del modelo de chat debe caber en tu RAM/VRAM
(GTX 1650 con 4 GB: usa variantes cuantizadas pequeñas o modelos de 4-8B).

```bash
ollama pull gemma4:12b        # ajusta la etiqueta a la que exista realmente
ollama pull embeddinggemma
ollama list                   # ver los nombres exactos instalados
```

> La aplicación **no asume** que los modelos estén instalados: los detecta mediante la API de
> Ollama y los muestra como *No instalado* / *Sin comprobar* según el estado real.

## 5. Configuración del backend

```bash
cd services/api
cp .env.example .env
# Edita .env si necesitas cambiar rutas (PKAI_DATA_DIR puede apuntar fuera del repo)
# o los nombres de modelos según tu `ollama list`.
cd ../..
```

### Opcional: Docling como procesador PDF principal

La extracción de PDF funciona por defecto con PyMuPDF (ligero, incluido). Si quieres el
procesamiento con Docling (mejor con tablas y estructura compleja; descarga torch):

```bash
cd services/api
.venv/bin/pip install -e ".[docling]"
cd ../..
```

La biblioteca usa Docling automáticamente cuando está instalado; con PyMuPDF conserva además el
número de página exacto por fragmento (citas con página).

## 6. Arrancar el backend

```bash
npm run dev:api        # crea .venv, instala dependencias, aplica migraciones y arranca uvicorn en 127.0.0.1:8000
```

Comprobaciones:

```bash
curl http://127.0.0.1:8000/api/v1/health
curl http://127.0.0.1:8000/api/v1/system/status
# Documentación interactiva: abre http://127.0.0.1:8000/docs
```

## 7. Arrancar el frontend

En otra terminal:

```bash
npm run dev:web        # instala node_modules y arranca Vite en 127.0.0.1:5173
```

Abre **http://127.0.0.1:5173**. Criterio de éxito de las Fases 1 y 2:

- La pill del topbar muestra **API local** en verde.
- Tarjeta **Base de datos** en verde (SQLite operativa).
- **Ollama** y **Qdrant** en verde si ambos servicios están arrancados; si no, en rojo con el
  comando de arranque sugerido — eso es el comportamiento de degradación previsto.
- **Configuración** muestra tus valores reales y la tabla de modelos instalados.
- **Búsqueda global**: busca términos de tus documentos; con Ollama caído muestra el aviso honesto
  y sigue por la vía léxica (BM25).
- **Chat (RAG)**: pregunta en modo Biblioteca sobre un documento indexado; verá «Fuentes
  recuperadas: n», la respuesta en streaming con citas [1] [2]… y, sin evidencia, el mensaje
  explícito de que no encontró fuentes (sin llamar al modelo).
- Los modelos necesarios para el RAG completo: `ollama pull embeddinggemma` y tu modelo de chat
  (p. ej. `gemma4:12b`); sin ellos, la indexación queda «pendiente» y el chat informa del modelo
  que falta. También puedes seleccionar los modelos desde **Configuración** sin tocar el `.env`.
- **Configuración** (Fase 4): cambia valores (p. ej. `retrieval_top_k`), guarda y recarga; el
  ajuste persiste tras reiniciar. Una URL externa (no localhost) se rechaza con un aviso.
- **Wiki y conocimientos** (Fase 5): conecta tu bóveda Obsidian (ruta existente), pulsa
  «Sincronizar ahora» y revisa las notas sincronizadas; crea un borrador desde el chat con
  «Borrador en Obsidian» y comprueba el archivo en `04-Notas-IA/` de tu bóveda.
- **Mantenimiento y evaluación** (Fase 9): en Configuración, la tarjeta
  «Mantenimiento (Fase 9)» crea y restaura copias de seguridad, reconstruye el índice
  léxico y mide latencias reales; en «Evaluación del RAG» defines casos con su fuente
  esperada y obtienes hit@k, MRR y precisión de citas sobre recuperación real. El runbook
  completo está en `docs/operations.md`.
- **Mapa de conocimientos** (Fase 8): abre «Mapa de conocimientos» para ver el grafo con el
  origen de cada relación; crea conceptos y relaciones manuales, genera sugerencias con IA y
  apruébalas o recházalas desde el panel. Las sugerencias se apoyan en co-ocurrencia real en
  tus fragmentos (con evidencia), nunca solo en similitud vectorial.
- **Plataforma de estudio** (Fase 7): marca temas como completados en el explorador, crea
  flashcards y repásalas con Otra vez/Duro/Bien/Fácil (SM-2), genera una evaluación desde un
  documento o pide al tutor una explicación paso a paso. La generación con IA requiere Ollama
  con el modelo de chat instalado; el repaso, los temas y las rutas manuales funcionan sin él.
- **Multimodal** (Fase 6): sube imágenes o PDFs escaneados y revisa la galería del
  explorador (OCR, página y coordenadas). Requisitos locales: `tesseract` instalado
  (`apt install tesseract-ocr tesseract-ocr-spa` para español) y, para descripciones
  visuales, un modelo de visión en Ollama (`ollama pull gemma3:4b`) elegido en
  Configuración → Modelos → vision_model; sin él, todo sigue funcionando con OCR.
- **Biblioteca**: arrastra un PDF o un `.md`; en unos segundos pasa a *Procesado* y al expandirlo
  se ven sus fragmentos con capítulo/páginas. Subir el mismo archivo dos veces muestra el aviso
  de duplicado (SHA-256).

## 8. Problemas frecuentes

| Síntoma | Causa probable | Solución |
| --- | --- | --- |
| Pill roja "API sin conexión" | Backend no arrancado | `npm run dev:api` y mira el log |
| `Errno 98 address already in use` | Puerto 8000 ocupado | `PKAI_PORT=8001 npm run dev:api` (y `VITE_API_URL` en el frontend) |
| `Warning: Invalid hook call … more than one copy of React` | Dos copias físicas de React (instalación antigua dentro de `apps/web` junto a la del workspace) o caché de prebundle de Vite obsoleta | Desde la raíz: `npm run clean && npm install` y arrancar de nuevo; si persiste, regenerar el prebundle una vez con `npm run dev:web -- --force`. Las instalaciones siempre desde la raíz (el workspace hoísta a `node_modules/`) |
| Ollama "Sin conexión" | Servicio parado | `ollama serve` (o `systemctl start ollama`) |
| Qdrant "Sin conexión" | Contenedor parado | `docker compose -f infrastructure/compose.yaml up -d` |
| Modelo marcado "No instalado" | Etiqueta distinta en `ollama list` | Ajusta `PKAI_CHAT_MODEL` / `PKAI_EMBEDDING_MODEL` en `services/api/.env` |
| CORS bloqueado | Frontend en otro puerto | Añade el origen a `PKAI_CORS_ORIGINS` y reinicia el backend |
| Importación rechazada | Formato no soportado en Fase 2 / tamaño / duplicado | Solo PDF y Markdown; revisa el mensaje del panel de importación |
| Documento en "Error" al procesar | PDF dañado o protegido | El mensaje del detalle lo explica; corrige el archivo y usa «Reintentar» |
| API en Docker: Ollama "Sin conexión" | Ollama solo escucha en `127.0.0.1` y el contenedor llega por el bridge | Override de systemd con `OLLAMA_HOST=0.0.0.0` (§10.1) y `systemctl restart ollama` |
| API en Docker: `connection refused` a Ollama | Firewall (ufw/firewalld) bloquea el tráfico del bridge de Docker hacia el host | Permite 11434 desde los bridges: `sudo ufw allow in on br-+ to any port 11434 proto tcp` |
| Compose aborta: `PKAI_VAULT_PATH` requerido | Falta `infrastructure/.env` o la variable está vacía | `cp infrastructure/.env.example infrastructure/.env` y define tu ruta absoluta |

## 9. Detener todo

- Backend / frontend: `Ctrl+C` en su terminal.
- Qdrant: `docker compose -f infrastructure/compose.yaml down` (los datos del índice se conservan).

## 10. Ejecución con Docker (pila completa)

Alternativa a las secciones 3-7: **UI, API y Qdrant** corren en contenedores; Ollama y tu bóveda
de Obsidian siguen en tu PC. Requiere Docker Engine con el plugin Compose
(`docker compose version`).

### 10.1 Ollama accesible desde los contenedores (solo la primera vez)

El contenedor llega al host por la interfaz del bridge, no por loopback: Ollama debe escuchar en
`0.0.0.0` (por defecto solo atiende `127.0.0.1`):

```bash
sudo systemctl edit ollama
# añade estas líneas y guarda:
#   [Service]
#   Environment="OLLAMA_HOST=0.0.0.0"
sudo systemctl restart ollama
```

Los modelos que ya tengas descargados (`ollama list`) se usan tal cual: **Ollama no se
contenedoriza**, conserva su GPU y su almacenamiento. Si usas firewall, permite el puerto 11434
desde los bridges de Docker (ver §8).

### 10.2 Arranque de la pila

```bash
# Ruta ABSOLUTA de tu bóveda en infrastructure/.env (usa $HOME, no ~)
cp infrastructure/.env.example infrastructure/.env
nano infrastructure/.env            # PKAI_VAULT_PATH=$HOME/Obsidian/MiVault

# Construir y levantar (web + api + qdrant)
docker compose -f infrastructure/compose.yaml up -d --build
```

- **UI**: http://127.0.0.1:8080 — nginx sirve la SPA y reenvía `/api/v1` al backend (sin CORS y
  con soporte de streaming para el chat).
- **API**: http://127.0.0.1:8000 (Swagger en `/docs`). Al arrancar crea los directorios de datos
  y aplica las migraciones Alembic automáticamente.
- **Qdrant**: http://127.0.0.1:6333 (solo localhost, como en modo nativo).

### 10.3 Conectar tu bóveda de Obsidian

La carpeta del host se monta **solo lectura** en `/data/vault` del contenedor. Con la pila
arriba, conecta la bóveda desde la UI (**Wiki → conectar**) usando la ruta `/data/vault`: la app
indexa y sincroniza tus notas reales sin riesgo de modificarlas. Si además quieres que escriba
sus borradores IA en `04-Notas-IA/` de la bóveda, cambia `:ro` por `:rw` en
`infrastructure/compose.yaml` y recrea el servicio (`up -d --force-recreate api`).

### 10.4 Datos, actualización y parada

- Los datos de la app (SQLite, PDFs procesados, imágenes) viven en el volumen `pkai_data`; el
  índice vectorial en `qdrant_storage`. Ambos sobreviven a `down`/`up`. **`down -v` los borra.**
- Tras cambios de código: `docker compose -f infrastructure/compose.yaml up -d --build`.
- Logs y parada: `docker compose -f infrastructure/compose.yaml logs -f api` / `... down`.
- Los ajustes de modelos (`PKAI_CHAT_MODEL`, etc.) se fijan en el bloque `environment:` del
  servicio `api` en `infrastructure/compose.yaml` (el contenedor no lee `services/api/.env`).
