/* ============================================================================
   static/pro_features.js — Diff Visual Monaco + Checkpoints/Rollback,
   Live App Preview con Auto-Arranque y Captura de Errores,
   RAG Universal de Documentos (SQLite) y Agentes con Memoria/Cron.
   ============================================================================ */

(function () {
  "use strict";

  function $(id) { return document.getElementById(id); }

  function openModal(id) {
    const el = $(id);
    if (el) el.classList.remove("hidden");
  }
  function closeModal(id) {
    const el = $(id);
    if (el) el.classList.add("hidden");
  }

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function inferMonacoLang(path) {
    const low = String(path || "").toLowerCase();
    if (low.endsWith(".py")) return "python";
    if (low.endsWith(".js") || low.endsWith(".jsx")) return "javascript";
    if (low.endsWith(".ts") || low.endsWith(".tsx")) return "typescript";
    if (low.endsWith(".html") || low.endsWith(".htm")) return "html";
    if (low.endsWith(".css")) return "css";
    if (low.endsWith(".json")) return "json";
    if (low.endsWith(".md")) return "markdown";
    return "plaintext";
  }

  function sendRepairToAgent(promptText) {
    const ta = $("agent-input");
    const sendBtn = $("btn-send-agent");
    if (!ta) return;
    ta.value = promptText;
    ta.focus();
    if (sendBtn && !sendBtn.classList.contains("hidden")) {
      sendBtn.click();
    } else {
      ta.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
    }
  }

  // ==========================================================================
  // 1. DIFF VISUAL EN MONACO + CHECKPOINTS / ROLLBACK EN 1 CLIC
  // ==========================================================================
  let diffEditorInstance = null;
  let activeCheckpointId = null;
  let activeDiffFile = null;
  let cachedChangedFiles = [];

  async function refreshCheckpointsList() {
    const listEl = $("pro-cp-list");
    const filesEl = $("pro-diff-files");
    if (!listEl) return;
    listEl.innerHTML = `<div class="pro-empty">Cargando checkpoints...</div>`;
    try {
      const res = await fetch("/api/checkpoints");
      const data = await res.json();
      const cps = data.checkpoints || [];
      if (!cps.length) {
        listEl.innerHTML = `<div class="pro-empty">Sin snapshots todavía. Crea uno o ejecuta el agente para generar checkpoints automáticos.</div>`;
        if (filesEl) filesEl.innerHTML = "";
        return;
      }
      listEl.innerHTML = cps.map(cp => `
        <div class="pro-list-item ${cp.id === activeCheckpointId ? "active" : ""}" data-cp="${escapeHtml(cp.id)}">
          <div class="pro-item-main">
            <div class="pro-item-title">${escapeHtml(cp.label)}</div>
            <div class="pro-item-meta">${escapeHtml(cp.timestamp)} · ${cp.file_count} archivo(s)</div>
          </div>
          <button class="pro-btn danger sm btn-cp-restore" data-cp="${escapeHtml(cp.id)}" title="Restaurar workspace a este punto">↩ Rollback</button>
        </div>
      `).join("");

      listEl.querySelectorAll(".pro-list-item").forEach(row => {
        row.addEventListener("click", (e) => {
          if (e.target.closest(".btn-cp-restore")) return;
          loadCheckpointDiff(row.dataset.cp);
        });
      });
      listEl.querySelectorAll(".btn-cp-restore").forEach(btn => {
        btn.addEventListener("click", async (e) => {
          e.stopPropagation();
          await restoreCheckpoint(btn.dataset.cp, null);
        });
      });

      if (!activeCheckpointId || !cps.some(c => c.id === activeCheckpointId)) {
        loadCheckpointDiff(cps[0].id);
      }
    } catch (err) {
      listEl.innerHTML = `<div class="pro-empty">Error cargando checkpoints: ${escapeHtml(err.message)}</div>`;
    }
  }

  async function loadCheckpointDiff(cpId) {
    activeCheckpointId = cpId;
    document.querySelectorAll("#pro-cp-list .pro-list-item").forEach(el => {
      el.classList.toggle("active", el.dataset.cp === cpId);
    });
    const filesEl = $("pro-diff-files");
    const statusEl = $("pro-diff-status");
    if (filesEl) filesEl.innerHTML = `<div class="pro-empty">Calculando diferencias...</div>`;

    try {
      const res = await fetch(`/api/checkpoints/${encodeURIComponent(cpId)}/diff`);
      const data = await res.json();
      cachedChangedFiles = data.changed_files || [];
      if (!cachedChangedFiles.length) {
        if (filesEl) filesEl.innerHTML = `<div class="pro-empty">Sin cambios respecto a este snapshot.</div>`;
        if (statusEl) statusEl.textContent = "Workspace idéntico al checkpoint seleccionado.";
        renderMonacoDiff("", "", "plaintext");
        return;
      }
      if (filesEl) {
        filesEl.innerHTML = cachedChangedFiles.map((f, i) => `
          <button class="pro-file-pill ${i === 0 ? "active" : ""}" data-path="${escapeHtml(f.path)}">
            <span class="pro-badge ${f.status}">${f.status === "added" ? "+" : f.status === "deleted" ? "-" : "M"}</span>
            <span>${escapeHtml(f.path)}</span>
          </button>
        `).join("");
        filesEl.querySelectorAll(".pro-file-pill").forEach(pill => {
          pill.addEventListener("click", () => {
            filesEl.querySelectorAll(".pro-file-pill").forEach(p => p.classList.remove("active"));
            pill.classList.add("active");
            const found = cachedChangedFiles.find(x => x.path === pill.dataset.path);
            if (found) showDiffForFile(found);
          });
        });
      }
      showDiffForFile(cachedChangedFiles[0]);
    } catch (err) {
      if (statusEl) statusEl.textContent = "Error: " + err.message;
    }
  }

  function showDiffForFile(fileObj) {
    activeDiffFile = fileObj.path;
    const statusEl = $("pro-diff-status");
    if (statusEl) statusEl.textContent = `Comparando ${fileObj.path} (${fileObj.status}) — Izquierda: Checkpoint | Derecha: Actual`;
    renderMonacoDiff(fileObj.original || "", fileObj.modified || "", inferMonacoLang(fileObj.path));
  }

  function renderMonacoDiff(originalText, modifiedText, lang) {
    const host = $("pro-diff-host");
    if (!host) return;
    if (window.monaco && window.monaco.editor) {
      if (!diffEditorInstance) {
        host.innerHTML = "";
        diffEditorInstance = window.monaco.editor.createDiffEditor(host, {
          theme: "vs-dark",
          automaticLayout: true,
          readOnly: true,
          renderSideBySide: true,
          minimap: { enabled: false },
          fontSize: 12.5,
        });
      }
      const origModel = window.monaco.editor.createModel(originalText, lang);
      const modModel = window.monaco.editor.createModel(modifiedText, lang);
      diffEditorInstance.setModel({ original: origModel, modified: modModel });
    } else {
      host.innerHTML = `<pre class="pro-fallback-diff">--- ORIGINAL ---\n${escapeHtml(originalText.slice(0, 3000))}\n\n+++ ACTUAL +++\n${escapeHtml(modifiedText.slice(0, 3000))}</pre>`;
    }
  }

  async function restoreCheckpoint(cpId, singlePath) {
    if (!cpId) return;
    const msg = singlePath
      ? `¿Revertir '${singlePath}' al estado del checkpoint?`
      : "¿Restaurar TODOS los archivos del workspace a este checkpoint?";
    if (!confirm(msg)) return;
    try {
      const res = await fetch(`/api/checkpoints/${encodeURIComponent(cpId)}/restore`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: singlePath || null }),
      });
      const data = await res.json();
      if (data.success) {
        const statusEl = $("pro-diff-status");
        if (statusEl) statusEl.textContent = `✅ Restaurado (${(data.restored || []).length} archivo(s)).`;
        const refreshBtn = $("btn-refresh-tree");
        if (refreshBtn) refreshBtn.click();
        loadCheckpointDiff(cpId);
      }
    } catch (err) {
      alert("Error al restaurar: " + err.message);
    }
  }

  // ==========================================================================
  // 2. LIVE APP PREVIEW CON AUTO-ARRANQUE + CAPTURA AUTOMÁTICA DE ERRORES
  // ==========================================================================
  let previewPollTimer = null;
  let lastCapturedPreviewError = "";

  async function startLivePreview() {
    const statusEl = $("pro-preview-status");
    const iframe = $("pro-preview-iframe");
    const errBox = $("pro-preview-error-box");
    const errText = $("pro-preview-error-text");
    const logsEl = $("pro-preview-logs");

    if (statusEl) statusEl.textContent = "Iniciando servidor de vista previa (backend Python o estático)...";
    if (errBox) errBox.classList.add("hidden");
    lastCapturedPreviewError = "";

    try {
      const res = await fetch("/api/preview/start", { method: "POST" });
      const data = await res.json();
      if (!data.success) {
        if (statusEl) statusEl.textContent = data.error || "Error al iniciar la vista previa.";
        if (data.stderr || data.error) {
          lastCapturedPreviewError = `${data.error || ""}\n${data.stderr || ""}`.trim();
          if (errText) errText.textContent = lastCapturedPreviewError;
          if (errBox) errBox.classList.remove("hidden");
        }
        return;
      }
      if (statusEl) statusEl.textContent = `🟢 En vivo (${data.mode} · ${data.entrypoint}) → ${data.url}`;
      if (iframe) iframe.src = data.url;
      if (logsEl) logsEl.textContent = (data.logs || []).join("\n") || "Servidor activo sin errores.";

      if (previewPollTimer) clearInterval(previewPollTimer);
      previewPollTimer = setInterval(pollPreviewStatus, 2500);
    } catch (err) {
      if (statusEl) statusEl.textContent = "Error: " + err.message;
    }
  }

  async function pollPreviewStatus() {
    const modal = $("pro-preview-modal");
    if (!modal || modal.classList.contains("hidden")) {
      if (previewPollTimer) { clearInterval(previewPollTimer); previewPollTimer = null; }
      return;
    }
    try {
      const res = await fetch("/api/preview/status");
      const st = await res.json();
      const logsEl = $("pro-preview-logs");
      if (logsEl && st.logs && st.logs.length) {
        logsEl.textContent = st.logs.join("\n");
      }
      if (st.errors && st.errors.length) {
        lastCapturedPreviewError = st.errors.join("\n");
        const errBox = $("pro-preview-error-box");
        const errText = $("pro-preview-error-text");
        if (errText) errText.textContent = lastCapturedPreviewError;
        if (errBox) errBox.classList.remove("hidden");
      }
    } catch (_) {}
  }

  async function stopLivePreview() {
    if (previewPollTimer) { clearInterval(previewPollTimer); previewPollTimer = null; }
    try { await fetch("/api/preview/stop", { method: "POST" }); } catch (_) {}
    const iframe = $("pro-preview-iframe");
    if (iframe) iframe.src = "about:blank";
    const statusEl = $("pro-preview-status");
    if (statusEl) statusEl.textContent = "Servidor de vista previa detenido.";
  }

  // ==========================================================================
  // 3. RAG UNIVERSAL DE DOCUMENTOS (PDF, DOCX, CSV, MD, TXT) EN SQLITE
  // ==========================================================================
  async function refreshDocsList() {
    const listEl = $("pro-docs-list");
    if (!listEl) return;
    try {
      const res = await fetch("/api/docs/list");
      const data = await res.json();
      const docs = data.documents || [];
      if (!docs.length) {
        listEl.innerHTML = `<div class="pro-empty">Aún no hay documentos indexados. Arrastra o sube un PDF, DOCX, CSV, MD o TXT para consultarlo con citas exactas en el chat.</div>`;
        return;
      }
      listEl.innerHTML = docs.map(d => `
        <div class="pro-list-item">
          <div class="pro-item-main">
            <div class="pro-item-title">📄 ${escapeHtml(d.name)}</div>
            <div class="pro-item-meta">${d.pages} pág/secciones · ${d.chunks} fragmentos · ${(d.size_bytes / 1024).toFixed(1)} KB</div>
          </div>
          <button class="pro-btn danger sm btn-doc-del" data-name="${escapeHtml(d.name)}">Eliminar</button>
        </div>
      `).join("");
      listEl.querySelectorAll(".btn-doc-del").forEach(btn => {
        btn.addEventListener("click", async () => {
          await fetch(`/api/docs/${encodeURIComponent(btn.dataset.name)}`, { method: "DELETE" });
          refreshDocsList();
        });
      });
    } catch (err) {
      listEl.innerHTML = `<div class="pro-empty">Error: ${escapeHtml(err.message)}</div>`;
    }
  }

  async function uploadDocFiles(fileList) {
    const statusEl = $("pro-docs-status");
    for (const file of fileList) {
      if (statusEl) statusEl.textContent = `Indexando ${file.name} en SQLite...`;
      const fd = new FormData();
      fd.append("file", file);
      try {
        const res = await fetch("/api/docs/upload", { method: "POST", body: fd });
        const data = await res.json();
        if (statusEl) {
          statusEl.textContent = data.success
            ? `✅ ${data.name} indexado (${data.pages} pág., ${data.chunks} fragmentos). Ya puedes preguntar en el chat con citas.`
            : `❌ ${data.error}`;
        }
      } catch (err) {
        if (statusEl) statusEl.textContent = "❌ Error subiendo archivo: " + err.message;
      }
    }
    refreshDocsList();
  }

  async function searchDocs() {
    const q = ($("pro-docs-query")?.value || "").trim();
    const out = $("pro-docs-results");
    if (!q || !out) return;
    out.innerHTML = `<div class="pro-empty">Buscando en SQLite...</div>`;
    try {
      const res = await fetch("/api/docs/query", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query: q, top_k: 5 }),
      });
      const data = await res.json();
      const hits = data.hits || [];
      if (!hits.length) {
        out.innerHTML = `<div class="pro-empty">Sin coincidencias relevantes.</div>`;
        return;
      }
      out.innerHTML = hits.map(h => `
        <div class="pro-doc-hit">
          <div class="pro-doc-cite">📌 ${escapeHtml(h.citation)} · relevancia ${(h.score * 100).toFixed(0)}%</div>
          <div class="pro-doc-snippet">${escapeHtml(h.content)}</div>
        </div>
      `).join("");
    } catch (err) {
      out.innerHTML = `<div class="pro-empty">Error: ${escapeHtml(err.message)}</div>`;
    }
  }

  // ==========================================================================
  // 4. AGENTES CON MEMORIA PERSISTENTE Y TAREAS PROGRAMADAS LOCALES
  // ==========================================================================
  let cachedAgents = [];

  async function refreshAgentsList() {
    const listEl = $("pro-agents-list");
    if (!listEl) return;
    try {
      const res = await fetch("/api/agents");
      const data = await res.json();
      cachedAgents = data.agents || [];
      listEl.innerHTML = cachedAgents.map(ag => `
        <div class="pro-list-item">
          <div class="pro-item-main">
            <div class="pro-item-title">🤖 ${escapeHtml(ag.name)} <span class="pro-badge modified">${escapeHtml(ag.output_format.toUpperCase())}</span></div>
            <div class="pro-item-meta">${escapeHtml(ag.role)} · ${ag.schedule_minutes > 0 && ag.enabled ? `⏰ Cada ${ag.schedule_minutes} min` : "Manual"} ${ag.last_run ? `· Último: ${escapeHtml(ag.last_run)}` : ""}</div>
          </div>
          <div class="pro-item-actions">
            <button class="pro-btn primary sm btn-ag-run" data-id="${escapeHtml(ag.id)}">▶ Ejecutar</button>
            <button class="pro-btn sm btn-ag-edit" data-id="${escapeHtml(ag.id)}">Editar</button>
            <button class="pro-btn danger sm btn-ag-del" data-id="${escapeHtml(ag.id)}">✕</button>
          </div>
        </div>
      `).join("");

      listEl.querySelectorAll(".btn-ag-run").forEach(btn => {
        btn.addEventListener("click", () => runCustomAgent(btn.dataset.id, btn));
      });
      listEl.querySelectorAll(".btn-ag-edit").forEach(btn => {
        btn.addEventListener("click", () => populateAgentForm(btn.dataset.id));
      });
      listEl.querySelectorAll(".btn-ag-del").forEach(btn => {
        btn.addEventListener("click", async () => {
          if (!confirm("¿Eliminar este agente?")) return;
          await fetch(`/api/agents/${encodeURIComponent(btn.dataset.id)}`, { method: "DELETE" });
          refreshAgentsList();
        });
      });
    } catch (err) {
      listEl.innerHTML = `<div class="pro-empty">Error: ${escapeHtml(err.message)}</div>`;
    }
  }

  function populateAgentForm(agId) {
    const ag = cachedAgents.find(a => a.id === agId);
    if (!ag) return;
    $("ag-id").value = ag.id;
    $("ag-name").value = ag.name;
    $("ag-role").value = ag.role || "";
    $("ag-system").value = ag.system_prompt || "";
    $("ag-task").value = ag.task_prompt || "";
    $("ag-memory").value = ag.memory_notes || "";
    $("ag-format").value = ag.output_format || "markdown";
    $("ag-schedule").value = ag.schedule_minutes || 0;
    $("ag-enabled").checked = !!ag.enabled;
  }

  async function saveAgentFromForm() {
    const payload = {
      id: $("ag-id").value.trim() || null,
      name: $("ag-name").value.trim() || "Nuevo Agente",
      role: $("ag-role").value.trim(),
      system_prompt: $("ag-system").value.trim(),
      task_prompt: $("ag-task").value.trim(),
      memory_notes: $("ag-memory").value.trim(),
      output_format: $("ag-format").value,
      schedule_minutes: parseInt($("ag-schedule").value || "0", 10) || 0,
      enabled: $("ag-enabled").checked,
    };
    const res = await fetch("/api/agents", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (data.success) {
      $("ag-id").value = "";
      refreshAgentsList();
    }
  }

  async function runCustomAgent(agId, btnEl) {
    const outEl = $("pro-agent-output");
    if (btnEl) { btnEl.disabled = true; btnEl.textContent = "⏳..."; }
    if (outEl) outEl.textContent = "Ejecutando agente con modelo local ($0)...";
    try {
      const res = await fetch(`/api/agents/${encodeURIComponent(agId)}/run`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      });
      const data = await res.json();
      if (outEl) {
        outEl.textContent = data.success
          ? `✅ Reporte guardado en: ${data.report_path || "(solo memoria)"}\n\n${data.output}`
          : `❌ ${data.error}`;
      }
      refreshAgentsList();
    } catch (err) {
      if (outEl) outEl.textContent = "Error: " + err.message;
    } finally {
      if (btnEl) { btnEl.disabled = false; btnEl.textContent = "▶ Ejecutar"; }
    }
  }

  // ==========================================================================
  // WIRE EVENTS ON DOM READY
  // ==========================================================================
  document.addEventListener("DOMContentLoaded", () => {
    // Topbar buttons
    $("act-diff-checkpoints")?.addEventListener("click", () => {
      openModal("pro-diff-modal");
      refreshCheckpointsList();
    });
    $("act-live-preview")?.addEventListener("click", () => {
      openModal("pro-preview-modal");
      startLivePreview();
    });
    $("act-docs-rag")?.addEventListener("click", () => {
      openModal("pro-docs-modal");
      refreshDocsList();
    });
    $("act-custom-agents")?.addEventListener("click", () => {
      openModal("pro-agents-modal");
      refreshAgentsList();
    });

    // Close buttons
    document.querySelectorAll("[data-close-modal]").forEach(btn => {
      btn.addEventListener("click", () => closeModal(btn.dataset.closeModal));
    });

    // Diff / Checkpoints actions
    $("btn-cp-create")?.addEventListener("click", async () => {
      await fetch("/api/checkpoints/create", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ label: "Snapshot manual" }),
      });
      refreshCheckpointsList();
    });
    $("btn-cp-revert-file")?.addEventListener("click", () => {
      if (activeCheckpointId && activeDiffFile) restoreCheckpoint(activeCheckpointId, activeDiffFile);
    });

    // Live Preview actions
    $("btn-preview-restart")?.addEventListener("click", startLivePreview);
    $("btn-preview-stop")?.addEventListener("click", stopLivePreview);
    $("btn-preview-autofix")?.addEventListener("click", () => {
      if (!lastCapturedPreviewError) return;
      closeModal("pro-preview-modal");
      sendRepairToAgent(`Corrige este error real capturado en Live Preview:\n${lastCapturedPreviewError.slice(0, 1200)}`);
    });

    // Docs RAG actions
    const dropzone = $("pro-docs-dropzone");
    const fileInput = $("pro-docs-file-input");
    dropzone?.addEventListener("click", () => fileInput?.click());
    dropzone?.addEventListener("dragover", (e) => { e.preventDefault(); dropzone.classList.add("drag-over"); });
    dropzone?.addEventListener("dragleave", () => dropzone.classList.remove("drag-over"));
    dropzone?.addEventListener("drop", (e) => {
      e.preventDefault();
      dropzone.classList.remove("drag-over");
      if (e.dataTransfer?.files?.length) uploadDocFiles(e.dataTransfer.files);
    });
    fileInput?.addEventListener("change", () => {
      if (fileInput.files?.length) uploadDocFiles(fileInput.files);
      fileInput.value = "";
    });
    $("btn-docs-search")?.addEventListener("click", searchDocs);
    $("pro-docs-query")?.addEventListener("keydown", (e) => { if (e.key === "Enter") searchDocs(); });

    // Custom Agents actions
    $("btn-ag-save")?.addEventListener("click", saveAgentFromForm);
    $("btn-ag-new")?.addEventListener("click", () => {
      ["ag-id", "ag-name", "ag-role", "ag-system", "ag-task", "ag-memory"].forEach(id => { if ($(id)) $(id).value = ""; });
      if ($("ag-schedule")) $("ag-schedule").value = "0";
      if ($("ag-enabled")) $("ag-enabled").checked = false;
    });
  });
})();


