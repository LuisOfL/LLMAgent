# -*- coding: utf-8 -*-
"""
core/custom_agents.py — Agentes personalizados con memoria persistente y tareas programadas locales (costo $0).
Persiste en SQLite (`.llmagent_agents.db`) y ejecuta reportes Markdown/PDF/DOCX o auditorías en segundo plano.
"""

import json
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional


DEFAULT_AGENTS = [
    {
        "id": "agent_auditor_py",
        "name": "Auditor Python",
        "role": "Auditoría estática y seguridad de código",
        "system_prompt": "Eres un auditor senior de Python. Analiza el estado del workspace, detecta bugs, malas prácticas y riesgos de seguridad, y entrega un reporte claro con acciones concretas.",
        "task_prompt": "Revisa los archivos principales del proyecto y genera un informe ejecutivo de calidad y mejoras prioritarias.",
        "memory_notes": "Recordar priorizar bugs de runtime, imports rotos y fugas de credenciales.",
        "output_format": "markdown",
        "schedule_minutes": 0,
        "enabled": False,
    },
    {
        "id": "agent_log_analyst",
        "name": "Analista de Logs",
        "role": "Diagnóstico de errores y trazas",
        "system_prompt": "Eres un ingeniero SRE especialista en diagnóstico de logs. Resume errores críticos, causas raíz y pasos de remediación.",
        "task_prompt": "Analiza los logs recientes del sistema o proyecto y resume las incidencias detectadas.",
        "memory_notes": "Clasificar incidencias por severidad: Crítico, Alto, Medio.",
        "output_format": "pdf",
        "schedule_minutes": 0,
        "enabled": False,
    },
    {
        "id": "agent_daily_summary",
        "name": "Resumen Diario",
        "role": "Reporte ejecutivo de avances",
        "system_prompt": "Eres un Tech Lead que redacta resúmenes ejecutivos concisos del progreso del proyecto y próximos pasos.",
        "task_prompt": "Genera un resumen estructurado del estado actual del repositorio y próximos pasos recomendados.",
        "memory_notes": "Mantener formato ejecutivo breve con viñetas.",
        "output_format": "docx",
        "schedule_minutes": 0,
        "enabled": False,
    },
]


def _export_report_file(reports_dir: Path, agent_name: str, content: str, fmt: str) -> Optional[str]:
    reports_dir.mkdir(parents=True, exist_ok=True)
    safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in agent_name.lower()).strip("_") or "agent"
    ts = time.strftime("%Y%m%d_%H%M%S")

    if fmt == "pdf":
        try:
            from reportlab.lib.pagesizes import letter
            from reportlab.pdfgen import canvas
            out = reports_dir / f"{safe_name}_{ts}.pdf"
            c = canvas.Canvas(str(out), pagesize=letter)
            y = 750
            c.setFont("Helvetica-Bold", 13)
            c.drawString(42, y, f"Reporte de Agente: {agent_name} ({time.strftime('%Y-%m-%d %H:%M')})")
            y -= 24
            c.setFont("Helvetica", 9.5)
            for raw_line in content.splitlines():
                for i in range(0, max(1, len(raw_line)), 92):
                    chunk = raw_line[i : i + 92]
                    if y < 48:
                        c.showPage()
                        y = 750
                        c.setFont("Helvetica", 9.5)
                    c.drawString(42, y, chunk)
                    y -= 13
            c.save()
            return str(out)
        except Exception:
            pass

    if fmt == "docx":
        try:
            import docx
            out = reports_dir / f"{safe_name}_{ts}.docx"
            doc = docx.Document()
            doc.add_heading(f"Reporte de Agente: {agent_name}", level=1)
            doc.add_paragraph(f"Generado: {time.strftime('%Y-%m-%d %H:%M:%S')}")
            for line in content.splitlines():
                doc.add_paragraph(line)
            doc.save(str(out))
            return str(out)
        except Exception:
            pass

    out = reports_dir / f"{safe_name}_{ts}.md"
    out.write_text(f"# Reporte: {agent_name}\n\n{content}\n", encoding="utf-8")
    return str(out)


