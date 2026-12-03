# -*- coding: utf-8 -*-
"""
core/doc_rag.py — RAG Universal de Documentos (PDF, DOCX, CSV, Markdown, TXT) en SQLite puro.
Sin Docker ni PostgreSQL: usa SQLite + vectores TF-IDF/n-gramas locales con citas exactas de archivo y página.
"""

import csv
import io
import json
import math
import re
import sqlite3
import time
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, List, Tuple


SUPPORTED_DOC_EXTS = {".pdf", ".docx", ".csv", ".md", ".txt", ".json", ".log"}


def _tokenize(text: str) -> List[str]:
    return re.findall(r"[a-zA-Z0-9áéíóúñÁÉÍÓÚÑ]{2,}", (text or "").lower())


def _embed_sparse(text: str) -> Dict[str, float]:
    tokens = _tokenize(text)
    if not tokens:
        return {}
    counts = Counter(tokens)
    norm = math.sqrt(sum(v * v for v in counts.values())) or 1.0
    return {k: round(v / norm, 5) for k, v in counts.most_common(120)}


def _cosine_sparse(a: Dict[str, float], b: Dict[str, float]) -> float:
    if not a or not b:
        return 0.0
    if len(a) > len(b):
        a, b = b, a
    return sum(v * b.get(k, 0.0) for k, v in a.items())


def _chunk_text(text: str, chunk_size: int = 900, overlap: int = 120) -> List[str]:
    clean = re.sub(r"\s+", " ", (text or "")).strip()
    if not clean:
        return []
    chunks = []
    start = 0
    while start < len(clean):
        end = min(len(clean), start + chunk_size)
        chunks.append(clean[start:end])
        if end >= len(clean):
            break
        start = max(start + 1, end - overlap)
    return chunks


def extract_document_pages(filename: str, raw_bytes: bytes) -> List[Tuple[str, str]]:
    """Extrae pares (referencia_página_o_sección, texto) para PDF, DOCX, CSV, MD, TXT."""
    ext = Path(filename).suffix.lower()
    pages: List[Tuple[str, str]] = []

    if ext == ".pdf":
        try:
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(raw_bytes))
            for idx, page in enumerate(reader.pages, 1):
                txt = (page.extract_text() or "").strip()
                if txt:
                    pages.append((f"Pág. {idx}", txt))
            if pages:
                return pages
        except Exception:
            pass
        # Fallback ligero sin pypdf: extraer literales de texto PDF legibles
        decoded = raw_bytes.decode("latin-1", errors="ignore")
        strings = re.findall(r"\(([^()]{4,200})\)", decoded)
        if strings:
            pages.append(("Pág. 1 (texto extraído)", " ".join(strings[:500])))
        return pages

    if ext == ".docx":
        try:
            import docx
            doc = docx.Document(io.BytesIO(raw_bytes))
            paras = [p.text.strip() for p in doc.paragraphs if p.text and p.text.strip()]
            for i in range(0, len(paras), 10):
                pages.append((f"Sección {i // 10 + 1}", "\n".join(paras[i : i + 10])))
            return pages
        except Exception:
            pass

    if ext == ".csv":
        text = raw_bytes.decode("utf-8", errors="replace")
        rows = list(csv.reader(io.StringIO(text)))
        if rows:
            header = rows[0]
            for i in range(1, len(rows), 20):
                batch = rows[i : i + 20]
                formatted = "\n".join(
                    ", ".join(f"{header[c] if c < len(header) else f'col{c}'}={val}" for c, val in enumerate(r))
                    for r in batch
                )
                pages.append((f"Filas {i}-{i + len(batch) - 1}", formatted))
        return pages

    # TXT / MD / JSON / LOG
    text = raw_bytes.decode("utf-8", errors="replace")
    lines = text.splitlines()
    for i in range(0, len(lines), 45):
        block = "\n".join(lines[i : i + 45]).strip()
        if block:
            pages.append((f"Líneas {i + 1}-{min(len(lines), i + 45)}", block))
    return pages


