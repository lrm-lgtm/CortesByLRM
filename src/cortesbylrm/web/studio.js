"use strict";

/* CortesByLRM Studio V0.2: cliente local, sem bibliotecas externas. */
(function () {
  const byId = (id) => document.getElementById(id);
  const state = {project: null, edit: null, timer: null, saving: false, whisperAvailable: false, transcribeTimer: null};
  const video = byId("preview-video");

  function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, function (char) {
      return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[char];
    });
  }

  function secondsLabel(seconds) {
    const n = Math.max(0, Number(seconds) || 0);
    const whole = Math.floor(n);
    return String(Math.floor(whole / 60)).padStart(2, "0") + ":" +
      String(whole % 60).padStart(2, "0");
  }

  function finite(value, fallback) {
    const n = Number(value);
    return Number.isFinite(n) ? n : fallback;
  }

  function inform(message, error) {
    const item = byId("toast");
    item.textContent = message;
    item.classList.toggle("is-error", Boolean(error));
  }

  async function api(url, options) {
    const response = await fetch(url, options || {});
    const kind = response.headers.get("content-type") || "";
    const value = kind.includes("application/json") ? await response.json() : await response.text();
    if (!response.ok) {
      const detail = typeof value === "object" ? value.detail : value;
      throw new Error(typeof detail === "string" ? detail : "Erro HTTP " + response.status);
    }
    return value;
  }

  function showTab(tab) {
    byId("studio-tab").classList.toggle("hidden", tab !== "studio");
    byId("library-tab").classList.toggle("hidden", tab !== "library");
    byId("finance-tab").classList.toggle("hidden", tab !== "finance");
    document.querySelectorAll("[data-tab]").forEach(function (node) {
      node.classList.toggle("is-active", node.dataset.tab === tab);
    });
    byId("breadcrumb-title").textContent = tab === "studio" ? "Studio" : tab === "library" ? "Biblioteca" : "Monetização";
    if (tab === "library") refreshLibrary().catch(showError);
    if (tab === "finance") refreshFinance().catch(showError);
  }

  function showError(error) {
    inform(error && error.message ? error.message : String(error), true);
  }

  function setProject(project) {
    state.project = project;
    state.edit = JSON.parse(JSON.stringify(project.edit));
    byId("upload-panel").classList.add("hidden");
    byId("editor-panel").classList.remove("hidden");
    byId("project-title").textContent = project.title;
    byId("source-info").textContent = project.source_name + "  •  " +
      secondsLabel(project.duration) + "  •  " + project.width + "×" + project.height;
    byId("review-ack").checked = false;
    byId("download-export").classList.add("hidden");
    byId("export-status").textContent = "Nenhuma exportação nesta sessão.";
    video.src = project.media_url;
    video.load();
    renderEditor();
    refreshTranscriptionControl();
    loadSuggestions().catch(showError);
    showTab("studio");
  }

  function renderEditor() {
    if (!state.project || !state.edit) return;
    const edit = state.edit;
    const duration = state.project.duration;
    byId("duration-marker").textContent = secondsLabel(duration);
    byId("start-slider").max = duration;
    byId("end-slider").max = duration;
    byId("start-slider").value = edit.start;
    byId("end-slider").value = edit.end;
    byId("start-input").value = edit.start.toFixed(1);
    byId("end-input").value = edit.end.toFixed(1);
    byId("selected-duration").textContent = (edit.end - edit.start).toFixed(1) + " s selecionados";
    byId("fit-mode").value = edit.fit;
    byId("focus-slider").value = edit.focus_x;
    byId("focus-label").textContent = edit.focus_x + "%";
    byId("selection-track").style.left = (edit.start / duration * 100) + "%";
    byId("selection-track").style.width = ((edit.end - edit.start) / duration * 100) + "%";
    video.style.objectFit = edit.fit === "fill" ? "cover" : "contain";
    video.style.objectPosition = edit.focus_x + "% 50%";
    renderCaptions();
  }

  function changeRange(side, seconds) {
    if (!state.project) return;
    const edit = state.edit, duration = state.project.duration, gap = Math.min(.1, duration / 2);
    const value = Math.min(duration, Math.max(0, finite(seconds, 0)));
    if (side === "start") edit.start = Math.min(value, edit.end - gap);
    else edit.end = Math.max(edit.start + gap, value);
    edit.start = Math.max(0, Math.round(edit.start * 10) / 10);
    edit.end = Math.min(duration, Math.round(edit.end * 10) / 10);
    renderEditor();
  }

  function renderCaptions() {
    const area = byId("captions-list");
    const cues = state.edit.cues || [];
    const active = cues.map(function (cue, i) {return {cue:cue,index:i};})
      .filter(function (entry) {
        return entry.cue.end > state.edit.start && entry.cue.start < state.edit.end;
      });
    byId("caption-count").textContent = active.length + " linhas";
    if (!active.length) {
      area.innerHTML = '<p class="muted">Sem legendas neste trecho. Para legendar, importe um SRT ao criar o projeto.</p>';
      return;
    }
    area.innerHTML = active.slice(0, 120).map(function (entry) {
      return '<div class="caption-item"><label>' + secondsLabel(entry.cue.start) +
        ' – ' + secondsLabel(entry.cue.end) + '</label><textarea maxlength="240" ' +
        'data-cue-index="' + entry.index + '">' + escapeHtml(entry.cue.text) + '</textarea></div>';
    }).join("");
  }

  function updatePreviewCaption() {
    const t = video.currentTime;
    const captions = (state.edit && state.edit.cues) || [];
    const active = captions.find(function (item) {return item.start <= t && item.end > t;});
    byId("preview-caption").textContent = active ? active.text : "";
    byId("video-position").textContent = secondsLabel(t);
    if (state.edit && !video.paused && t >= state.edit.end) {
      video.pause();
    }
  }

  async function loadSuggestions() {
    if (!state.project) return;
    const response = await api("/api/projects/" + state.project.id + "/suggestions?limit=8");
    const area = byId("suggestions");
    if (!response.suggestions.length) {
      area.innerHTML = '<p class="muted">' + escapeHtml(response.message || "Sem sugestões disponíveis.") + '</p>';
      return;
    }
    area.innerHTML = response.suggestions.map(function (item, index) {
      return '<div class="suggestion"><div><strong>Candidato ' + (index+1) +
        ' · ' + secondsLabel(item.start) + ' – ' + secondsLabel(item.end) +
        '</strong><small>' + escapeHtml(item.preview) + '</small></div><button type="button" ' +
        'data-suggest="' + index + '">Usar</button></div>';
    }).join("");
    state.suggestions = response.suggestions;
  }

  async function refreshLibrary() {
    const entries = await api("/api/projects");
    const area = byId("project-list");
    if (!entries.length) {
      area.innerHTML = '<p class="muted">Nenhum projeto ainda. Crie o primeiro no Studio.</p>';
      return;
    }
    area.innerHTML = entries.map(function (row) {
      return '<button class="library-card" type="button" data-open="' + row.id + '"><h3>' +
        escapeHtml(row.title) + '</h3><p>' + escapeHtml(row.source_name) + '</p><small>' +
        secondsLabel(row.duration) + ' · Abrir no Studio →</small></button>';
    }).join("");
  }

  async function openProject(id) {
    const project = await api("/api/projects/" + encodeURIComponent(id));
    setProject(project);
  }

  function openUpload() {
    byId("editor-panel").classList.add("hidden");
    byId("upload-panel").classList.remove("hidden");
    showTab("studio");
    byId("video-file").focus();
  }

  async function saveEdit() {
    if (!state.project || !state.edit) return;
    if (state.saving) return;
    state.saving = true;
    byId("save-edit").disabled = true;
    try {
      const project = await api("/api/projects/" + state.project.id + "/edit", {
        method:"PUT", headers:{"Content-Type":"application/json"},
        body: JSON.stringify(state.edit),
      });
      state.project = project;
      inform("Edição salva no computador.");
    } finally {
      state.saving = false;
      byId("save-edit").disabled = false;
    }
  }

  function setExportState(message, isError) {
    const area = byId("export-status");
    area.textContent = message;
    area.style.color = isError ? "#ff889c" : "";
  }

  async function pollExport(job) {
    if (!state.project) return;
    const projectId = job.project_id;
    if (state.timer) clearInterval(state.timer);
    async function check() {
      try {
        const status = await api("/api/projects/" + projectId + "/exports/" + job.id);
        if (status.status === "ready") {
          clearInterval(state.timer);
          state.timer = null;
          byId("export-button").disabled = false;
          setExportState("Exportação concluída! Arquivo pronto.");
          const link = byId("download-export");
          link.href = status.download_url;
          link.classList.remove("hidden");
        } else if (status.status === "failed") {
          clearInterval(state.timer);
          state.timer = null;
          byId("export-button").disabled = false;
          setExportState("Falha: " + (status.error || "erro desconhecido"), true);
        } else {
          setExportState(status.status === "running" ? "Renderizando... (FFmpeg)" : "Aguardando na fila...");
        }
      } catch (error) {
        if (state.timer) clearInterval(state.timer);
        state.timer = null;
        byId("export-button").disabled = false;
        showError(error);
      }
    }
    await check();
    if (state.timer === null && byId("export-button").disabled) {
      state.timer = setInterval(check, 1500);
    }
  }

  async function exportVideo() {
    if (!state.project) return;
    if (!byId("review-ack").checked) {
      inform("Confirme que revisou os direitos e o conteúdo.", true);
      return;
    }
    byId("export-button").disabled = true;
    byId("download-export").classList.add("hidden");
    try {
      await saveEdit();
      const job = await api("/api/projects/" + state.project.id + "/exports", {
        method:"POST", headers:{"Content-Type":"application/json"},
        body: JSON.stringify({acknowledge_review:true}),
      });
      setExportState("Exportação colocada na fila...");
      await pollExport(job);
    } catch (error) {
      byId("export-button").disabled = false;
      showError(error);
    }
  }

  function refreshTranscriptionControl() {
    const button = byId("transcribe-button");
    if (!button) return;
    const project = state.project;
    const allowed = state.whisperAvailable && Boolean(project && project.has_audio && project.duration <= 900);
    button.disabled = !allowed;
    const hint = byId("transcribe-hint");
    if (!state.whisperAvailable) {
      hint.textContent = "Requer whisper-cli e CORTESBYLRM_WHISPER_MODEL configurados localmente.";
    } else if (project && !project.has_audio) {
      hint.textContent = "Este vídeo não possui faixa de áudio.";
    } else if (project && project.duration > 900) {
      hint.textContent = "Versão beta: transcrição automática limitada a 15 minutos.";
    } else {
      hint.textContent = "Reconhecimento offline no seu computador; confira a transcrição antes de publicar.";
    }
  }

  async function transcribeProject() {
    const project = state.project;
    if (!project || !state.whisperAvailable) return;
    const replace = Boolean(state.edit && state.edit.cues && state.edit.cues.length);
    if (replace && !window.confirm("Substituir todas as legendas existentes pela nova transcrição?")) return;
    const button = byId("transcribe-button");
    const status = byId("transcribe-status");
    button.disabled = true;
    status.textContent = "Iniciando transcrição local...";
    try {
      await saveEdit();
      const job = await api("/api/projects/" + project.id + "/transcriptions", {
        method: "POST", headers: {"Content-Type":"application/json"},
        body: JSON.stringify({language: "pt", replace_existing: replace}),
      });
      if (state.transcribeTimer) clearInterval(state.transcribeTimer);
      let done = false;
      const check = async function () {
        if (!state.project || state.project.id !== project.id) {
          done = true;
          if (state.transcribeTimer) clearInterval(state.transcribeTimer);
          state.transcribeTimer = null;
          return;
        }
        try {
          const latest = await api("/api/projects/" + project.id + "/jobs/" + job.id);
          if (latest.status === "ready") {
            done = true;
            if (state.transcribeTimer) clearInterval(state.transcribeTimer);
            state.transcribeTimer = null;
            status.textContent = "Transcrição concluída: " + latest.captions + " legendas. Revise o texto.";
            const refreshed = await api("/api/projects/" + project.id);
            state.project = refreshed;
            state.edit = JSON.parse(JSON.stringify(refreshed.edit));
            renderEditor();
            await loadSuggestions();
            refreshTranscriptionControl();
          } else if (latest.status === "failed") {
            done = true;
            if (state.transcribeTimer) clearInterval(state.transcribeTimer);
            state.transcribeTimer = null;
            status.textContent = "Falha: " + (latest.error || "erro não informado");
            refreshTranscriptionControl();
          } else {
            status.textContent = latest.status === "running" ? "Transcrevendo áudio com Whisper..." : "Aguardando worker...";
          }
        } catch (error) {
          done = true;
          if (state.transcribeTimer) clearInterval(state.transcribeTimer);
          state.transcribeTimer = null;
          refreshTranscriptionControl();
          showError(error);
        }
      };
      await check();
      if (!done) state.transcribeTimer = setInterval(check, 2000);
    } catch (error) {
      refreshTranscriptionControl();
      showError(error);
    }
  }

  function brl(amount) {
    return Number(amount).toLocaleString("pt-BR", {style:"currency",currency:"BRL"});
  }

  async function refreshFinance() {
    const [report, entries] = await Promise.all([api("/api/revenue"), api("/api/publications")]);
    byId("money-estimated").textContent = brl(report.by_status.estimated.amount_brl);
    byId("money-approved").textContent = brl(report.by_status.approved.amount_brl);
    byId("money-paid").textContent = brl(report.received_brl);
    byId("money-count").textContent = report.records + " registros";
    const tbody = byId("money-rows");
    if (!entries.length) {
      tbody.innerHTML = '<tr><td colspan="6">Nenhuma publicação cadastrada.</td></tr>';
      return;
    }
    const statuses = [
      ["estimated", "Estimado"], ["approved", "Aprovado"],
      ["paid", "Recebido"], ["rejected", "Rejeitado"],
    ];
    tbody.innerHTML = entries.map(function (row) {
      const select = '<select data-field="status">' + statuses.map(function (option) {
        return '<option value="' + option[0] + '"' +
          (row.status === option[0] ? ' selected' : '') + '>' + option[1] + '</option>';
      }).join("") + '</select>';
      return '<tr data-row="' + row.id + '">' +
        '<td><strong>' + escapeHtml(row.title || row.campaign || "Corte") +
        '</strong><small>' + escapeHtml(row.platform) +
        (row.campaign ? " · " + escapeHtml(row.campaign) : "") +
        '</small><a target="_blank" rel="noopener noreferrer" href="' +
        escapeHtml(row.url) + '">Abrir publicação ↗</a></td>' +
        '<td><input aria-label="Visualizações totais" data-field="total" type="number" min="0" value="' +
        row.views_total + '"><input aria-label="Visualizações elegíveis" data-field="eligible" type="number" min="0" value="' +
        row.views_eligible + '"></td><td>' + select +
        '</td><td><input data-field="amount" aria-label="Valor em reais" type="number" min="0" step="0.01" value="' +
        escapeHtml(row.amount_brl) + '"></td><td><input data-field="reference" aria-label="Referência do pagamento" type="text" maxlength="300" value="' +
        escapeHtml(row.payment_reference) + '" placeholder="Comprovante"></td><td>' +
        '<button type="button" data-finance-save="' + row.id +
        '" class="btn btn-outline">Atualizar</button></td></tr>';
    }).join("");
  }

  async function createPublication(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const button = byId("money-submit");
    const values = Object.fromEntries(new FormData(form).entries());
    values.views_total = Number(values.views_total);
    values.views_eligible = Number(values.views_eligible);
    button.disabled = true;
    try {
      await api("/api/publications", {
        method: "POST", headers: {"Content-Type":"application/json"},
        body: JSON.stringify(values),
      });
      form.reset();
      inform("Publicação registrada no controle financeiro.");
      await refreshFinance();
    } catch (error) {
      showError(error);
    } finally {
      button.disabled = false;
    }
  }

  async function updatePublication(id, row) {
    const input = function (field) {return row.querySelector('[data-field="' + field + '"]');};
    const fields = {
      status: input("status").value,
      views_total: Number(input("total").value),
      views_eligible: Number(input("eligible").value),
      amount_brl: input("amount").value,
      payment_reference: input("reference").value,
    };
    try {
      await api("/api/publications/" + id, {
        method: "PUT", headers: {"Content-Type":"application/json"},
        body: JSON.stringify(fields),
      });
      inform("Registro atualizado sem criar nova receita.");
      await refreshFinance();
    } catch (error) {
      showError(error);
    }
  }

  function connectHandlers() {
    document.querySelectorAll("[data-tab]").forEach(function (node) {
      node.addEventListener("click", function () {showTab(node.dataset.tab);});
    });
    byId("new-project").addEventListener("click", openUpload);
    byId("money-form").addEventListener("submit", createPublication);
    byId("money-rows").addEventListener("click", function (event) {
      const button = event.target.closest("[data-finance-save]");
      if (!button) return;
      updatePublication(button.dataset.financeSave, button.closest("tr"));
    });
    byId("back-projects").addEventListener("click", function () {showTab("library");});
    byId("save-edit").addEventListener("click", function () {saveEdit().catch(showError);});
    byId("start-slider").addEventListener("input", function (event) {changeRange("start", event.target.value);});
    byId("end-slider").addEventListener("input", function (event) {changeRange("end", event.target.value);});
    byId("start-input").addEventListener("change", function (event) {changeRange("start", event.target.value);});
    byId("end-input").addEventListener("change", function (event) {changeRange("end", event.target.value);});
    byId("mark-in").addEventListener("click", function () {changeRange("start", video.currentTime);});
    byId("mark-out").addEventListener("click", function () {changeRange("end", video.currentTime);});
    byId("play-selection").addEventListener("click", function () {
      if (!state.edit) return;
      video.currentTime = state.edit.start;
      video.play().catch(showError);
    });
    byId("fit-mode").addEventListener("change", function (event) {
      if (!state.edit) return;
      state.edit.fit = event.target.value;
      renderEditor();
    });
    byId("focus-slider").addEventListener("input", function (event) {
      if (!state.edit) return;
      state.edit.focus_x = Number(event.target.value);
      byId("focus-label").textContent = state.edit.focus_x + "%";
      video.style.objectPosition = state.edit.focus_x + "% 50%";
    });
    byId("captions-list").addEventListener("input", function (event) {
      const idx = Number(event.target.dataset.cueIndex);
      if (!Number.isInteger(idx) || !state.edit || !state.edit.cues[idx]) return;
      state.edit.cues[idx].text = event.target.value;
      updatePreviewCaption();
    });
    byId("suggestions").addEventListener("click", function (event) {
      const button = event.target.closest("[data-suggest]");
      if (!button || !state.edit || !state.suggestions) return;
      const suggestion = state.suggestions[Number(button.dataset.suggest)];
      if (!suggestion) return;
      state.edit.start = suggestion.start;
      state.edit.end = suggestion.end;
      video.currentTime = suggestion.start;
      renderEditor();
      inform("Trecho selecionado. Revise antes de exportar.");
    });
    byId("project-list").addEventListener("click", function (event) {
      const button = event.target.closest("[data-open]");
      if (button) openProject(button.dataset.open).catch(showError);
    });
    video.addEventListener("timeupdate", updatePreviewCaption);
    byId("export-button").addEventListener("click", function () {exportVideo().catch(showError);});
    byId("transcribe-button").addEventListener("click", function () {transcribeProject().catch(showError);});
    byId("upload-form").addEventListener("submit", async function (event) {
      event.preventDefault();
      const button = byId("upload-button");
      button.disabled = true;
      button.textContent = "Importando e verificando...";
      inform("");
      try {
        const body = new FormData(event.target);
        const project = await api("/api/projects", {method:"POST",body:body});
        setProject(project);
        inform("Projeto importado. Escolha o trecho e revise.");
        event.target.reset();
      } catch (error) {
        showError(error);
      } finally {
        button.disabled = false;
        button.textContent = "Importar vídeo →";
      }
    });
  }

  async function init() {
    connectHandlers();
    try {
      const health = await api("/api/health");
      byId("health-text").textContent = health.ffmpeg && health.ffprobe ? "FFmpeg OK" : "FFmpeg ausente";
      state.whisperAvailable = Boolean(health.whisper_available);
      refreshTranscriptionControl();
      if (!health.ffmpeg || !health.ffprobe) inform("Instale FFmpeg e FFprobe para importar e exportar.", true);
    } catch (error) {
      byId("health-text").textContent = "indisponível";
      showError(error);
    }
    await refreshLibrary().catch(showError);
  }

  init();
})();
