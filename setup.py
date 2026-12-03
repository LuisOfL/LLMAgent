"""
setup.py - Instalador todo-en-uno para LLMAgent.

Uso tras clonar el repositorio:
    python setup.py
    python run.py

Qué hace automáticamente:
1. Instala las dependencias Python desde requirements.txt.
2. Descarga el motor llama.cpp (llama-server + DLLs CUDA o CPU según tu PC) en engine/.
3. Descarga un modelo GGUF inicial en models/ si aún no tienes ninguno.

Opciones:
    python setup.py --cpu                 # Forzar binarios CPU (sin CUDA)
    python setup.py --cuda                # Forzar binarios CUDA 12.4 (GPU NVIDIA)
    python setup.py --model llama-3.2-3b  # Elegir modelo inicial específico
    python setup.py --no-model            # Omitir descarga de modelo (descargar luego desde la UI)
"""

import argparse
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ENGINE_DIR = BASE_DIR / "engine"
MODELS_DIR = BASE_DIR / "models"
REQ_FILE = BASE_DIR / "requirements.txt"

if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from utils.net_utils import http_get_json, download_file_with_progress

STARTER_MODELS = {
    "qwen2.5-coder-7b": {
        "name": "Qwen 2.5 Coder 7B Instruct (Q4_K_M · 4.68 GB · Recomendado por defecto)",
        "filename": "qwen2.5-coder-7b-instruct-q4_k_m.gguf",
        "url": "https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/resolve/main/qwen2.5-coder-7b-instruct-q4_k_m.gguf",
    },
    "qwen3-8b": {
        "name": "Qwen 3 8B Abliterated (IQ4_XS · 4.25 GB · 100% en GPU 6GB, sin censura)",
        "filename": "mlabonne_Qwen3-8B-abliterated-IQ4_XS.gguf",
        "url": "https://huggingface.co/bartowski/mlabonne_Qwen3-8B-abliterated-GGUF/resolve/main/mlabonne_Qwen3-8B-abliterated-IQ4_XS.gguf",
    },
    "deepseek-maple": {
        "name": "DeepSeek-Coder-V2-Lite MAPLE Sub5GB (4.50 GB · MoE ultra rápido en 6GB VRAM)",
        "filename": "DeepSeek-Coder-V2-Lite-MAPLE-Sub5GB.gguf",
        "url": "https://huggingface.co/AmSach/DeepSeek-Coder-V2-Lite-Instruct-MAPLE-Sub5GB-GGUF/resolve/main/DeepSeek-Coder-V2-Lite-MAPLE-Sub5GB.gguf",
    },
    "llama-3.2-3b": {
        "name": "Llama 3.2 3B Instruct (Q4_K_M · 2.02 GB · Ligero y ultra rápido)",
        "filename": "Llama-3.2-3B-Instruct-Q4_K_M.gguf",
        "url": "https://huggingface.co/bartowski/Llama-3.2-3B-Instruct-GGUF/resolve/main/Llama-3.2-3B-Instruct-Q4_K_M.gguf",
    },
    "qwen2.5-coder-14b": {
        "name": "Qwen 2.5 Coder 14B Abliterated (IQ4_XS · 7.56 GB · Alta calidad 14B)",
        "filename": "Qwen2.5-Coder-14B-Instruct-abliterated-IQ4_XS.gguf",
        "url": "https://huggingface.co/bartowski/Qwen2.5-Coder-14B-Instruct-abliterated-GGUF/resolve/main/Qwen2.5-Coder-14B-Instruct-abliterated-IQ4_XS.gguf",
    },
    "qwen3-30b-a3b": {
        "name": "Qwen 3 30B-A3B MoE (Q4_K_M · 18.6 GB · Ideal >=24 GB RAM, 3B activos)",
        "filename": "Qwen3-30B-A3B-Q4_K_M.gguf",
        "url": "https://huggingface.co/bartowski/Qwen_Qwen3-30B-A3B-GGUF/resolve/main/Qwen_Qwen3-30B-A3B-Q4_K_M.gguf",
    },
}


def has_nvidia_gpu() -> bool:
    try:
        res = subprocess.run(["nvidia-smi"], capture_output=True, timeout=5)
        return res.returncode == 0
    except Exception:
        return False


