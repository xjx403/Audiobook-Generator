/* Audiobook Studio v2.0 Frontend Controller */

const state = {
  providers: [],
  providerMap: {},
  ossModels: [],
  emotions: [],
  project: null,
  selectedChapterIdx: null,
  pollTimer: null,
  currentAudioUrl: null,
};

const EMOTION_LABELS = {
  neutral: "平静/中性",
  happy: "开心/笑意",
  sad: "悲伤/低落",
  angry: "愤怒/厉声",
  fearful: "紧张/惊恐",
  surprised: "惊讶/震惊",
  whisper: "低语/轻声",
  excited: "激动/高昂",
  tender: "温柔/深情",
  serious: "沉稳/严肃",
  sarcastic: "冷笑/嘲讽",
};

const $ = (id) => document.getElementById(id);

function showToast(msg, isError = false) {
  const el = document.createElement("div");
  el.className = `toast${isError ? " error" : ""}`;
  el.textContent = msg;
  $("toast-container").appendChild(el);
  setTimeout(() => el.remove(), 3800);
}

async function apiJson(url, options = {}) {
  const resp = await fetch(url, options);
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const data = await resp.json();
      detail = data.detail || detail;
    } catch (_) {}
    throw new Error(detail);
  }
  return resp.json();
}

function playAudioBlob(blob, title) {
  if (state.currentAudioUrl) {
    URL.revokeObjectURL(state.currentAudioUrl);
  }
  state.currentAudioUrl = URL.createObjectURL(blob);
  playAudioUrl(state.currentAudioUrl, title);
}

function playAudioUrl(url, title) {
  $("audition-title").textContent = title;
  const audio = $("audition-audio");
  audio.src = url;
  $("audition-bar").classList.remove("hidden");
  audio.play().catch(() => {});
}

function switchView(viewName) {
  document.querySelectorAll(".studio-view").forEach((el) => el.classList.remove("active"));
  document.querySelectorAll(".nav-tab").forEach((el) => el.classList.remove("active"));
  const target = $(`view-${viewName}`);
  const tab = $(`nav-${viewName}`);
  if (target) target.classList.add("active");
  if (tab) tab.classList.add("active");
}

/* ---------- Bootstrap ---------- */
async function init() {
  bindNavigation();
  bindImportHandlers();
  bindDramaHandlers();
  bindStudioHandlers();
  bindCatalogFilters();

  $("btn-close-audition").addEventListener("click", () => {
    $("audition-audio").pause();
    $("audition-bar").classList.add("hidden");
  });

  try {
    const data = await apiJson("/api/providers");
    state.providers = data.providers;
    state.providerMap = Object.fromEntries(data.providers.map((p) => [p.id, p]));
    state.ossModels = data.open_source_models;
    state.emotions = data.emotions;

    populateProviderControls();
    renderCatalog("all");
    renderOssTable();
    await refreshProjectList();
  } catch (err) {
    showToast(`初始化失败: ${err.message}`, true);
  }
}

function bindNavigation() {
  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });
}

/* ---------- View 1: Import & Chapters ---------- */
function bindImportHandlers() {
  const dropzone = $("dropzone");
  const fileInput = $("file-input");

  dropzone.addEventListener("click", () => fileInput.click());
  dropzone.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") fileInput.click();
  });

  dropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropzone.classList.add("dragover");
  });
  dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
  dropzone.addEventListener("drop", async (e) => {
    e.preventDefault();
    dropzone.classList.remove("dragover");
    if (e.dataTransfer.files.length > 0) {
      await uploadFile(e.dataTransfer.files[0]);
    }
  });

  fileInput.addEventListener("change", async () => {
    if (fileInput.files.length > 0) {
      await uploadFile(fileInput.files[0]);
      fileInput.value = "";
    }
  });

  $("btn-load-sample").addEventListener("click", async () => {
    try {
      const sample = await apiJson("/api/sample-text");
      $("import-title").value = sample.title;
      $("import-author").value = sample.author;
      $("import-text").value = sample.text;
      const proj = await apiJson("/api/projects/from-text", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(sample),
      });
      loadProjectIntoUI(proj);
      await refreshProjectList();
      showToast("已载入多角色示范剧本，可直接进入「02 多角色导演台」体验！");
    } catch (err) {
      showToast(err.message, true);
    }
  });

  $("btn-import-text").addEventListener("click", async () => {
    const text = $("import-text").value.trim();
    if (!text) {
      showToast("请先粘贴书稿正文或上传文件", true);
      return;
    }
    try {
      const proj = await apiJson("/api/projects/from-text", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: $("import-title").value.trim() || "未命名有声书",
          author: $("import-author").value.trim() || "佚名",
          text,
          custom_regex: $("import-regex").value.trim() || null,
        }),
      });
      loadProjectIntoUI(proj);
      await refreshProjectList();
      showToast(`解析成功！共识别 ${proj.chapters.length} 个章节。`);
    } catch (err) {
      showToast(err.message, true);
    }
  });

  $("select-existing-project").addEventListener("change", async (e) => {
    const pid = e.target.value;
    if (!pid) return;
    try {
      const proj = await apiJson(`/api/projects/${pid}`);
      loadProjectIntoUI(proj);
      showToast(`已切换至项目：${proj.metadata.title}`);
    } catch (err) {
      showToast(err.message, true);
    }
  });

  $("btn-save-chapters").addEventListener("click", async () => {
    if (!state.project) return;
    syncEditedChapterToState();
    try {
      const updated = await apiJson(`/api/projects/${state.project.id}/settings`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ chapters: state.project.chapters }),
      });
      loadProjectIntoUI(updated);
      showToast("章节修改已保存");
    } catch (err) {
      showToast(err.message, true);
    }
  });

  $("btn-goto-drama").addEventListener("click", () => switchView("drama"));
}

