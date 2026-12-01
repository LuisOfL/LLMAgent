<div align="center">

# LLMAgent

**IDE Agéntico Local con Motor GGUF, Monaco Editor, Pipeline Modular de 5 Servidores MCP y Gestor de Modelos estilo LM Studio**

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![llama.cpp](https://img.shields.io/badge/Engine-llama.cpp%20CUDA%20%2F%20CPU-black)](https://github.com/ggml-org/llama.cpp)
[![Monaco Editor](https://img.shields.io/badge/Editor-Monaco-007ACC?logo=visualstudiocode&logoColor=white)](https://microsoft.github.io/monaco-editor/)

</div>

---

## Instalación rápida desde GitHub (3 comandos)

Los binarios pesados de `llama.cpp` (`engine/`) y los modelos `.gguf` (`models/`) **no se suben a GitHub** (están en `.gitignore`). Al correr `setup.py`, se instala todo automáticamente y **se descarga únicamente 1 modelo GGUF** listo para usar:

```bash
# 1. Clonar el repositorio
git clone https://github.com/LuisOfL/Agent_NorRestriction.git
cd Agent_NorRestriction

# 2. Instalar dependencias, motor llama.cpp (CUDA o CPU auto-detectado) y 1 único modelo GGUF
python setup.py

# 3. Iniciar la aplicación (abre http://127.0.0.1:7860 automáticamente)
python run.py
```

### Opción con entorno virtual aislado (`.venv`)

- **Windows (PowerShell):**
  ```powershell
  git clone https://github.com/LuisOfL/Agent_NorRestriction.git
  cd Agent_NorRestriction
  .\install.ps1
  .\.venv\Scripts\python.exe run.py
  ```
- **Linux / macOS:**
  ```bash
  git clone https://github.com/LuisOfL/Agent_NorRestriction.git
  cd Agent_NorRestriction
  bash install.sh
  .venv/bin/python run.py
  ```

---

## Elegir el único modelo que descarga `setup.py`

Por defecto `python setup.py` descarga **solo 1 modelo** (`qwen2.5-coder-7b`) y no vuelve a descargar nada si ya existe algún `.gguf` en `models/`. Puedes elegir cuál descargar pasando `--model`:

| Comando | Modelo único descargado | Tamaño | Ideal para |
| :--- | :--- | :---: | :--- |
| `python setup.py` | `Qwen 2.5 Coder 7B (Q4_K_M)` | 4.68 GB | Uso general y código (recomendado) |
| `python setup.py --model qwen3-8b` | `Qwen 3 8B Abliterated (IQ4_XS)` | 4.25 GB | 100% en GPU de 6 GB VRAM, sin censura |
| `python setup.py --model deepseek-maple` | `DeepSeek-Coder-V2-Lite MAPLE` | 4.50 GB | MoE ultra rápido en 6 GB VRAM |
| `python setup.py --model llama-3.2-3b` | `Llama 3.2 3B Instruct (Q4_K_M)` | 2.02 GB | PCs ligeras / solo CPU |
| `python setup.py --model qwen2.5-coder-14b` | `Qwen 2.5 Coder 14B (IQ4_XS)` | 7.56 GB | Alta calidad (8+ GB VRAM o híbrido GPU+RAM) |
| `python setup.py --model qwen3-30b-a3b` | `Qwen 3 30B-A3B MoE (Q4_K_M)` | 18.6 GB | Equipos con 24+ GB RAM (3B activos) |
| `python setup.py --no-model` | *(Ninguno — descargar después desde la UI)* | 0 GB | Elegir modelo luego desde el menú **Modelos** |

### Banderas adicionales de `setup.py`

- `python setup.py --cpu` — Fuerza binarios CPU (sin CUDA).
- `python setup.py --cuda` — Fuerza binarios NVIDIA CUDA 12.4.
- `python setup.py --with-playwright` — Instala además Playwright + Chromium Headless para QA visual opcional.
- `python setup.py --clean` — Detiene `llama-server`, limpia `engine/`, `models/` y cachés para poder borrar la carpeta normalmente.

---

## Características principales

- **Editor IDE completo**: Monaco Editor con pestañas, árbol de archivos, terminal integrada, compilador y vista previa web en vivo.
- **Clasificador de Intención de 5 Vías (`core/intent_router.py`)**:
  1. `create_app`: Pipeline modular DAG (`PLAN -> ASSETS -> BUILD nodo-a-nodo -> QA determinista -> WIRING`).
  2. `iterate_app`: Edición incremental quirúrgica sobre repos existentes (`get_repo_skeleton`, `read_symbol`, `patch_symbol`) sin regenerar todo desde cero.
  3. `download_asset`: Descarga directa verificada de assets públicos (`.glb`, imágenes, datasets, PDFs).
  4. `compile_run`: QA estático determinista y ejecución en sandbox (`MCP-EXEC`).
  5. `answer_question`: Respuesta directa rápida del LLM.
- **5 Servidores MCP reales (JSON-RPC 2.0 sobre `stdio`)**: `mcp_arch`, `mcp_ast`, `mcp_assets`, `mcp_exec`, `mcp_runtime_vision` (opcional bajo flag).
- **Contexto 16k–32k con KV `q4_0` + FlashAttention** y contrato explícito de presupuesto de contexto (`core/pipeline/context_budget.py`).
- **Benchmark automatizado de 20 apps**: `python scripts/run_benchmark.py --mode dry-run` (regresión rápida) o `--mode live`.

---

## Estructura del proyecto

```text
LLMAgent/
├── run.py                      # Lanzador principal (http://127.0.0.1:7860)
├── setup.py                    # Instalador 1-clic (pip + llama.cpp + 1 modelo GGUF)
├── install.ps1 / install.sh    # Instaladores rápidos con .venv (Windows / Linux / macOS)
├── server.py                   # Backend FastAPI, SSE, API de workspace y Hub de Modelos
├── mcp_servers.json            # Registro portable de los 5 servidores MCP
├── requirements.txt            # Dependencias Python ligeras
├── core/
│   ├── intent_router.py        # Clasificador de 5 vías (create_app, iterate_app, ...)
│   ├── mcp_orchestrator.py     # Coordinador ligero
│   ├── mcp_client.py           # Cliente JSON-RPC 2.0 (stdio / HTTP)
│   ├── pipeline/               # Módulos desacoplados (planner, builder, verifier, assembler, router, context_budget)
│   ├── cloud_workers.py        # Workers local/nube y extracción de contratos
│   ├── codebase_rag.py         # Indexación vectorial AST y Code GraphRAG
│   └── local_codex_engine.py   # Arquetipos, GBNF y expansión quirúrgica
├── mcp_servers/                # 5 servidores MCP aislados (arch, ast, assets, exec, runtime_vision)
├── benchmarks/                 # Suite de evaluación de 20 apps (app_benchmark_20.json)
├── scripts/                    # run_benchmark.py y download_model.py
├── utils/                      # net_utils.py y engine_runner.py
├── static/                     # Interfaz web (Monaco IDE + Chat Normal)
├── engine/                     # Binarios llama.cpp (ignorados en Git, descargados por setup.py)
└── models/                     # Modelos .gguf locales (ignorados en Git, descargados por setup.py)
```

---

## Requisitos recomendados

- **Python**: 3.10 o superior
- **GPU (recomendado)**: NVIDIA con **6 GB+ VRAM** (CUDA 12.4) — funciona automáticamente en **CPU** si no hay GPU
- **RAM**: 16 GB recomendados
- **Node.js** *(opcional)*: habilita `node --check` automático en `MCP-EXEC`