// ============================================================================
// TARJETAS INLINE DE DIFF (+N / -M) Y REVERTIR ESTILO ANTIGRAVITY EN EL CHAT
// ============================================================================
(function () {
  function esc(s) {
    return String(s || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  window.renderInlineCheckpointDiffCards = async function (bubbleContainer, cpId, onAfterRevert) {
    if (!bubbleContainer || !cpId) return;
    if (bubbleContainer.querySelector(`.ag-inline-diff-wrap[data-cp="${cpId}"]`)) return;

    try {
      const res = await fetch(`/api/checkpoints/${encodeURIComponent(cpId)}/diff`);
      const data = await res.json();
      const changed = data.changed_files || [];
      if (!changed.length) return;

      const wrap = document.createElement("div");
      wrap.className = "ag-inline-diff-wrap";
      wrap.dataset.cp = cpId;

      const totalAdd = changed.reduce((acc, f) => acc + (f.lines_added || 0), 0);
      const totalDel = changed.reduce((acc, f) => acc + (f.lines_removed || 0), 0);

      wrap.innerHTML = `
        <div class="ag-inline-diff-head">
          <div class="ag-inline-diff-title">
            <span>Cambios en disco (${changed.length} archivo${changed.length === 1 ? "" : "s"})</span>
            <span class="ag-diff-add">+${totalAdd}</span>
            <span class="ag-diff-del">-${totalDel}</span>
          </div>
          <div class="ag-inline-diff-actions">
            <button type="button" class="pro-btn sm btn-ag-open-monaco">Diff Monaco</button>
            <button type="button" class="pro-btn danger sm btn-ag-revert-all">↩ Revertir todo</button>
          </div>
        </div>
        <div class="ag-inline-diff-list"></div>
      `;

      const listEl = wrap.querySelector(".ag-inline-diff-list");

      changed.forEach((f) => {
        const diffLines = f.diff_lines || [];
        const autoExpand = diffLines.length > 0 && diffLines.length <= 45;
        const card = document.createElement("div");
        card.className = "ag-diff-file-card";

        const renderedLines = diffLines.map((ln) => {
          let cls = "ctx";
          if (ln.startsWith("@@")) cls = "hunk";
          else if (ln.startsWith("+")) cls = "add";
          else if (ln.startsWith("-")) cls = "del";
          return `<div class="ag-diff-line ${cls}">${esc(ln)}</div>`;
        }).join("") + (f.diff_truncated ? `<div class="ag-diff-line hunk">... (abre Diff Monaco para ver todo)</div>` : "");

        card.innerHTML = `
          <div class="ag-diff-file-bar">
            <button type="button" class="ag-diff-toggle" title="Ver u ocultar líneas modificadas">
              <span class="ag-diff-caret">${autoExpand ? "▾" : "▸"}</span>
              <span class="pro-badge ${esc(f.status)}">${f.status === "added" ? "+" : f.status === "deleted" ? "-" : "M"}</span>
              <span class="ag-diff-fname">${esc(f.path)}</span>
              <span class="ag-diff-add">+${f.lines_added || 0}</span>
              <span class="ag-diff-del">-${f.lines_removed || 0}</span>
            </button>
            <button type="button" class="pro-btn danger sm btn-ag-revert-one">↩ Revertir</button>
          </div>
          <div class="ag-diff-code ${autoExpand ? "" : "hidden"}">${renderedLines || '<div class="ag-diff-line ctx">(sin líneas mostrables)</div>'}</div>
        `;

        const toggleBtn = card.querySelector(".ag-diff-toggle");
        const codeEl = card.querySelector(".ag-diff-code");
        const caretEl = card.querySelector(".ag-diff-caret");
        toggleBtn.addEventListener("click", () => {
          const isHidden = codeEl.classList.toggle("hidden");
          caretEl.textContent = isHidden ? "▸" : "▾";
        });

        const revOneBtn = card.querySelector(".btn-ag-revert-one");
        revOneBtn.addEventListener("click", async () => {
          revOneBtn.disabled = true;
          revOneBtn.textContent = "⏳...";
          try {
            const r = await fetch(`/api/checkpoints/${encodeURIComponent(cpId)}/restore`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ path: f.path }),
            });
            const rd = await r.json();
            if (rd.success) {
              revOneBtn.textContent = "✓ Revertido";
              revOneBtn.classList.remove("danger");
              if (onAfterRevert) onAfterRevert(f.path);
            } else {
              revOneBtn.disabled = false;
              revOneBtn.textContent = "↩ Revertir";
            }
          } catch (_) {
            revOneBtn.disabled = false;
            revOneBtn.textContent = "↩ Revertir";
          }
        });

        listEl.appendChild(card);
      });

      wrap.querySelector(".btn-ag-open-monaco").addEventListener("click", () => {
        document.getElementById("act-diff-checkpoints")?.click();
      });

      const revAllBtn = wrap.querySelector(".btn-ag-revert-all");
      revAllBtn.addEventListener("click", async () => {
        if (!confirm(`¿Revertir los ${changed.length} archivo(s) de este turno?`)) return;
        revAllBtn.disabled = true;
        revAllBtn.textContent = "⏳...";
        try {
          const r = await fetch(`/api/checkpoints/${encodeURIComponent(cpId)}/restore`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ path: null }),
          });
          const rd = await r.json();
          if (rd.success) {
            revAllBtn.textContent = "✓ Turno revertido";
            revAllBtn.classList.remove("danger");
            wrap.querySelectorAll(".btn-ag-revert-one").forEach(b => {
              b.disabled = true;
              b.textContent = "✓ Revertido";
              b.classList.remove("danger");
            });
            if (onAfterRevert) onAfterRevert(changed[0]?.path || null);
          }
        } catch (_) {
          revAllBtn.disabled = false;
          revAllBtn.textContent = "↩ Revertir todo";
        }
      });

      bubbleContainer.appendChild(wrap);
    } catch (e) {
      console.warn("No se pudo renderizar diff inline:", e);
    }
  };
})();