async function uploadFile(file) {
  const form = new FormData();
  form.append("file", file);
  const title = $("import-title").value.trim();
  const author = $("import-author").value.trim();
  const regex = $("import-regex").value.trim();
  if (title) form.append("title", title);
  if (author) form.append("author", author);
  if (regex) form.append("custom_regex", regex);

  try {
    showToast(`正在解析 ${file.name}...`);
    const proj = await apiJson("/api/projects/upload", { method: "POST", body: form });
    loadProjectIntoUI(proj);
    await refreshProjectList();
    showToast(`文件导入成功，识别出 ${proj.chapters.length} 章`);
  } catch (err) {
    showToast(`导入失败: ${err.message}`, true);
  }
}

async function refreshProjectList() {
  const data = await apiJson("/api/projects");
  const sel = $("select-existing-project");
  sel.innerHTML = `<option value="">切换历史项目 (${data.projects.length})...</option>`;
  for (const p of data.projects) {
    const opt = document.createElement("option");
    opt.value = p.id;
    opt.textContent = `${p.title} (${p.chapter_count}章 · ${p.provider})`;
    if (state.project && state.project.id === p.id) opt.selected = true;
    sel.appendChild(opt);
  }
}

function loadProjectIntoUI(proj) {
  state.project = proj;
  $("active-book-title").textContent = proj.metadata.title;
  $("import-title").value = proj.metadata.title;
  $("import-author").value = proj.metadata.author;

  // Mode toggle
  document.querySelectorAll(".mode-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.mode === proj.mode);
  });

  // Chapters
  renderChapters();

  // TTS settings
  $("tts-provider").value = proj.tts_config.provider;
  onProviderChanged(proj.tts_config.provider, proj.tts_config.model, proj.tts_config.voice);
  $("tts-speed").value = proj.tts_config.speed;
  $("speed-val").textContent = `${Number(proj.tts_config.speed).toFixed(2)}x`;
  $("tts-volume").value = proj.tts_config.volume;
  $("volume-val").textContent = `${Number(proj.tts_config.volume).toFixed(2)}x`;
  $("tts-pitch").value = proj.tts_config.pitch;
  $("pitch-val").textContent = String(proj.tts_config.pitch);

  // Export settings
  $("opt-m4b").checked = proj.export_config.export_m4b;
  $("opt-srt").checked = proj.export_config.export_srt;
  $("opt-resume").checked = proj.export_config.resume;
  $("opt-normalize").checked = proj.export_config.normalize_audio;
  $("opt-concurrency").value = proj.export_config.concurrency;
  $("opt-speaker-pause").value = proj.export_config.speaker_change_pause_ms;
  $("opt-bitrate").value = proj.export_config.bitrate;

  // Cast & Script
  renderCast();
  renderScriptChapterSelector();
  renderProgress(proj.progress);
}

function syncEditedChapterToState() {
  if (!state.project || state.selectedChapterIdx === null) return;
  const ch = state.project.chapters.find((c) => c.index === state.selectedChapterIdx);
  if (ch) {
    ch.title = $("edit-chapter-title").value.trim() || ch.title;
    ch.content = $("edit-chapter-content").value;
    ch.char_count = ch.content.trim().length;
  }
}

