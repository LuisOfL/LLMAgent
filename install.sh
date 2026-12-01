#!/usr/bin/env bash
# Instalador rápido de LLMAgent para Linux / macOS
# Uso: bash install.sh   (o: bash install.sh --model qwen3-8b)
set -e

if [ ! -d ".venv" ]; then
    echo "[*] Creando entorno virtual .venv..."
    python3 -m venv .venv
fi

echo "[*] Ejecutando setup.py (dependencias + llama.cpp + 1 modelo GGUF)..."
.venv/bin/python setup.py "$@"

echo ""
echo "[LISTO] Para iniciar LLMAgent ejecuta:"
echo "  .venv/bin/python run.py"
echo ""