def has_vulkan_gpu() -> bool:
    """Detecta GPUs AMD Radeon / Intel Arc / Intel Iris / Vulkan compatibles en Windows o Linux."""
    try:
        if platform.system().lower().startswith("win"):
            res = subprocess.run(
                ["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_VideoController).Name"],
                capture_output=True, text=True, timeout=6,
            )
            out = (res.stdout or "").lower()
            return any(k in out for k in ("radeon", "amd", "intel(r) arc", "intel(r) iris", "uhd graphics", "geforce", "rtx"))
        if shutil.which("vulkaninfo"):
            res = subprocess.run(["vulkaninfo", "--summary"], capture_output=True, timeout=5)
            return res.returncode == 0
        return Path("/dev/dri/renderD128").exists()
    except Exception:
        return False


def step_install_requirements(with_playwright: bool = False):
    print("\n=== [1/3] Instalando dependencias Python ===")
    if sys.version_info < (3, 10):
        print(f"[ERROR] Se requiere Python 3.10 o superior (tienes {platform.python_version()}).")
        sys.exit(1)
    if not REQ_FILE.exists():
        print("[!] No se encontró requirements.txt, omitiendo.")
        return
    subprocess.run([sys.executable, "-m", "pip", "install", "--upgrade", "pip"], capture_output=True)
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-r", str(REQ_FILE)])
    print("[OK] Dependencias Python listas.")
    if with_playwright:
        print("[*] Instalando Playwright + Chromium Headless (--with-playwright)...")
        try:
            subprocess.check_call([sys.executable, "-m", "pip", "install", "playwright>=1.45.0"])
            subprocess.check_call([sys.executable, "-m", "playwright", "install", "chromium"])
            print("[OK] Playwright Chromium listo para QA visual opcional.")
        except Exception as e:
            print(f"[!] Aviso: No se pudo instalar Playwright/Chromium ({e}).")


def _extract_archive_flat_to_engine(archive_path: Path):
    """Extrae todos los binarios/DLLs de un .zip o .tar.gz de llama.cpp dentro de engine/ con permisos normales."""
    low = archive_path.name.lower()
    if low.endswith((".tar.gz", ".tgz")):
        with tarfile.open(archive_path, "r:gz") as tf:
            for member in tf.getmembers():
                if not member.isfile():
                    continue
                fname = Path(member.name).name
                if not fname:
                    continue
                target = ENGINE_DIR / fname
                src = tf.extractfile(member)
                if src is not None:
                    with src, open(target, "wb") as dst:
                        shutil.copyfileobj(src, dst)
                    try:
                        os.chmod(target, 0o755 if fname.endswith((".exe", ".dll", ".so", ".dylib")) or fname == "llama-server" else 0o644)
                    except Exception:
                        pass
        return

    with zipfile.ZipFile(archive_path, "r") as zf:
        for member in zf.infolist():
            if member.is_dir():
                continue
            fname = Path(member.filename).name
            if not fname:
                continue
            target = ENGINE_DIR / fname
            with zf.open(member) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
            try:
                os.chmod(target, 0o755 if fname.endswith((".exe", ".dll", ".so", ".dylib")) or fname == "llama-server" else 0o644)
            except Exception:
                pass


def step_clean_installation():
    """Detiene procesos locales de llama-server y limpia binarios, modelos y cachés para poder borrar la carpeta normalmente."""
    print("\n=== Limpiando instalación local de LLMAgent ===")
    if platform.system().lower().startswith("win"):
        subprocess.run(["taskkill", "/F", "/IM", "llama-server.exe"], capture_output=True)
    for rel in (
        ".antigravity_rag", ".audit", ".llmagent_checkpoints", "agent_reports", "__pycache__",
        "core/__pycache__", "core/pipeline/__pycache__",
        "mcp_servers/__pycache__", "utils/__pycache__", "scripts/__pycache__",
    ):
        p = BASE_DIR / rel
        if p.exists():
            shutil.rmtree(p, ignore_errors=True)
    for db_file in (".llmagent_docs.db", ".llmagent_agents.db"):
        fp = BASE_DIR / db_file
        if fp.exists():
            try:
                fp.unlink()
            except Exception:
                pass
    for d in (ENGINE_DIR, MODELS_DIR):
        if d.exists():
            for item in d.iterdir():
                if item.name == ".gitkeep":
                    continue
                try:
                    if item.is_dir():
                        shutil.rmtree(item, ignore_errors=True)
                    else:
                        os.chmod(item, 0o666)
                        item.unlink()
                except Exception:
                    pass
    print("[OK] Procesos detenidos y archivos temporales/binarios limpiados. Ya puedes borrar la carpeta desde el Explorador.")