function renderChapters() {
  const proj = state.project;
  if (!proj || !proj.chapters.length) {
    $("chapters-empty").classList.remove("hidden");
    $("chapters-workspace").classList.add("hidden");
    $("chapter-summary").textContent = "0 章 · 0 字";
    return;
  }
  $("chapters-empty").classList.add("hidden");
  $("chapters-workspace").classList.remove("hidden");

  const totalChars = proj.chapters.reduce((s, c) => s + (c.char_count || c.content.length), 0);
  $("chapter-summary").textContent = `${proj.chapters.length} 章 · ${totalChars.toLocaleString()} 字`;

  if (state.selectedChapterIdx === null || !proj.chapters.some((c) => c.index === state.selectedChapterIdx)) {
    state.selectedChapterIdx = proj.chapters[0].index;
  }

  const list = $("chapter-list");
  list.innerHTML = "";
  for (const ch of proj.chapters) {
    const row = document.createElement("div");
    row.className = `chapter-row${ch.index === state.selectedChapterIdx ? " selected" : ""}`;
    row.innerHTML = `
      <div class="chapter-row-left">
        <input type="checkbox" ${ch.enabled ? "checked" : ""} aria-label="启用章节 ${ch.title}" />
        <span class="mono" style="color:var(--ink-muted)">#${String(ch.index).padStart(2, "0")}</span>
        <span class="chapter-row-title"></span>
      </div>
      <span class="chapter-chars">${(ch.char_count || ch.content.length).toLocaleString()} 字</span>
    `;
    row.querySelector(".chapter-row-title").textContent = ch.title;
    const cb = row.querySelector("input[type='checkbox']");
    cb.addEventListener("click", (e) => e.stopPropagation());
    cb.addEventListener("change", () => {
      ch.enabled = cb.checked;
    });
    row.addEventListener("click", () => {
      syncEditedChapterToState();
      state.selectedChapterIdx = ch.index;
      renderChapters();
    });
    list.appendChild(row);
  }

  const active = proj.chapters.find((c) => c.index === state.selectedChapterIdx);
  if (active) {
    $("chapter-editor").classList.remove("hidden");
    $("edit-chapter-title").value = active.title;
    $("edit-chapter-content").value = active.content;
  }
}

/* ---------- View 2: Stage 3 AI Drama Director ---------- */
function bindDramaHandlers() {
  document.querySelectorAll(".mode-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      document.querySelectorAll(".mode-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      if (!state.project) return;
      state.project.mode = btn.dataset.mode;
      try {
        await apiJson(`/api/projects/${state.project.id}/settings`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ mode: state.project.mode }),
        });
        showToast(state.project.mode === "drama" ? "已切换为：AI 多角色有声剧模式" : "已切换为：单人旁白模式");
      } catch (err) {
        showToast(err.message, true);
      }
    });
  });

  $("director-engine").addEventListener("change", () => {
    const isLlm = $("director-engine").value === "llm";
    document.querySelectorAll(".llm-only").forEach((el) => el.classList.toggle("hidden", !isLlm));
  });

  $("btn-run-director").addEventListener("click", async () => {
    if (!state.project) {
      showToast("请先在「01 导入与分章」导入一本书或载入示范剧本", true);
      return;
    }
    const btn = $("btn-run-director");
    btn.disabled = true;
    btn.textContent = "导演正在拆解剧本...";
    try {
      const useLlm = $("director-engine").value === "llm";
      const updated = await apiJson(`/api/projects/${state.project.id}/direct`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          llm_config: {
            enabled: useLlm,
            base_url: $("llm-base-url").value.trim() || "https://api.deepseek.com/v1",
            model: $("llm-model").value.trim() || "deepseek-chat",
            api_key: $("llm-api-key").value.trim() || null,
          },
        }),
      });
      loadProjectIntoUI(updated);
      const speakers = Object.keys(updated.cast.characters).length;
      showToast(`拆解完成！共识别 ${speakers} 位角色（含旁白），可试听或微调声线。`);
    } catch (err) {
      showToast(`剧本拆解失败: ${err.message}`, true);
    } finally {
      btn.disabled = false;
      btn.textContent = "一键拆解多角色剧本";
    }
  });

  $("btn-save-cast").addEventListener("click", async () => {
    if (!state.project) return;
    try {
      const updated = await apiJson(`/api/projects/${state.project.id}/cast`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ characters: state.project.cast.characters }),
      });
      loadProjectIntoUI(updated);
      showToast("角色配音表已保存");
    } catch (err) {
      showToast(err.message, true);
    }
  });

  $("script-chapter-select").addEventListener("change", () => renderScriptLines());

  $("btn-save-script").addEventListener("click", async () => {
    if (!state.project) return;
    const chIdx = Number($("script-chapter-select").value);
    const script = state.project.scripts[chIdx] || state.project.scripts[String(chIdx)];
    if (!script) return;
    try {
      const updated = await apiJson(`/api/projects/${state.project.id}/chapters/${chIdx}/script`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(script),
      });
      loadProjectIntoUI(updated);
      showToast("本集剧本修改已保存");
    } catch (err) {
      showToast(err.message, true);
    }
  });
}

