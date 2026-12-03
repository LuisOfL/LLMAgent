# -*- coding: utf-8 -*-
"""
core/preview_runtime.py — Live App Preview con auto-arranque de backend Python o servidor estático
y captura de logs/errores en tiempo real para auto-reparación.
"""

import functools
import http.server
import os
import re
import socket
import socketserver
import subprocess
import sys
import threading
import time
import urllib.request
from collections import deque
from pathlib import Path
from typing import Any, Dict, List, Optional


class _QuietPreviewHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def _find_free_port(start: int = 8100, end: int = 8250) -> int:
    for port in range(start, end):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return 8199


def _detect_backend_entrypoint(ws: Path) -> Optional[Path]:
    for name in ("server.py", "app.py", "main.py"):
        p = ws / name
        if p.exists() and p.is_file():
            txt = p.read_text(encoding="utf-8", errors="replace")
            if any(k in txt for k in ("FastAPI", "uvicorn", "HTTPServer", "TCPServer", "Flask", "SimpleHTTPRequestHandler")):
                return p
    return None


def _detect_declared_port(py_txt: str) -> int:
    for pat in (
        r"port\s*=\s*(\d{4,5})",
        r"HTTPServer\s*\(\s*\([^,]+,\s*(\d{4,5})\s*\)",
        r"TCPServer\s*\(\s*\([^,]+,\s*(\d{4,5})\s*\)",
        r"\bPORT\s*=\s*(\d{4,5})",
    ):
        m = re.search(pat, py_txt)
        if m:
            p = int(m.group(1))
            if 1024 <= p <= 65535 and p != 7860:
                return p
    return 8000


class PreviewRuntimeManager:
    """Gestiona un único servidor de vista previa vivo (backend Python real o estático)."""

    def __init__(self):
        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen] = None
        self._httpd: Optional[socketserver.TCPServer] = None
        self._mode: str = "stopped"
        self._url: str = ""
        self._port: int = 0
        self._workspace: str = ""
        self._entrypoint: str = ""
        self._logs: deque = deque(maxlen=120)
        self._errors: deque = deque(maxlen=40)

    def _stream_pipe(self, pipe, is_err: bool):
        try:
            for line in iter(pipe.readline, ""):
                clean = line.rstrip()
                if not clean:
                    continue
                self._logs.append(clean)
                if is_err or any(tok in clean for tok in ("Traceback", "Error:", "Exception", "500 Internal Server Error", "ModuleNotFoundError")):
                    self._errors.append(clean)
        except Exception:
            pass

    def stop(self) -> Dict[str, Any]:
        with self._lock:
            if self._proc is not None:
                try:
                    self._proc.terminate()
                    self._proc.wait(timeout=3)
                except Exception:
                    try:
                        self._proc.kill()
                    except Exception:
                        pass
                self._proc = None
            if self._httpd is not None:
                try:
                    self._httpd.shutdown()
                    self._httpd.server_close()
                except Exception:
                    pass
                self._httpd = None
            self._mode = "stopped"
            self._url = ""
            self._port = 0
            self._entrypoint = ""
        return {"success": True, "mode": "stopped"}

    def start(self, workspace_dir: Path) -> Dict[str, Any]:
        self.stop()
        ws = workspace_dir.resolve()
        self._logs.clear()
        self._errors.clear()

        backend_fp = _detect_backend_entrypoint(ws)
        if backend_fp:
            txt = backend_fp.read_text(encoding="utf-8", errors="replace")
            port = _detect_declared_port(txt)
            env = os.environ.copy()
            env["PYTHONIOENCODING"] = "utf-8"
            proc = subprocess.Popen(
                [sys.executable, str(backend_fp)],
                cwd=str(ws),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            threading.Thread(target=self._stream_pipe, args=(proc.stdout, False), daemon=True).start()
            threading.Thread(target=self._stream_pipe, args=(proc.stderr, True), daemon=True).start()

            url = f"http://127.0.0.1:{port}/"
            ready = False
            t0 = time.time()
            while time.time() - t0 < 8.0:
                if proc.poll() is not None:
                    break
                try:
                    with urllib.request.urlopen(url, timeout=1.5) as resp:
                        if resp.status < 500:
                            ready = True
                            break
                except Exception:
                    time.sleep(0.45)

            with self._lock:
                self._proc = proc
                self._mode = "backend_python"
                self._url = url
                self._port = port
                self._workspace = str(ws)
                self._entrypoint = backend_fp.name

            if proc.poll() is not None and not ready:
                err_tail = "\n".join(list(self._errors)[-15:]) or "\n".join(list(self._logs)[-15:])
                return {
                    "success": False,
                    "mode": "backend_python",
                    "entrypoint": backend_fp.name,
                    "error": f"El backend `{backend_fp.name}` falló al arrancar (exit={proc.returncode}).",
                    "stderr": err_tail,
                    "url": "",
                }

            return {
                "success": True,
                "mode": "backend_python",
                "entrypoint": backend_fp.name,
                "url": url,
                "port": port,
                "ready": ready,
                "logs": list(self._logs)[-20:],
            }

        # Fallback: servidor HTTP estático para index.html
        if not (ws / "index.html").exists():
            return {"success": False, "error": "No se encontró `server.py`/`main.py` ni `index.html` en el workspace."}

        port = _find_free_port()
        handler = functools.partial(_QuietPreviewHandler, directory=str(ws))
        httpd = socketserver.TCPServer(("127.0.0.1", port), handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{port}/index.html"
        with self._lock:
            self._httpd = httpd
            self._mode = "static_http"
            self._url = url
            self._port = port
            self._workspace = str(ws)
            self._entrypoint = "index.html"
        return {
            "success": True,
            "mode": "static_http",
            "entrypoint": "index.html",
            "url": url,
            "port": port,
            "ready": True,
            "logs": [f"Servidor estático activo en {url}"],
        }

    def record_client_error(self, error_text: str):
        if error_text and error_text.strip():
            self._errors.append(f"[BROWSER] {error_text.strip()[:500]}")

    def status(self) -> Dict[str, Any]:
        with self._lock:
            alive = False
            if self._proc is not None:
                alive = self._proc.poll() is None
            elif self._httpd is not None:
                alive = True
            return {
                "running": alive,
                "mode": self._mode if alive else "stopped",
                "url": self._url if alive else "",
                "port": self._port if alive else 0,
                "entrypoint": self._entrypoint,
                "logs": list(self._logs)[-25:],
                "errors": list(self._errors)[-15:],
            }


preview_runtime_manager = PreviewRuntimeManager()