def step_install_llama_engine(force_mode: str = "auto"):
    print("\n=== [2/3] Verificando motor de inferencia llama.cpp (engine/) ===")
    ENGINE_DIR.mkdir(parents=True, exist_ok=True)
    is_win = platform.system().lower().startswith("win")
    server_bin = ENGINE_DIR / ("llama-server.exe" if is_win else "llama-server")
    if server_bin.exists():
        print(f"[OK] Motor ya instalado: {server_bin}")
        return

    use_cuda = (force_mode == "cuda") or (force_mode == "auto" and is_win and has_nvidia_gpu())
    use_vulkan = (force_mode == "vulkan") or (force_mode == "auto" and not use_cuda and has_vulkan_gpu() and platform.system().lower() != "darwin")
    accel_label = "NVIDIA CUDA 12.4" if use_cuda else ("Vulkan (AMD/Intel/Universal GPU)" if use_vulkan else ("Apple Metal" if platform.system().lower() == "darwin" else "CPU"))
    print(f"[*] Plataforma: {platform.system()} ({platform.machine()}) | Aceleración: {accel_label}")
    print("[*] Consultando releases oficiales de ggml-org/llama.cpp ...")

    # Consultar las últimas 15 releases (evita tags sin binarios como v1.1.0 que a veces marcan 'latest')
    releases_list = http_get_json("https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=15", timeout=25.0)
    if isinstance(releases_list, dict):
        releases_list = [releases_list]

    def _select_assets_for_release(rel_assets):
        chosen = []
        if is_win:
            if use_cuda:
                cuda_bins = []
                for a in rel_assets:
                    n = a.get("name", "").lower()
                    if "cudart" in n or not n.endswith(".zip"):
                        continue
                    m = re.search(r"bin-win-cuda-(?:cu)?([0-9.]+)-x64\.zip$", n)
                    if m:
                        cuda_bins.append((m.group(1), a))
                chosen_cuda = (
                    next(((v, a) for v, a in cuda_bins if v.startswith("12.")), None)
                    or (cuda_bins[-1] if cuda_bins else None)
                )
                if chosen_cuda:
                    c_ver, bin_asset = chosen_cuda
                    chosen.append(bin_asset)
                    cudart_asset = next(
                        (a for a in rel_assets if "cudart" in a.get("name", "").lower() and c_ver in a.get("name", "").lower() and "win" in a.get("name", "").lower() and a.get("name", "").lower().endswith(".zip")),
                        None,
                    )
                    if not cudart_asset:
                        cudart_asset = next(
                            (a for a in rel_assets if "cudart" in a.get("name", "").lower() and "win" in a.get("name", "").lower() and "x64" in a.get("name", "").lower() and a.get("name", "").lower().endswith(".zip")),
                            None,
                        )
                    if cudart_asset:
                        chosen.append(cudart_asset)
            elif use_vulkan:
                vk_asset = next((a for a in rel_assets if "bin-win-vulkan-x64" in a.get("name", "").lower() and a.get("name", "").lower().endswith(".zip")), None)
                if vk_asset:
                    chosen.append(vk_asset)
            if not chosen:
                vk_fallback = next((a for a in rel_assets if "bin-win-vulkan-x64" in a.get("name", "").lower() and a.get("name", "").lower().endswith(".zip")), None)
                cpu_asset = next((a for a in rel_assets if "bin-win-cpu-x64" in a.get("name", "").lower() and a.get("name", "").lower().endswith(".zip")), None)
                any_win_x64 = next((a for a in rel_assets if "bin-win-" in a.get("name", "").lower() and "x64" in a.get("name", "").lower() and "cudart" not in a.get("name", "").lower() and a.get("name", "").lower().endswith(".zip")), None)
                chosen_fb = vk_fallback if (use_cuda and vk_fallback) else (cpu_asset or vk_fallback or any_win_x64)
                if chosen_fb:
                    chosen.append(chosen_fb)
        elif platform.system().lower() == "darwin":
            mac_asset = next((a for a in rel_assets if "bin-macos-arm64" in a.get("name", "").lower() and a.get("name", "").lower().endswith((".zip", ".tar.gz"))), None)
            if mac_asset:
                chosen.append(mac_asset)
        else:
            if use_vulkan:
                vk_lin = next((a for a in rel_assets if "bin-ubuntu-vulkan-x64" in a.get("name", "").lower() and a.get("name", "").lower().endswith((".zip", ".tar.gz"))), None)
                if vk_lin:
                    chosen.append(vk_lin)
            if not chosen:
                lin_asset = next((a for a in rel_assets if "bin-ubuntu-x64" in a.get("name", "").lower() and a.get("name", "").lower().endswith((".zip", ".tar.gz"))), None)
                if lin_asset:
                    chosen.append(lin_asset)
        return chosen

    tag = "unknown"
    to_download = []
    for rel in releases_list:
        rel_assets = rel.get("assets") or []
        if not rel_assets:
            continue
        candidate = _select_assets_for_release(rel_assets)
        if candidate:
            tag = rel.get("tag_name", "latest")
            to_download = candidate
            break

    print(f"[*] Release con binarios seleccionada: {tag}")

    if not to_download:
        print("[!] No se encontró un paquete precompilado compatible en GitHub Releases.")
        print("    Descárgalo manualmente desde https://github.com/ggml-org/llama.cpp/releases y descomprímelo en engine/.")
        return

    tmp_dir = ENGINE_DIR / "_tmp_setup"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    try:
        for asset in to_download:
            a_name = asset["name"]
            a_url = asset["browser_download_url"]
            archive_file = tmp_dir / a_name
            download_file_with_progress(a_url, archive_file, label=a_name)
            print(f"[*] Extrayendo {a_name} en engine/ ...")
            _extract_archive_flat_to_engine(archive_file)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    if not server_bin.exists():
        print(f"[ERROR] Tras extraer la release {tag}, no se encontró {server_bin.name} en engine/.")
        print("        Descarga manualmente el .zip de llama.cpp (ej. bin-win-cuda o bin-win-vulkan) en engine/.")
        sys.exit(1)

    if not is_win and server_bin.exists():
        os.chmod(server_bin, 0o755)
    print(f"[OK] Motor llama.cpp listo en: {ENGINE_DIR}")