function renderCast() {
  const container = $("cast-list");
  if (!state.project || !Object.keys(state.project.cast.characters || {}).length) {
    container.innerHTML = `<div class="empty-state"><p>点击「一键拆解多角色剧本」后，自动提取角色并分配专属声线。</p></div>`;
    return;
  }

  container.innerHTML = "";
  const defaultPid = state.project.tts_config.provider;
  const chars = Object.values(state.project.cast.characters);
  chars.sort((a, b) => (a.name === "旁白" ? -1 : b.name === "旁白" ? 1 : b.line_count - a.line_count));

  for (const profile of chars) {
    const activePid = profile.provider || defaultPid;
    const prov = state.providerMap[activePid] || state.providers[0];
    const voices = prov ? prov.preset_voices : [];

    const row = document.createElement("div");
    row.className = "cast-row";
    row.innerHTML = `
      <div class="cast-row-head">
        <span class="cast-name"></span>
        <div class="cast-badges">
          <span class="tag ${profile.name === "旁白" ? "narrator" : ""}">${profile.gender}</span>
          <span class="tag mono">${profile.line_count} 句</span>
          <button class="btn btn-small btn-secondary btn-test-char">试听</button>
        </div>
      </div>
      <div class="cast-controls">
        <select class="cast-provider-sel" aria-label="角色引擎">
          <option value="">跟随默认 (${defaultPid})</option>
        </select>
        <select class="cast-voice-sel" aria-label="角色音色"></select>
      </div>
      <div class="cast-tuning">
        <span>语速 <strong class="mono char-speed-lbl">${Number(profile.speed).toFixed(2)}x</strong></span>
        <input class="char-speed" type="range" min="0.7" max="1.4" step="0.05" value="${profile.speed}" />
        <span>音调 <strong class="mono char-pitch-lbl">${profile.pitch}</strong></span>
        <input class="char-pitch" type="range" min="-8" max="8" step="1" value="${profile.pitch}" />
      </div>
    `;
    row.querySelector(".cast-name").textContent = profile.name;

    const pSel = row.querySelector(".cast-provider-sel");
    for (const p of state.providers) {
      const opt = document.createElement("option");
      opt.value = p.id;
      opt.textContent = p.name;
      if (profile.provider === p.id) opt.selected = true;
      pSel.appendChild(opt);
    }

    const vSel = row.querySelector(".cast-voice-sel");
    const fillVoices = (pid, selectedVoice) => {
      vSel.innerHTML = "";
      const list = (state.providerMap[pid] || {}).preset_voices || [];
      let found = false;
      for (const v of list) {
        const opt = document.createElement("option");
        opt.value = v.id;
        opt.textContent = v.name;
        if (v.id === selectedVoice) {
          opt.selected = true;
          found = true;
        }
        vSel.appendChild(opt);
      }
      if (!found && selectedVoice) {
        const opt = document.createElement("option");
        opt.value = selectedVoice;
        opt.textContent = `自定义 (${selectedVoice})`;
        opt.selected = true;
        vSel.appendChild(opt);
      }
    };
    fillVoices(activePid, profile.voice);

    pSel.addEventListener("change", () => {
      profile.provider = pSel.value || null;
      const newPid = profile.provider || defaultPid;
      const newVoices = (state.providerMap[newPid] || {}).preset_voices || [];
      profile.voice = newVoices.length ? newVoices[0].id : "";
      fillVoices(newPid, profile.voice);
    });
    vSel.addEventListener("change", () => {
      profile.voice = vSel.value;
    });

    const speedInput = row.querySelector(".char-speed");
    speedInput.addEventListener("input", () => {
      profile.speed = Number(speedInput.value);
      row.querySelector(".char-speed-lbl").textContent = `${profile.speed.toFixed(2)}x`;
    });
    const pitchInput = row.querySelector(".char-pitch");
    pitchInput.addEventListener("input", () => {
      profile.pitch = Number(pitchInput.value);
      row.querySelector(".char-pitch-lbl").textContent = String(profile.pitch);
    });

    row.querySelector(".btn-test-char").addEventListener("click", async () => {
      const sampleLine = profile.name === "旁白"
        ? "细雨打在青瓦上，茶楼里一片寂静。"
        : `你好，我是${profile.name}，这段台词正在试听我的专属音色。`;
      await requestPreview({
        text: sampleLine,
        provider: profile.provider || defaultPid,
        voice: profile.voice,
        speed: profile.speed,
        pitch: profile.pitch,
        emotion: "neutral",
        label: `角色试听 · ${profile.name}`,
      });
    });

    container.appendChild(row);
  }
}