class CustomAgentManager:
    """Gestiona agentes con memoria persistente y un planificador ligero en segundo plano."""

    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()
        self._scheduler_started = False
        self._stop_event = threading.Event()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(str(self.db_path))
        try:
            yield conn
        finally:
            conn.close()

    def _init_db(self):
        with self._connect() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS custom_agents (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    role TEXT,
                    system_prompt TEXT NOT NULL,
                    task_prompt TEXT NOT NULL,
                    memory_notes TEXT DEFAULT '',
                    output_format TEXT DEFAULT 'markdown',
                    schedule_minutes INTEGER DEFAULT 0,
                    enabled INTEGER DEFAULT 0,
                    last_run_epoch REAL DEFAULT 0,
                    last_run_str TEXT DEFAULT '',
                    last_result TEXT DEFAULT '',
                    last_report_path TEXT DEFAULT ''
                )
            """)
            count = conn.execute("SELECT COUNT(*) FROM custom_agents").fetchone()[0]
            if count == 0:
                for ag in DEFAULT_AGENTS:
                    conn.execute(
                        """INSERT INTO custom_agents
                        (id, name, role, system_prompt, task_prompt, memory_notes, output_format, schedule_minutes, enabled)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            ag["id"], ag["name"], ag["role"], ag["system_prompt"],
                            ag["task_prompt"], ag["memory_notes"], ag["output_format"],
                            ag["schedule_minutes"], 1 if ag["enabled"] else 0,
                        ),
                    )
            conn.commit()

    def list_agents(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            cur = conn.execute(
                "SELECT id, name, role, system_prompt, task_prompt, memory_notes, output_format, schedule_minutes, enabled, last_run_str, last_result, last_report_path FROM custom_agents ORDER BY name ASC"
            )
            return [
                {
                    "id": r[0], "name": r[1], "role": r[2], "system_prompt": r[3],
                    "task_prompt": r[4], "memory_notes": r[5], "output_format": r[6],
                    "schedule_minutes": r[7], "enabled": bool(r[8]),
                    "last_run": r[9], "last_result": r[10], "last_report_path": r[11],
                }
                for r in cur.fetchall()
            ]

    def get_agent(self, agent_id: str) -> Optional[Dict[str, Any]]:
        for ag in self.list_agents():
            if ag["id"] == agent_id:
                return ag
        return None

    def save_agent(self, data: Dict[str, Any]) -> Dict[str, Any]:
        ag_id = str(data.get("id") or "").strip() or f"agent_{uuid.uuid4().hex[:8]}"
        name = str(data.get("name") or "Agente Local").strip()[:80]
        role = str(data.get("role") or "Asistente especializado").strip()[:120]
        sys_p = str(data.get("system_prompt") or "Eres un asistente técnico experto.").strip()
        task_p = str(data.get("task_prompt") or "Analiza el proyecto actual y genera un resumen.").strip()
        mem = str(data.get("memory_notes") or "").strip()
        fmt = str(data.get("output_format") or "markdown").lower()
        if fmt not in ("markdown", "pdf", "docx"):
            fmt = "markdown"
        sched = max(0, int(data.get("schedule_minutes") or 0))
        enabled = 1 if data.get("enabled") else 0

        with self._connect() as conn:
            conn.execute(
                """INSERT INTO custom_agents (id, name, role, system_prompt, task_prompt, memory_notes, output_format, schedule_minutes, enabled)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET
                     name=excluded.name, role=excluded.role, system_prompt=excluded.system_prompt,
                     task_prompt=excluded.task_prompt, memory_notes=excluded.memory_notes,
                     output_format=excluded.output_format, schedule_minutes=excluded.schedule_minutes,
                     enabled=excluded.enabled""",
                (ag_id, name, role, sys_p, task_p, mem, fmt, sched, enabled),
            )
            conn.commit()
        return {"success": True, "agent": self.get_agent(ag_id)}

    def delete_agent(self, agent_id: str) -> Dict[str, Any]:
        with self._connect() as conn:
            conn.execute("DELETE FROM custom_agents WHERE id = ?", (agent_id,))
            conn.commit()
        return {"success": True, "deleted": agent_id}

    def run_agent(
        self,
        agent_id: str,
        workspace_dir: Path,
        local_port: int = 8085,
        extra_input: str = "",
    ) -> Dict[str, Any]:
        ag = self.get_agent(agent_id)
        if not ag:
            return {"success": False, "error": f"Agente '{agent_id}' no encontrado."}

        from core.cloud_workers import _query_local_qwen_fast

        # Recopilar contexto compacto del workspace
        files_summary = []
        if workspace_dir.exists():
            for p in sorted(workspace_dir.rglob("*")):
                if p.is_file() and p.suffix.lower() in (".py", ".js", ".html", ".css", ".md", ".log", ".json"):
                    rel_parts = p.relative_to(workspace_dir).parts
                    if any(part.startswith(".") or part in ("node_modules", "__pycache__", "engine", "models", ".venv") for part in rel_parts):
                        continue
                    files_summary.append(f"- {str(p.relative_to(workspace_dir)).replace(chr(92), '/')} ({p.stat().st_size} bytes)")
                    if len(files_summary) >= 35:
                        break

        memory_block = f"\nMEMORIA PERSISTENTE DEL AGENTE:\n{ag['memory_notes']}\n" if ag["memory_notes"] else ""
        ws_block = f"\nARCHIVOS EN EL WORKSPACE ({workspace_dir.name}):\n" + ("\n".join(files_summary) if files_summary else "(vacío)")
        user_prompt = f"{ag['task_prompt']}\n{extra_input}\n{memory_block}{ws_block}"

        output = _query_local_qwen_fast(ag["system_prompt"], user_prompt, local_port=local_port, max_tokens=2048)
        if not output:
            output = f"[Aviso] El modelo local en puerto {local_port} no respondió. Asegúrate de tener un modelo cargado.\n\nResumen del workspace:\n" + "\n".join(files_summary[:15])

        report_path = _export_report_file(workspace_dir / "agent_reports", ag["name"], output, ag["output_format"])
        now_epoch = time.time()
        now_str = time.strftime("%Y-%m-%d %H:%M:%S")

        # Actualizar memoria persistente con breve nota de la última ejecución
        mem_entry = f"[{now_str}] Ejecución completada -> {Path(report_path).name if report_path else 'ok'}"
        updated_mem = (ag["memory_notes"] + "\n" + mem_entry).strip()[-1800:]

        with self._connect() as conn:
            conn.execute(
                "UPDATE custom_agents SET last_run_epoch=?, last_run_str=?, last_result=?, last_report_path=?, memory_notes=? WHERE id=?",
                (now_epoch, now_str, output[:2500], report_path or "", updated_mem, agent_id),
            )
            conn.commit()

        return {
            "success": True,
            "agent_id": agent_id,
            "name": ag["name"],
            "timestamp": now_str,
            "output": output,
            "report_path": report_path,
        }

    def start_scheduler(self, get_workspace: Callable[[], Path], get_port: Callable[[], int]):
        if self._scheduler_started:
            return
        self._scheduler_started = True

        def _loop():
            while not self._stop_event.wait(30.0):
                try:
                    now = time.time()
                    with self._connect() as conn:
                        cur = conn.execute(
                            "SELECT id, schedule_minutes, last_run_epoch FROM custom_agents WHERE enabled = 1 AND schedule_minutes > 0"
                        )
                        due = [r[0] for r in cur.fetchall() if (now - float(r[2] or 0)) >= int(r[1]) * 60]
                    for ag_id in due:
                        self.run_agent(ag_id, workspace_dir=get_workspace(), local_port=get_port())
                except Exception:
                    pass

        threading.Thread(target=_loop, daemon=True, name="LLMAgent-Scheduler").start()
