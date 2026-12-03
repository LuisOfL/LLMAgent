# -*- coding: utf-8 -*-
"""
core/checkpoint_manager.py — Snapshots y Rollback en 1 clic + Diff para Monaco DiffEditor.
Guarda copias ligeras de archivos de código en `<workspace>/.llmagent_checkpoints/` antes de cada edición.
"""

import difflib
import json
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional


CODE_EXTENSIONS = {
    ".py", ".js", ".ts", ".jsx", ".tsx", ".html", ".htm", ".css", ".scss",
    ".json", ".md", ".txt", ".yml", ".yaml", ".toml", ".sql", ".sh", ".ps1",
}
IGNORED_DIRS = {
    ".git", "__pycache__", "node_modules", ".venv", "venv", ".llmagent_checkpoints",
    ".antigravity_rag", ".audit", "engine", "models",
}
MAX_FILE_BYTES = 512 * 1024  # 512 KB por archivo de texto
MAX_CHECKPOINTS = 25


class CheckpointManager:
    """Gestiona checkpoints locales por workspace para Diff visual y Rollback instantáneo."""

    def __init__(self, workspace_dir: Path):
        self.workspace_dir = workspace_dir.resolve()
        self.store_dir = self.workspace_dir / ".llmagent_checkpoints"

    def _collect_workspace_files(self) -> Dict[str, str]:
        files: Dict[str, str] = {}
        if not self.workspace_dir.exists():
            return files
        for p in sorted(self.workspace_dir.rglob("*")):
            if not p.is_file():
                continue
            rel_parts = p.relative_to(self.workspace_dir).parts
            if any(part in IGNORED_DIRS or part.startswith(".") for part in rel_parts):
                continue
            if p.suffix.lower() not in CODE_EXTENSIONS:
                continue
            try:
                if p.stat().st_size > MAX_FILE_BYTES:
                    continue
                rel = str(p.relative_to(self.workspace_dir)).replace("\\", "/")
                files[rel] = p.read_text(encoding="utf-8", errors="replace")
            except Exception:
                pass
        return files

    def create_checkpoint(self, label: str = "Snapshot automático") -> Dict[str, Any]:
        self.store_dir.mkdir(parents=True, exist_ok=True)
        cp_id = f"cp_{int(time.time())}_{uuid.uuid4().hex[:6]}"
        snapshot = {
            "id": cp_id,
            "label": (label or "Snapshot")[:120],
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "epoch": time.time(),
            "files": self._collect_workspace_files(),
        }
        out_path = self.store_dir / f"{cp_id}.json"
        out_path.write_text(json.dumps(snapshot, ensure_ascii=False), encoding="utf-8")
        self._prune_old()
        return {
            "id": cp_id,
            "label": snapshot["label"],
            "timestamp": snapshot["timestamp"],
            "file_count": len(snapshot["files"]),
            "files": sorted(snapshot["files"].keys()),
        }

    def _prune_old(self):
        if not self.store_dir.exists():
            return
        cps = sorted(self.store_dir.glob("cp_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in cps[MAX_CHECKPOINTS:]:
            try:
                old.unlink()
            except Exception:
                pass

    def _load(self, cp_id: str) -> Optional[Dict[str, Any]]:
        safe_id = Path(cp_id).name
        fp = self.store_dir / f"{safe_id}.json"
        if not fp.exists():
            return None
        try:
            return json.loads(fp.read_text(encoding="utf-8"))
        except Exception:
            return None

    def list_checkpoints(self) -> List[Dict[str, Any]]:
        if not self.store_dir.exists():
            return []
        result: List[Dict[str, Any]] = []
        for fp in sorted(self.store_dir.glob("cp_*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                data = json.loads(fp.read_text(encoding="utf-8"))
                result.append({
                    "id": data["id"],
                    "label": data.get("label", "Snapshot"),
                    "timestamp": data.get("timestamp", ""),
                    "file_count": len(data.get("files") or {}),
                    "files": sorted((data.get("files") or {}).keys()),
                })
            except Exception:
                pass
        return result

    @staticmethod
    def _compute_unified_diff(path: str, old_txt: str, new_txt: str, max_lines: int = 120) -> Dict[str, Any]:
        old_l = old_txt.splitlines()
        new_l = new_txt.splitlines()
        raw = list(difflib.unified_diff(old_l, new_l, fromfile=f"a/{path}", tofile=f"b/{path}", n=2, lineterm=""))
        body = [ln for ln in raw if not ln.startswith(("--- ", "+++ "))]
        added = sum(1 for ln in body if ln.startswith("+") and not ln.startswith("+++"))
        removed = sum(1 for ln in body if ln.startswith("-") and not ln.startswith("---"))
        truncated = len(body) > max_lines
        return {
            "lines_added": added,
            "lines_removed": removed,
            "diff_lines": body[:max_lines],
            "diff_truncated": truncated,
        }

    def get_diff(self, cp_id: str, rel_path: Optional[str] = None) -> Dict[str, Any]:
        snap = self._load(cp_id)
        if not snap:
            return {"success": False, "error": f"Checkpoint '{cp_id}' no encontrado."}
        old_files: Dict[str, str] = snap.get("files") or {}
        cur_files = self._collect_workspace_files()

        if rel_path:
            norm = rel_path.replace("\\", "/").lstrip("/")
            o = old_files.get(norm, "")
            m = cur_files.get(norm, "")
            u = self._compute_unified_diff(norm, o, m)
            return {
                "success": True,
                "checkpoint_id": cp_id,
                "path": norm,
                "original": o,
                "modified": m,
                "changed": o != m,
                **u,
            }

        changed_files: List[Dict[str, Any]] = []
        all_paths = sorted(set(old_files.keys()) | set(cur_files.keys()))
        for p in all_paths:
            o = old_files.get(p, "")
            m = cur_files.get(p, "")
            if o != m:
                u = self._compute_unified_diff(p, o, m)
                changed_files.append({
                    "path": p,
                    "status": "added" if p not in old_files else ("deleted" if p not in cur_files else "modified"),
                    "original": o,
                    "modified": m,
                    **u,
                })
        return {
            "success": True,
            "checkpoint_id": cp_id,
            "label": snap.get("label", ""),
            "timestamp": snap.get("timestamp", ""),
            "changed_files": changed_files,
        }

    def restore_checkpoint(self, cp_id: str, rel_path: Optional[str] = None) -> Dict[str, Any]:
        snap = self._load(cp_id)
        if not snap:
            return {"success": False, "error": f"Checkpoint '{cp_id}' no encontrado."}
        old_files: Dict[str, str] = snap.get("files") or {}
        restored: List[str] = []
        deleted: List[str] = []

        if rel_path:
            norm = rel_path.replace("\\", "/").lstrip("/")
            target = (self.workspace_dir / norm).resolve()
            if not str(target).startswith(str(self.workspace_dir)):
                return {"success": False, "error": "Ruta fuera del workspace."}
            if norm in old_files:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(old_files[norm], encoding="utf-8")
                restored.append(norm)
            elif target.exists():
                target.unlink()
                deleted.append(norm)
            return {"success": True, "restored": restored, "deleted": deleted}

        # Restauración completa del workspace al estado del checkpoint
        cur_files = self._collect_workspace_files()
        for p, content in old_files.items():
            target = (self.workspace_dir / p).resolve()
            if not str(target).startswith(str(self.workspace_dir)):
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            restored.append(p)

        for p in cur_files:
            if p not in old_files:
                target = (self.workspace_dir / p).resolve()
                if str(target).startswith(str(self.workspace_dir)) and target.exists():
                    try:
                        target.unlink()
                        deleted.append(p)
                    except Exception:
                        pass

        return {
            "success": True,
            "checkpoint_id": cp_id,
            "restored": restored,
            "deleted": deleted,
        }