function renderScriptChapterSelector() {
  const sel = $("script-chapter-select");
  sel.innerHTML = "";
  if (!state.project) return;
  const scripts = state.project.scripts || {};
  const keys = Object.keys(scripts).map(Number).sort((a, b) => a - b);
  if (!keys.length) {
    $("script-lines").innerHTML = `<div class="empty-state"><p>尚未拆解剧本，请先点击上方「一键拆解多角色剧本」。</p></div>`;
    return;
  }
  for (const k of keys) {
    const sc = scripts[k] || scripts[String(k)];
    const opt = document.createElement("option");
    opt.value = String(k);
    opt.textContent = `第 ${k} 章：${sc.chapter_title} (${sc.lines.length} 句)`;
    sel.appendChild(opt);
  }
  renderScriptLines();
}

function renderScriptLines() {
  const container = $("script-lines");
  if (!state.project) return;
  const chIdx = $("script-chapter-select").value;
  const script = state.project.scripts[chIdx] || state.project.scripts[Number(chIdx)];
  if (!script || !script.lines.length) {
    container.innerHTML = `<div class="empty-state"><p>本章暂无剧本台词。</p></div>`;
    return;
  }

  const speakers = Object.keys(state.project.cast.characters || { 旁白: {} });
  container.innerHTML = "";

  for (const line of script.lines) {
    const card = document.createElement("div");
    card.className = `script-line${line.is_dialogue ? " is-dialogue" : ""}`;
    card.innerHTML = `
      <div class="script-line-bar">
        <span class="mono" style="color:var(--ink-muted)">${line.id}</span>
        <select class="line-speaker" aria-label="说话人"></select>
        <select class="line-emotion" aria-label="情绪"></select>
        <input class="line-pause mono" type="number" min="0" max="2000" step="50" value="${line.pause_after_ms}" style="width:82px" title="句后停顿毫秒" />
        <button class="btn btn-small btn-secondary btn-test-line" style="margin-left:auto">试听此句</button>
      </div>
      <textarea class="line-text" rows="2"></textarea>
    `;

    const sSel = card.querySelector(".line-speaker");
    const spList = speakers.includes(line.speaker) ? speakers : [...speakers, line.speaker];
    for (const sp of spList) {
      const opt = document.createElement("option");
      opt.value = sp;
      opt.textContent = sp;
      if (sp === line.speaker) opt.selected = true;
      sSel.appendChild(opt);
    }
    sSel.addEventListener("change", () => {
      line.speaker = sSel.value;
      line.is_dialogue = line.speaker !== "旁白";
      card.classList.toggle("is-dialogue", line.is_dialogue);
    });

    const eSel = card.querySelector(".line-emotion");
    for (const emo of state.emotions) {
      const opt = document.createElement("option");
      opt.value = emo;
      opt.textContent = EMOTION_LABELS[emo] || emo;
      if (emo === line.emotion) opt.selected = true;
      eSel.appendChild(opt);
    }
    eSel.addEventListener("change", () => {
      line.emotion = eSel.value;
    });

    const pInp = card.querySelector(".line-pause");
    pInp.addEventListener("change", () => {
      line.pause_after_ms = Number(pInp.value) || 300;
    });

    const tArea = card.querySelector(".line-text");
    tArea.value = line.text;
    tArea.addEventListener("input", () => {
      line.text = tArea.value;
    });

    card.querySelector(".btn-test-line").addEventListener("click", async () => {
      const profile = (state.project.cast.characters || {})[line.speaker];
      const pid = (profile && profile.provider) || state.project.tts_config.provider;
      const voice = (profile && profile.voice) || state.project.tts_config.voice;
      await requestPreview({
        text: line.text,
        provider: pid,
        voice,
        speed: profile ? profile.speed : 1.0,
        pitch: profile ? profile.pitch : 0,
        emotion: line.emotion,
        instruction: line.instruction || null,
        label: `[${line.speaker} · ${EMOTION_LABELS[line.emotion] || line.emotion}]`,
      });
    });

    container.appendChild(card);
  }
}

/* ---------- View 3: TTS Studio & Synthesis ---------- */
function populateProviderControls() {
  const pSel = $("tts-provider");
  pSel.innerHTML = "";
  for (const p of state.providers) {
    const opt = document.createElement("option");
    opt.value = p.id;
    opt.textContent = `[${p.tier}] ${p.name}`;
    pSel.appendChild(opt);
  }

  const eSel = $("preview-emotion");
  eSel.innerHTML = "";
  for (const emo of state.emotions) {
    const opt = document.createElement("option");
    opt.value = emo;
    opt.textContent = EMOTION_LABELS[emo] || emo;
    eSel.appendChild(opt);
  }

  onProviderChanged("edge");
}