def step_install_starter_model(model_key: str = "qwen2.5-coder-7b", skip_model: bool = False):
    print("\n=== [3/3] Verificando modelo GGUF inicial (models/) ===")
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    if skip_model:
        print("[*] Descarga de modelo omitida (--no-model). Puedes descargar modelos luego desde el botón 'Modelos' en la UI.")
        return

    existing = [f for f in MODELS_DIR.glob("*.gguf") if "mmproj" not in f.name.lower()]
    if existing:
        print(f"[OK] Ya tienes {len(existing)} modelo(s) GGUF instalados: {', '.join(f.name for f in existing)}")
        return

    chosen = STARTER_MODELS.get(model_key, STARTER_MODELS["qwen2.5-coder-7b"])
    print(f"[*] Modelo seleccionado: {chosen['name']}")
    dest = MODELS_DIR / chosen["filename"]
    download_file_with_progress(chosen["url"], dest, label=chosen["filename"])
    print("[OK] Modelo inicial listo.")


def main():
    parser = argparse.ArgumentParser(description="Instalador automático de LLMAgent (dependencias + llama.cpp + modelo GGUF).")
    parser.add_argument("--cpu", action="store_true", help="Forzar descarga del motor llama.cpp solo CPU.")
    parser.add_argument("--cuda", action="store_true", help="Forzar descarga del motor llama.cpp con CUDA 12.4 (NVIDIA).")
    parser.add_argument("--vulkan", action="store_true", help="Forzar descarga del motor llama.cpp con Vulkan (AMD Radeon / Intel Arc / Universal).")
    parser.add_argument("--model", choices=list(STARTER_MODELS.keys()), default="qwen2.5-coder-7b", help="Modelo GGUF inicial a descargar.")
    parser.add_argument("--no-model", action="store_true", help="No descargar modelo ahora (se puede descargar desde la UI).")
    parser.add_argument("--with-playwright", action="store_true", help="Instalar también Playwright + Chromium Headless (opcional).")
    parser.add_argument("--clean", action="store_true", help="Detiene llama-server y limpia engine/, models/ y cachés para desinstalar.")
    args = parser.parse_args()

    if args.clean:
        step_clean_installation()
        return

    print("=" * 68)
    print("  LLMAGENT — INSTALADOR AUTOMÁTICO PARA GITHUB")
    print("=" * 68)

    force_mode = "cpu" if args.cpu else ("cuda" if args.cuda else ("vulkan" if args.vulkan else "auto"))
    step_install_requirements(with_playwright=args.with_playwright)
    step_install_llama_engine(force_mode=force_mode)
    step_install_starter_model(model_key=args.model, skip_model=args.no_model)

    print("\n" + "=" * 68)
    print("  [LISTO] Instalación completada.")
    print("  Inicia la aplicación ejecutando:  python run.py")
    print("=" * 68 + "\n")


if __name__ == "__main__":
    main()
