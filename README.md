<div align="center">

# LLMAgent

**IDE Agéntico Local con Motor GGUF, Monaco Editor, Diff/Rollback estilo Antigravity, Live Preview, RAG de Documentos SQLite y Pipeline Modular de 5 Servidores MCP**

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![llama.cpp](https://img.shields.io/badge/Engine-llama.cpp%20CUDA%20%2F%20Vulkan%20%2F%20Metal%20%2F%20CPU-black)](https://github.com/ggml-org/llama.cpp)
[![Monaco Editor](https://img.shields.io/badge/Editor-Monaco-007ACC?logo=visualstudiocode&logoColor=white)](https://microsoft.github.io/monaco-editor/)

</div>

---

## Instalación rápida desde GitHub (3 comandos)

Los binarios pesados (`engine/`) y los modelos `.gguf` (`models/`) **no se suben a GitHub**. `setup.py` detecta automáticamente tu GPU (**NVIDIA CUDA 12.4**, **AMD/Intel Vulkan**, **Apple Metal** o **CPU**), instala las dependencias y descarga **únicamente 1 modelo GGUF**:

```bash
# 1. Clonar el repositorio
git clone https://github.com/LuisOfL/LLMAgent.git
cd LLMAgent

# 2. Instalar dependencias, motor llama.cpp (auto-GPU) y 1 único modelo GGUF
python setup.py

# 3. Iniciar la aplicación (abre http://127.0.0.1:7860 automáticamente)
python run.py
```

### Opción con entorno virtual aislado (`.venv`)

- **Windows (PowerShell):**
  ```powershell
  git clone https://github.com/LuisOfL/LLMAgent.git
  cd LLMAgent
  .\install.ps1
  .\.venv\Scripts\python.exe run.py
  ```
- **Linux / macOS:**
  ```bash
  git clone https://github.com/LuisOfL/LLMAgent.git
  cd LLMAgent
  bash install.sh
  .venv/bin/python run.py
  ```

---

## Elegir el único modelo inicial de `setup.py`

| Comando | Modelo único descargado | Tamaño | Ideal para |
| :--- | :--- | :---: | :--- |
| `python setup.py` | `Qwen 2.5 Coder 7B (Q4_K_M)` | 4.68 GB | Uso general y código (recomendado) |
| `python setup.py --model qwen3-8b` | `Qwen 3 8B Abliterated (IQ4_XS)` | 4.25 GB | 100% en GPU 6 GB VRAM, sin censura |
| `python setup.py --model deepseek-maple` | `DeepSeek-Coder-V2-Lite MAPLE` | 4.50 GB | MoE ultra rápido en 6 GB VRAM |
| `python setup.py --model llama-3.2-3b` | `Llama 3.2 3B Instruct (Q4_K_M)` | 2.02 GB | PCs ligeras (8 GB RAM) / solo CPU |
| `python setup.py --model qwen2.5-coder-14b` | `Qwen 2.5 Coder 14B (IQ4_XS)` | 7.56 GB | Alta calidad (8+ GB VRAM o híbrido) |
| `python setup.py --model qwen3-30b-a3b` | `Qwen 3 30B-A3B MoE (Q4_K_M)` | 18.6 GB | Equipos 24+ GB RAM (3B activos) |
| `python setup.py --no-model` | *(Ninguno — bajar luego desde la UI)* | 0 GB | Elegir modelo en el botón **Modelos** |

### Opciones de hardware y mantenimiento

- `python setup.py --cuda` / `--vulkan` / `--cpu` — Fuerza aceleración NVIDIA CUDA, AMD/Intel Vulkan o CPU.
- `python setup.py --with-playwright` — Instala Playwright + Chromium Headless (opcional para QA visual).
- `python setup.py --clean` — Detiene `llama-server` y limpia `engine/`, `models/`, bases SQLite y cachés para desinstalar.

---

## Funcionalidades clave

- **Editor IDE + Diff/Rollback estilo Antigravity**: Monaco Editor, Diff inline `+N / -M` dentro del chat, `Diff Monaco` lado a lado y **↩ Revertir** en 1 clic por archivo o turno completo (`core/checkpoint_manager.py`).
- **Parcheo quirúrgico `SEARCH/REPLACE` + Clasificador de 5 vías** (`create_app`, `iterate_app`, `download_asset`, `compile_run`, `answer_question`) con protección contra sobrescritura destructiva.
- **Live App Preview con auto-arranque** (`core/preview_runtime.py`): levanta `server.py`/`main.py` o servidor estático, captura `Traceback`/HTTP 500 y permite auto-reparar en 1 clic.
- **RAG Universal de Documentos en SQLite** (`core/doc_rag.py`): sube PDF, DOCX, CSV, MD o TXT sin Docker ni PostgreSQL, con citas exactas de archivo y página.
- **Agentes con Memoria Persistente y Tareas Programadas** (`core/custom_agents.py`): crea agentes personalizados y prográmalos en segundo plano con exportación a Markdown, PDF o Word.
- **5 Servidores MCP reales (`stdio` JSON-RPC 2.0)**: `mcp_arch`, `mcp_ast`, `mcp_assets`, `mcp_exec`, `mcp_runtime_vision` + Benchmark de 20 apps (`python scripts/run_benchmark.py --mode dry-run`).

---

## Estructura ordenada del proyecto

```text
LLMAgent/
├── run.py                          # Lanzador principal (http://127.0.0.1:7860)
├── setup.py                        # Instalador universal (pip + llama.cpp CUDA/Vulkan/Metal/CPU + 1 GGUF)
├── install.ps1 / install.sh        # Instaladores rápidos con .venv (Windows / Linux / macOS)
├── server.py                       # Backend FastAPI, SSE, Checkpoints, Live Preview, Docs RAG y Agentes
├── mcp_servers.json                # Registro portable de los 5 servidores MCP
├── requirements.txt                # Dependencias Python
├── Dockerfile                      # Contenedor opcional
├── core/
│   ├── intent_router.py            # Clasificador de intención de 5 vías
│   ├── mcp_orchestrator.py         # Coordinador ligero sobre core/pipeline/
│   ├── mcp_client.py               # Cliente JSON-RPC 2.0 (stdio / HTTP)
│   ├── pipeline/                   # planner, builder (SEARCH/REPLACE), verifier, assembler, router, context_budget
│   ├── checkpoint_manager.py       # Snapshots, Diff unificado (+N/-M) y Rollback en 1 clic
│   ├── preview_runtime.py          # Auto-arranque de apps web y captura de errores
│   ├── doc_rag.py                  # RAG de documentos PDF/DOCX/CSV/MD en SQLite
│   ├── custom_agents.py            # Agentes con memoria persistente y scheduler local
│   ├── cloud_workers.py            # Workers local/nube y contratos AST/DOM
│   ├── codebase_rag.py             # Indexación vectorial AST y Code GraphRAG
│   ├── local_codex_engine.py       # Arquetipos, GBNF y expansión quirúrgica
│   ├── mcp_agent_engine.py         # Herramientas MCP y descargador universal
│   ├── cybersecurity_kg.py         # Base de conocimiento técnico
│   └── terminal_engine.py          # Terminal integrada
├── mcp_servers/                    # 5 servidores MCP aislados (arch, ast, assets, exec, runtime_vision)
├── static/                         # UI web responsiva (index.html, style.css, app.js, pro_features.js, chat.*)
├── scripts/                        # run_benchmark.py y download_model.py
├── benchmarks/                     # Suite de evaluación de 20 apps (app_benchmark_20.json)
├── docs/                           # Documentación (LLMAgent_Arquitectura.pdf)
├── utils/                          # net_utils.py y engine_runner.py
├── engine/                         # Binarios llama.cpp (ignorados en Git, descargados por setup.py)
└── models/                         # Modelos .gguf locales (ignorados en Git, descargados por setup.py)
```