function onProviderChanged(pid, selectedModel = null, selectedVoice = null) {
  const prov = state.providerMap[pid];
  if (!prov) return;

  $("provider-status-pill").textContent = prov.configured
    ? prov.requires_api_key ? "环境变量已就绪" : "免费免 Key 可用"
    : `需填写 API Key`;

  // Models
  const mSel = $("tts-model");
  mSel.innerHTML = "";
  for (const m of prov.recommended_models) {
    const opt = document.createElement("option");
    opt.value = m;
    opt.textContent = m;
    if ((selectedModel || prov.default_model) === m) opt.selected = true;
    mSel.appendChild(opt);
  }

  // Voices
  const vSel = $("tts-voice");
  vSel.innerHTML = "";
  for (const v of prov.preset_voices) {
    const opt = document.createElement("option");
    opt.value = v.id;
    opt.textContent = `${v.name}`;
    if (selectedVoice === v.id) opt.selected = true;
    vSel.appendChild(opt);
  }

  // Auth box
  const authBox = $("provider-auth-box");
  if (prov.id === "edge") {
    authBox.classList.add("hidden");
  } else {
    authBox.classList.remove("hidden");
    $("api-key-label").textContent = prov.env_vars.length
      ? `API Key / Token（留空读 ${prov.env_vars[0]}）`
      : "API Key（本地开源服务可留空）";
    $("tts-base-url").placeholder = prov.default_base_url || "自定义服务地址";
    $("provider-note").textContent = prov.notes || prov.best_for;

    const extraRow = $("provider-extra-row");
    if (prov.id === "volcengine") {
      extraRow.classList.remove("hidden");
      $("extra-field-label").textContent = "火山引擎 APP ID (VOLCENGINE_APP_ID)";
      $("tts-extra-value").placeholder = "填火山控制台语音合成 APP ID";
    } else if (prov.id === "azure") {
      extraRow.classList.remove("hidden");
      $("extra-field-label").textContent = "Azure Region (AZURE_SPEECH_REGION)";
      $("tts-extra-value").placeholder = "例如：eastasia / japaneast";
    } else if (prov.id === "minimax") {
      extraRow.classList.remove("hidden");
      $("extra-field-label").textContent = "MiniMax GroupId（可选，旧账号需要）";
      $("tts-extra-value").placeholder = "留空或填 GroupId";
    } else {
      extraRow.classList.add("hidden");
    }
  }
}

function collectTtsConfig() {
  const pid = $("tts-provider").value;
  const extra = {};
  const extraVal = $("tts-extra-value").value.trim();
  if (extraVal) {
    if (pid === "volcengine") extra.app_id = extraVal;
    if (pid === "azure") extra.region = extraVal;
    if (pid === "minimax") extra.group_id = extraVal;
  }
  return {
    provider: pid,
    model: $("tts-model").value || null,
    voice: $("tts-custom-voice").value.trim() || $("tts-voice").value,
    speed: Number($("tts-speed").value),
    volume: Number($("tts-volume").value),
    pitch: Number($("tts-pitch").value),
    api_key: $("tts-api-key").value.trim() || null,
    base_url: $("tts-base-url").value.trim() || null,
    extra,
  };
}

function collectExportConfig() {
  return {
    export_mp3: true,
    export_m4b: $("opt-m4b").checked,
    export_srt: $("opt-srt").checked,
    resume: $("opt-resume").checked,
    normalize_audio: $("opt-normalize").checked,
    concurrency: Number($("opt-concurrency").value) || 3,
    speaker_change_pause_ms: Number($("opt-speaker-pause").value) || 480,
    bitrate: $("opt-bitrate").value,
  };
}

function bindStudioHandlers() {
  $("tts-provider").addEventListener("change", async () => {
    const pid = $("tts-provider").value;
    onProviderChanged(pid);
    if (state.project) {
      try {
        const updated = await apiJson(`/api/projects/${state.project.id}/settings`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ tts_config: collectTtsConfig(), remap_cast_voices: true }),
        });
        state.project = updated;
        renderCast();
        showToast(`已切换引擎至 ${state.providerMap[pid].name}，并自动重配角色音色。`);
      } catch (err) {
        showToast(err.message, true);
      }
    }
  });

  $("tts-speed").addEventListener("input", () => {
    $("speed-val").textContent = `${Number($("tts-speed").value).toFixed(2)}x`;
  });
  $("tts-volume").addEventListener("input", () => {
    $("volume-val").textContent = `${Number($("tts-volume").value).toFixed(2)}x`;
  });
  $("tts-pitch").addEventListener("input", () => {
    $("pitch-val").textContent = $("tts-pitch").value;
  });

  $("btn-preview-voice").addEventListener("click", async () => {
    const cfg = collectTtsConfig();
    await requestPreview({
      ...cfg,
      text: $("preview-text").value.trim(),
      emotion: $("preview-emotion").value,
      label: `音色试听 · ${cfg.provider} / ${cfg.voice}`,
    });
  });

  $("btn-start-generate").addEventListener("click", () => startSynthesis(null));
}

