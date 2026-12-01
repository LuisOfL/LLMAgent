# Instalador rápido de LLMAgent para Windows PowerShell
# Uso: .\install.ps1   (o: .\install.ps1 --model qwen3-8b)
param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$SetupArgs
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path ".venv")) {
    Write-Host "[*] Creando entorno virtual .venv..." -ForegroundColor Cyan
    python -m venv .venv
}

$VenvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
Write-Host "[*] Ejecutando setup.py (dependencias + llama.cpp + 1 modelo GGUF)..." -ForegroundColor Cyan
& $VenvPython setup.py @SetupArgs

Write-Host "`n[LISTO] Para iniciar LLMAgent ejecuta:" -ForegroundColor Green
Write-Host "  .\.venv\Scripts\python.exe run.py`n" -ForegroundColor Yellow