class DocumentRAGStore:
    """Almacén SQLite persistente de documentos con búsqueda vectorial local y citas exactas."""

    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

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
                CREATE TABLE IF NOT EXISTS documents (
                    name TEXT PRIMARY KEY,
                    ext TEXT,
                    size_bytes INTEGER,
                    page_count INTEGER,
                    chunk_count INTEGER,
                    indexed_at TEXT
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS doc_chunks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    doc_name TEXT NOT NULL,
                    citation TEXT NOT NULL,
                    content TEXT NOT NULL,
                    vector_json TEXT NOT NULL
                )
            """)
            conn.commit()

    def ingest_bytes(self, filename: str, raw_bytes: bytes) -> Dict[str, Any]:
        clean_name = Path(filename).name
        ext = Path(clean_name).suffix.lower()
        if ext not in SUPPORTED_DOC_EXTS:
            return {"success": False, "error": f"Formato no soportado ({ext}). Usa PDF, DOCX, CSV, MD o TXT."}

        pages = extract_document_pages(clean_name, raw_bytes)
        if not pages:
            return {"success": False, "error": f"No se pudo extraer texto legible de '{clean_name}'."}

        rows_to_insert = []
        for citation, page_txt in pages:
            for ch in _chunk_text(page_txt):
                vec = _embed_sparse(ch)
                rows_to_insert.append((clean_name, citation, ch, json.dumps(vec, ensure_ascii=False)))

        with self._connect() as conn:
            conn.execute("DELETE FROM doc_chunks WHERE doc_name = ?", (clean_name,))
            conn.execute(
                "INSERT OR REPLACE INTO documents (name, ext, size_bytes, page_count, chunk_count, indexed_at) VALUES (?, ?, ?, ?, ?, ?)",
                (clean_name, ext, len(raw_bytes), len(pages), len(rows_to_insert), time.strftime("%Y-%m-%d %H:%M:%S")),
            )
            conn.executemany(
                "INSERT INTO doc_chunks (doc_name, citation, content, vector_json) VALUES (?, ?, ?, ?)",
                rows_to_insert,
            )
            conn.commit()

        return {
            "success": True,
            "name": clean_name,
            "pages": len(pages),
            "chunks": len(rows_to_insert),
            "size_bytes": len(raw_bytes),
        }

    def list_documents(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            cur = conn.execute("SELECT name, ext, size_bytes, page_count, chunk_count, indexed_at FROM documents ORDER BY indexed_at DESC")
            return [
                {
                    "name": r[0], "ext": r[1], "size_bytes": r[2],
                    "pages": r[3], "chunks": r[4], "indexed_at": r[5],
                }
                for r in cur.fetchall()
            ]

    def delete_document(self, doc_name: str) -> Dict[str, Any]:
        clean = Path(doc_name).name
        with self._connect() as conn:
            conn.execute("DELETE FROM doc_chunks WHERE doc_name = ?", (clean,))
            conn.execute("DELETE FROM documents WHERE name = ?", (clean,))
            conn.commit()
        return {"success": True, "deleted": clean}

    def query(self, question: str, top_k: int = 5, min_score: float = 0.06) -> List[Dict[str, Any]]:
        q_vec = _embed_sparse(question)
        if not q_vec:
            return []
        scored: List[Tuple[float, Dict[str, Any]]] = []
        with self._connect() as conn:
            cur = conn.execute("SELECT doc_name, citation, content, vector_json FROM doc_chunks")
            for doc_name, citation, content, vec_json in cur.fetchall():
                try:
                    c_vec = json.loads(vec_json)
                    score = _cosine_sparse(q_vec, c_vec)
                    if score >= min_score:
                        scored.append((score, {
                            "doc_name": doc_name,
                            "citation": f"{doc_name} ({citation})",
                            "content": content,
                            "score": round(score, 4),
                        }))
                except Exception:
                    pass
        scored.sort(key=lambda x: x[0], reverse=True)
        return [item for _, item in scored[:top_k]]

    def build_context_block(self, question: str, top_k: int = 4) -> str:
        hits = self.query(question, top_k=top_k)
        if not hits:
            return ""
        lines = ["[DOCUMENTOS INDEXADOS (RAG LOCAL SQLITE) — CITA SIEMPRE EL ARCHIVO Y PÁGINA]:"]
        for h in hits:
            lines.append(f"- Fuente `{h['citation']}` (relevancia {h['score']}): {h['content']}")
        return "\n".join(lines)