async function requestPreview(opts) {
  try {
    showToast("正在合成试听音频...");
    const resp = await fetch("/api/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text: opts.text,
        provider: opts.provider,
        model: opts.model || null,
        voice: opts.voice,
        speed: opts.speed ?? 1.0,
        volume: opts.volume ?? 1.0,
        pitch: opts.pitch ?? 0,
        emotion: opts.emotion || "neutral",
        instruction: opts.instruction || null,
        api_key: opts.api_key || $("tts-api-key").value.trim() || null,
        base_url: opts.base_url || $("tts-base-url").value.trim() || null,
        extra: opts.extra || collectTtsConfig().extra,
      }),
    });
    if (!resp.ok) {
      let detail = `HTTP ${resp.status}`;
      try {
        detail = (await resp.json()).detail || detail;
      } catch (_) {}
      throw new Error(detail);
    }
    const blob = await resp.blob();
    playAudioBlob(blob, opts.label || "语音试听");
  } catch (err) {
    showToast(`试听失败: ${err.message}`, true);
  }
}

async function startSynthesis(forceChapters = null) {
  if (!state.project) {
    showToast("请先导入书籍或载入示范剧本", true);
    switchView("import");
    return;
  }
  const btn = $("btn-start-generate");
  btn.disabled = true;
  try {
    await apiJson(`/api/projects/${state.project.id}/generate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        force_chapters: forceChapters,
        tts_config: collectTtsConfig(),
        export_config: collectExportConfig(),
        mode: state.project.mode,
      }),
    });
    showToast("已启动后台音频合成任务！");
    pollProgress();
  } catch (err) {
    showToast(`启动失败: ${err.message}`, true);
    btn.disabled = false;
  }
}

function pollProgress() {
  if (state.pollTimer) clearInterval(state.pollTimer);
  const tick = async () => {
    if (!state.project) return;
    try {
      const prog = await apiJson(`/api/projects/${state.project.id}/progress`);
      state.project.progress = prog;
      renderProgress(prog);
      if (prog.status !== "running") {
        clearInterval(state.pollTimer);
        state.pollTimer = null;
        $("btn-start-generate").disabled = false;
        if (prog.status === "completed") showToast("有声书合成完成！");
      }
    } catch (_) {}
  };
  tick();
  state.pollTimer = setInterval(tick, 1100);
}

function formatDuration(ms) {
  if (!ms) return "00:00";
  const sec = Math.round(ms / 1000);
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

function renderProgress(prog) {
  const badge = $("job-status-badge");
  const statusMap = { idle: "等待启动", running: "合成中...", completed: "已完成", failed: "合成失败" };
  badge.className = `status-pill ${prog.status}`;
  badge.textContent = statusMap[prog.status] || prog.status;

  $("progress-message").textContent = prog.message || "配置好引擎后，点击「开始合成有声书」。";
  $("progress-ratio").textContent = `${prog.completed_chapters} / ${prog.total_chapters}`;
  const pct = prog.total_chapters > 0 ? Math.round((prog.completed_chapters / prog.total_chapters) * 100) : 0;
  $("progress-bar").style.width = `${pct}%`;

  const dlWrap = $("bundle-downloads");
  const m4bBtn = $("dl-m4b");
  const zipBtn = $("dl-zip");
  if (state.project && (prog.m4b_file || prog.zip_file)) {
    dlWrap.classList.remove("hidden");
    if (prog.m4b_file) {
      m4bBtn.classList.remove("hidden");
      m4bBtn.href = `/api/projects/${state.project.id}/download?kind=m4b&t=${Date.now()}`;
    } else {
      m4bBtn.classList.add("hidden");
    }
    if (prog.zip_file) {
      zipBtn.classList.remove("hidden");
      zipBtn.href = `/api/projects/${state.project.id}/download?kind=zip&t=${Date.now()}`;
    } else {
      zipBtn.classList.add("hidden");
    }
  } else {
    dlWrap.classList.add("hidden");
  }

  const container = $("chapter-results");
  if (!prog.chapters || !prog.chapters.length) {
    container.innerHTML = `<div class="empty-state"><p>合成完成后，各章节 MP3、同步字幕 SRT、在线播放与单章重生成按钮会显示在这里。</p></div>`;
    return;
  }

  container.innerHTML = "";
  for (const ch of prog.chapters) {
    const row = document.createElement("div");
    row.className = "result-row";
    const sub = ch.error
      ? ch.error
      : ch.status === "running"
        ? `句段进度 ${ch.lines_done}/${ch.lines_total}`
        : `时长 ${formatDuration(ch.duration_ms)}`;

    row.innerHTML = `
      <div class="result-info">
        <div class="result-title"></div>
        <div class="result-sub mono"></div>
      </div>
      <div class="result-actions">
        <span class="status-pill ${ch.status}">${ch.status}</span>
      </div>
    `;
    row.querySelector(".result-title").textContent = `#${String(ch.chapter_index).padStart(2, "0")} ${ch.title}`;
    row.querySelector(".result-sub").textContent = sub;

    const actions = row.querySelector(".result-actions");
    if (state.project && ch.mp3_file) {
      const mp3Url = `/api/projects/${state.project.id}/download?kind=chapter&index=${ch.chapter_index}&t=${Date.now()}`;
      const playBtn = document.createElement("button");
      playBtn.className = "btn btn-small btn-secondary";
      playBtn.textContent = "播放";
      playBtn.addEventListener("click", () => playAudioUrl(mp3Url, ch.title));
      actions.appendChild(playBtn);

      const mp3Link = document.createElement("a");
      mp3Link.className = "btn btn-small btn-secondary";
      mp3Link.href = mp3Url;
      mp3Link.download = "";
      mp3Link.textContent = "MP3";
      actions.appendChild(mp3Link);
    }
    if (state.project && ch.srt_file) {
      const srtLink = document.createElement("a");
      srtLink.className = "btn btn-small btn-secondary";
      srtLink.href = `/api/projects/${state.project.id}/download?kind=srt&index=${ch.chapter_index}`;
      srtLink.download = "";
      srtLink.textContent = "SRT";
      actions.appendChild(srtLink);
    }
    if (prog.status !== "running") {
      const regenBtn = document.createElement("button");
      regenBtn.className = "btn btn-small btn-secondary";
      regenBtn.textContent = "重生成";
      regenBtn.addEventListener("click", () => startSynthesis([ch.chapter_index]));
      actions.appendChild(regenBtn);
    }
    container.appendChild(row);
  }
}

/* ---------- View 4: 2026 TTS Market Catalog ---------- */
function bindCatalogFilters() {
  document.querySelectorAll(".filter-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      document.querySelectorAll(".filter-chip").forEach((c) => c.classList.remove("active"));
      chip.classList.add("active");
      renderCatalog(chip.dataset.filter);
    });
  });
}

function renderCatalog(filter) {
  const grid = $("catalog-grid");
  grid.innerHTML = "";

  const filtered = state.providers.filter((p) => {
    if (filter === "all") return true;
    if (filter === "free") return p.category === "free" || p.category === "open_source_compat";
    return p.category === filter;
  });

  for (const p of filtered) {
    const card = document.createElement("article");
    card.className = "provider-card";
    card.innerHTML = `
      <div>
        <div class="provider-card-head">
          <div>
            <h3></h3>
            <span class="mono" style="color:var(--ink-muted)">ID: ${p.id} · 默认模型: ${p.default_model}</span>
          </div>
          <span class="tier-badge ${p.tier === "Free" ? "free" : ""}">${p.tier}</span>
        </div>
        <div class="provider-specs" style="margin-top:12px">
          <div><strong>中文表现：</strong>${p.zh_quality}</div>
          <div><strong>英文表现：</strong>${p.en_quality}</div>
          <div><strong>参考价格：</strong>${p.pricing_summary}</div>
          <div><strong>最适合场景：</strong>${p.best_for}</div>
        </div>
        <div class="capability-row" style="margin-top:10px">
          ${p.supports_emotion ? '<span class="cap-chip">原生情绪控制</span>' : ""}
          ${p.supports_cloning ? '<span class="cap-chip">声音克隆</span>' : ""}
          ${p.supports_multi_dialect ? '<span class="cap-chip">多方言/口音</span>' : ""}
          ${!p.requires_api_key ? '<span class="cap-chip">免 Key 可用</span>' : ""}
        </div>
      </div>
      <div class="provider-card-foot">
        <a href="${p.docs_url}" target="_blank" rel="noopener">官方文档 ↗</a>
        <button class="btn btn-small btn-primary btn-use-provider">选用此引擎</button>
      </div>
    `;
    card.querySelector("h3").textContent = p.name;
    card.querySelector(".btn-use-provider").addEventListener("click", () => {
      $("tts-provider").value = p.id;
      onProviderChanged(p.id);
      switchView("studio");
      showToast(`已在合成台选中：${p.name}`);
    });
    grid.appendChild(card);
  }
}

function renderOssTable() {
  const tbody = $("oss-table-body");
  tbody.innerHTML = "";
  for (const m of state.ossModels) {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><strong><a href="${m.repo_url}" target="_blank" rel="noopener" style="color:var(--ink-primary)">${m.name}</a></strong></td>
      <td class="mono">${m.license}</td>
      <td>${m.languages}</td>
      <td class="mono">${m.vram_hint}</td>
      <td>${m.cloning ? "克隆" : "预置"}${m.emotion ? " + 情绪" : ""}</td>
      <td>${m.strength}</td>
    `;
    tbody.appendChild(tr);
  }
}

document.addEventListener("DOMContentLoaded", init);
