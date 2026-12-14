(() => {
  "use strict";

  const DEV_GATES = ["G1", "G2", "G3", "G4"];
  const DEV_DELIVERY = ["P5", "P6", "P7", "P8", "P11"];
  const DEBUG_STAGES = ["O1", "O2"];
  const KNOWN_STAGES = new Set([...DEV_GATES, ...DEV_DELIVERY, ...DEBUG_STAGES]);

  const STAGE_NAMES = {
    G1: "需求理解",
    G2: "方案设计",
    G3: "编码实现",
    G4: "单测验收",
    P5: "独立评审",
    P6: "测试方案",
    P7: "执行验证",
    P8: "提测发布",
    P11: "上线观察",
    O1: "取证",
    O2: "结论",
  };

  const PROJ_DOT_COLORS = ["#1d6f67", "#2563eb", "#d97706", "#7c3aed", "#db2777", "#0891b2"];

  const state = {
    tab: "board",
    mountedTab: "",
    autoRefresh: false,
    autoTimer: null,
    suppressNextHashLoad: false,
    // Board state
    boardData: null,
    boardKpi: "active", // active | stuck | readonly | today | closed
    boardSearch: "",
    boardProject: "",
    boardStage: "",
    // Overview state
    overviewData: null,
    overviewSearch: "",
    selectedProjectId: "",
    selectedFlowId: "",
    selectedStepId: "",
    detailMode: "detail", // detail | toml | profile
    // Doctor state
    doctorData: null,
    doctorProjectId: "",
    doctorFlowId: "",
    // Drawer state
    drawerOpen: false,
    drawerReqSeq: 0,
    drawerRun: null,
    drawerArtifactName: "",
  };

  const $ = (id) => document.getElementById(id);

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function safeDecode(segment) {
    try {
      return decodeURIComponent(segment);
    } catch {
      return segment;
    }
  }

  function showToast(msg) {
    const el = $("toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(() => el.classList.add("hidden"), 2200);
  }

  async function copyText(text, label) {
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
      } else {
        const ta = document.createElement("textarea");
        ta.value = text;
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
      }
      showToast(`已复制${label ? "：" + label : ""}`);
    } catch {
      showToast("复制失败，请手动选中复制");
    }
  }

  async function fetchJson(url) {
    const res = await fetch(url, { cache: "no-store" });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.error || `HTTP ${res.status}`);
    }
    return data;
  }

  function projectColor(name) {
    let hash = 0;
    const str = String(name || "");
    for (let i = 0; i < str.length; i++) {
      hash = (hash * 31 + str.charCodeAt(i)) >>> 0;
    }
    return PROJ_DOT_COLORS[hash % PROJ_DOT_COLORS.length];
  }

  function gateBadgeHtml(gateType, gateLabel) {
    const safeType = escapeHtml(gateType || "auto");
    const safeLabel = escapeHtml(gateLabel || gateType || "自动通过");
    return `<span class="badge gate-${safeType}"><span class="gate-dot"></span>${safeLabel}</span>`;
  }

  function flowIconSvg(flow) {
    if (flow.kind === "debug") {
      return `<svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7"><circle cx="9" cy="9" r="5.5"/><path d="m13.3 13.3 3.5 3.5" stroke-linecap="round"/></svg>`;
    }
    if (flow.kind === "sop") {
      return `<svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7"><ellipse cx="10" cy="5.5" rx="5.5" ry="2.3"/><path d="M4.5 5.5v9c0 1.3 2.5 2.3 5.5 2.3s5.5-1 5.5-2.3v-9"/><path d="M4.5 10c0 1.3 2.5 2.3 5.5 2.3s5.5-1 5.5-2.3"/></svg>`;
    }
    if (String(flow.id || "").includes("lite")) {
      return `<svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M11 2.5 5 11h5l-1 6.5 6-8.5h-5l1-6.5Z" stroke-linejoin="round"/></svg>`;
    }
    return `<svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7"><circle cx="6" cy="5" r="2"/><circle cx="14" cy="7" r="2"/><circle cx="6" cy="15" r="2"/><path d="M6 7v6M14 9c0 3-4 2-8 4" stroke-linecap="round"/></svg>`;
  }

  function projectWaveSvg(isActive, toneIdx) {
    const sunColors = ["#e2b068", "#d7a078", "#89abc6", "#7eb39c", "#a792c4"];
    const fill1 = isActive ? "rgba(255,255,255,0.08)" : "rgba(15,23,42,0.05)";
    const fill2 = isActive ? "rgba(255,255,255,0.13)" : "rgba(15,23,42,0.09)";
    const sun = isActive ? "#d8a45c" : sunColors[(toneIdx + 1) % sunColors.length];
    return `
      <svg class="proj-card-bg" viewBox="0 0 320 120" preserveAspectRatio="none" aria-hidden="true">
        <circle cx="246" cy="40" r="14" fill="${sun}" opacity="${isActive ? "0.78" : "0.62"}" />
        <path d="M0 92 Q68 62 142 84 T320 74 L320 120 L0 120 Z" fill="${fill1}" />
        <path d="M0 105 Q102 74 202 96 T320 88 L320 120 L0 120 Z" fill="${fill2}" />
      </svg>
    `;
  }

  function renderSafeMarkdown(mdText) {
    const lines = String(mdText || "").split(/\r?\n/);
    const out = [];
    let inList = false;
    let inCode = false;
    let codeBuf = [];

    const inlineFormat = (line) =>
      escapeHtml(line)
        .replace(/`([^`]+)`/g, "<code>$1</code>")
        .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");

    const closeList = () => {
      if (inList) {
        out.push("</ul>");
        inList = false;
      }
    };

    for (const raw of lines) {
      if (raw.trim().startsWith("```")) {
        closeList();
        if (inCode) {
          out.push(`<pre class="code-pre">${escapeHtml(codeBuf.join("\n"))}</pre>`);
          codeBuf = [];
          inCode = false;
        } else {
          inCode = true;
        }
        continue;
      }
      if (inCode) {
        codeBuf.push(raw);
        continue;
      }
      const trimmed = raw.trim();
      if (!trimmed) {
        closeList();
        continue;
      }
      const hMatch = /^(#{1,3})\s+(.*)$/.exec(trimmed);
      if (hMatch) {
        closeList();
        const lvl = hMatch[1].length;
        out.push(`<h${lvl}>${inlineFormat(hMatch[2])}</h${lvl}>`);
        continue;
      }
      if (/^[-*]\s+/.test(trimmed)) {
        if (!inList) {
          out.push("<ul>");
          inList = true;
        }
        out.push(`<li>${inlineFormat(trimmed.replace(/^[-*]\s+/, ""))}</li>`);
        continue;
      }
      closeList();
      out.push(`<p>${inlineFormat(trimmed)}</p>`);
    }
    if (inCode && codeBuf.length) {
      out.push(`<pre class="code-pre">${escapeHtml(codeBuf.join("\n"))}</pre>`);
    }
    closeList();
    return out.join("") || `<p class="page-meta">（空文档）</p>`;
  }

  /* ==================== ROUTING ==================== */
  function parseHash() {
    const raw = (window.location.hash || "#/board").replace(/^#\/?/, "");
    const parts = raw.split("/").filter(Boolean).map(safeDecode);
    const tab = parts[0] || "board";
    if (tab === "overview") {
      state.tab = "overview";
      state.selectedProjectId = parts[1] || "";
      state.selectedFlowId = parts[2] || "";
      state.selectedStepId = parts[3] || "";
    } else if (tab === "capabilities") {
      state.tab = "capabilities";
      state.doctorProjectId = parts[1] || "";
      state.doctorFlowId = parts[2] || "";
    } else {
      state.tab = "board";
    }
  }

  function updateHash(path, { suppressLoad = false } = {}) {
    const next = `#/${path.replace(/^\/+/, "")}`;
    if (window.location.hash !== next) {
      if (suppressLoad) state.suppressNextHashLoad = true;
      window.location.hash = next;
      return true;
    }
    return false;
  }

  function syncNavTabs() {
    document.querySelectorAll(".nav-tab").forEach((el) => {
      el.classList.toggle("active", el.dataset.tab === state.tab);
    });
  }

  /* ==================== DATA LOADERS ==================== */
  async function loadCurrentTab() {
    syncNavTabs();
    const main = $("appMain");
    try {
      if (state.tab === "board") {
        state.boardData = await fetchJson("/api/board?include_closed=1");
        updateHeaderMeta(state.boardData.version, state.boardData.generated_at);
        renderBoard();
      } else if (state.tab === "overview") {
        state.overviewData = await fetchJson("/api/overview");
        updateHeaderMeta(state.overviewData.version, state.overviewData.generated_at);
        renderOverview();
      } else if (state.tab === "capabilities") {
        const qs = new URLSearchParams();
        if (state.doctorFlowId && state.doctorProjectId) {
          qs.set("project", state.doctorProjectId);
          qs.set("flow", state.doctorFlowId);
        }
        const suffix = qs.toString() ? `?${qs.toString()}` : "";
        state.doctorData = await fetchJson(`/api/doctor${suffix}`);
        updateHeaderMeta(state.doctorData.version, state.doctorData.generated_at);
        renderCapabilities();
      }
    } catch (err) {
      state.mountedTab = "";
      main.innerHTML = `<div class="empty-box">加载失败：${escapeHtml(err.message)}</div>`;
    }
  }

  function updateHeaderMeta(version, generatedAt) {
    if (version) $("versionBadge").textContent = `v${version}`;
    if (generatedAt) $("syncStamp").textContent = `更新于 ${generatedAt}`;
  }

  function bindImeSafeSearch(inputEl, onChange) {
    let composing = false;
    inputEl.addEventListener("compositionstart", () => {
      composing = true;
    });
    inputEl.addEventListener("compositionend", (e) => {
      composing = false;
      onChange(e.target.value);
    });
    inputEl.addEventListener("input", (e) => {
      if (composing || e.isComposing) return;
      onChange(e.target.value);
    });
  }

  /* ==================== TAB 1: BOARD ==================== */
  function getFilteredBoardCards() {
    const data = state.boardData;
    if (!data) return [];
    const q = state.boardSearch.trim().toLowerCase();
    return (data.cards || []).filter((c) => {
      if (state.boardKpi === "active" && c.run_status !== "active") return false;
      if (state.boardKpi === "stuck" && !c.is_stuck) return false;
      if (state.boardKpi === "readonly" && !c.is_readonly) return false;
      if (state.boardKpi === "today" && !c.is_updated_today) return false;
      if (state.boardKpi === "closed" && c.run_status === "active") return false;

      if (state.boardProject && c.project_id !== state.boardProject) return false;
      if (state.boardStage) {
        if (state.boardStage === "__SOP__") {
          if (KNOWN_STAGES.has(c.stage) && c.flow_kind !== "sop") return false;
        } else if (c.stage !== state.boardStage) {
          return false;
        }
      }
      if (q) {
        const hay = `${c.title} ${c.run_id} ${c.branch} ${c.project} ${c.flow} ${c.stage}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function ensureBoardShell() {
    if (state.mountedTab === "board" && $("boardDynamic")) return;
    state.mountedTab = "board";
    $("appMain").innerHTML = `
      <div class="page-head">
        <div class="page-title-group">
          <h1 class="page-title">流程看板</h1>
          <span id="boardPageMeta" class="page-meta"></span>
        </div>
        <div class="search-box">
          <span class="search-icon">⌕</span>
          <input id="boardSearchInput" class="search-input" type="search" placeholder="搜索需求 / 分支 / 流程" value="${escapeHtml(state.boardSearch)}" />
          <span class="search-kbd">/</span>
        </div>
      </div>
      <div id="boardDynamic"></div>
    `;

    const sInput = $("boardSearchInput");
    bindImeSafeSearch(sInput, (val) => {
      state.boardSearch = val;
      renderBoardDynamic();
    });
  }

  function renderBoard() {
    ensureBoardShell();
    const sInput = $("boardSearchInput");
    if (sInput && document.activeElement !== sInput && sInput.value !== state.boardSearch) {
      sInput.value = state.boardSearch;
    }
    renderBoardDynamic();
  }

  function renderBoardDynamic() {
    const data = state.boardData;
    const dyn = $("boardDynamic");
    if (!data || !dyn) return;

    const summary = data.summary || {};
    const stageCounts = data.stage_counts || {};
    const projects = data.projects || [];
    const cards = getFilteredBoardCards();

    const metaEl = $("boardPageMeta");
    if (metaEl) {
      metaEl.textContent = `${summary.projects || 0} 个项目 · 超期阈值 ${data.stale_hours}h`;
    }

    const sopCount = Object.entries(stageCounts)
      .filter(([st]) => !KNOWN_STAGES.has(st))
      .reduce((acc, [, cnt]) => acc + cnt, 0);

    const kpis = [
      { id: "active", label: "在办", value: summary.active || 0 },
      { id: "stuck", label: "卡住", value: summary.stuck || 0 },
      { id: "readonly", label: "只读", value: summary.readonly || 0 },
      { id: "today", label: "今日更新", value: summary.updated_today || 0 },
      { id: "closed", label: "已归档", value: summary.closed || 0 },
    ];

    const stageStripHtml = [
      ...DEV_GATES.map((s) => stageChipHtml(s, `${s} ${STAGE_NAMES[s]}`, stageCounts[s] || 0)),
      `<span class="stage-sep">›</span>`,
      ...DEV_DELIVERY.map((s) => stageChipHtml(s, `${s} ${STAGE_NAMES[s]}`, stageCounts[s] || 0)),
      `<span class="stage-sep">|</span>`,
      ...DEBUG_STAGES.map((s) => stageChipHtml(s, `${s} ${STAGE_NAMES[s]}`, stageCounts[s] || 0)),
      ...(sopCount > 0 || cards.some((c) => !KNOWN_STAGES.has(c.stage))
        ? [`<span class="stage-sep">|</span>`, stageChipHtml("__SOP__", "专项 SOP", sopCount)]
        : []),
    ].join("");

    const byStage = {};
    const sopCards = [];
    for (const c of cards) {
      if (!KNOWN_STAGES.has(c.stage) || c.flow_kind === "sop") {
        sopCards.push(c);
      } else {
        (byStage[c.stage] = byStage[c.stage] || []).push(c);
      }
    }

    const renderLaneGroup = (title, stages) => `
      <section>
        <div class="lane-group-title">${escapeHtml(title)}</div>
        <div class="lane-row">
          ${stages
            .map((st) => {
              const items = byStage[st] || [];
              return `
                <div class="lane-col">
                  <div class="lane-col-head">
                    <span>${escapeHtml(st)} ${escapeHtml(STAGE_NAMES[st] || st)}</span>
                    <span class="lane-col-count">${items.length}</span>
                  </div>
                  <div class="lane-cards">
                    ${
                      items.length
                        ? items.map(renderRunCard).join("")
                        : `<div class="page-meta" style="padding:10px 4px;font-size:12px;">暂无任务</div>`
                    }
                  </div>
                </div>
              `;
            })
            .join("")}
        </div>
      </section>
    `;

    const sopGroupHtml =
      sopCards.length > 0
        ? `
          <section>
            <div class="lane-group-title">专项 SOP 流程</div>
            <div class="lane-row">
              <div class="lane-col" style="grid-column: 1 / -1;">
                <div class="lane-col-head">
                  <span>专项 SOP (${sopCards.length})</span>
                </div>
                <div class="lane-row">
                  ${sopCards.map(renderRunCard).join("")}
                </div>
              </div>
            </div>
          </section>
        `
        : "";

    dyn.innerHTML = `
      <div class="board-toolbar">
        <div class="kpi-bar">
          ${kpis
            .map(
              (k) => `
                <button type="button" class="kpi-pill ${state.boardKpi === k.id ? "active" : ""}" data-kpi="${k.id}">
                  <span>${k.label}</span>
                  <strong>${k.value}</strong>
                </button>
              `
            )
            .join("")}
        </div>

        <div class="filter-controls">
          <select id="boardProjectSelect" class="select-input" aria-label="按项目筛选">
            <option value="">全部项目 (${projects.length})</option>
            ${projects
              .map(
                (p) =>
                  `<option value="${escapeHtml(p.project_id)}" ${state.boardProject === p.project_id ? "selected" : ""}>${escapeHtml(p.name)} (${p.active})</option>`
              )
              .join("")}
          </select>

          <select id="boardStageSelect" class="select-input" aria-label="按阶段筛选">
            <option value="">全部阶段</option>
            ${[...DEV_GATES, ...DEV_DELIVERY, ...DEBUG_STAGES]
              .map(
                (s) =>
                  `<option value="${s}" ${state.boardStage === s ? "selected" : ""}>${s} ${STAGE_NAMES[s]}</option>`
              )
              .join("")}
            <option value="__SOP__" ${state.boardStage === "__SOP__" ? "selected" : ""}>专项 SOP</option>
          </select>
        </div>
      </div>

      <div class="stage-strip">${stageStripHtml}</div>

      ${
        projects.length === 0
          ? `<div class="empty-box">尚未注册任何项目。在任意仓库运行 <code>okf_flow.py init-profile</code> 或 <code>start</code> 后点击刷新即可显示。</div>`
          : `
            <div class="kanban-groups">
              ${renderLaneGroup("门禁 G1–G4", DEV_GATES)}
              ${renderLaneGroup("交付 P5–P11", DEV_DELIVERY)}
              ${renderLaneGroup("只读排查 O1–O2", DEBUG_STAGES)}
              ${sopGroupHtml}
            </div>
          `
      }
    `;

    dyn.querySelectorAll("[data-kpi]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.boardKpi = btn.dataset.kpi;
        renderBoardDynamic();
      });
    });

    dyn.querySelectorAll("[data-stage-chip]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const val = btn.dataset.stageChip;
        state.boardStage = state.boardStage === val ? "" : val;
        renderBoardDynamic();
      });
    });

    const pSel = $("boardProjectSelect");
    if (pSel) {
      pSel.addEventListener("change", (e) => {
        state.boardProject = e.target.value;
        renderBoardDynamic();
      });
    }

    const stSel = $("boardStageSelect");
    if (stSel) {
      stSel.addEventListener("change", (e) => {
        state.boardStage = e.target.value;
        renderBoardDynamic();
      });
    }

    dyn.querySelectorAll(".run-card").forEach((cardEl) => {
      const open = () => openRunDrawer(cardEl.dataset.projectId, cardEl.dataset.runId);
      cardEl.addEventListener("click", open);
      cardEl.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          open();
        }
      });
    });
  }

  function stageChipHtml(stageId, label, count) {
    const active = state.boardStage === stageId ? "active" : "";
    return `<button type="button" class="stage-chip ${active}" data-stage-chip="${escapeHtml(stageId)}"><span>${escapeHtml(label)}</span><span class="cnt">${count}</span></button>`;
  }

  function renderRunCard(c) {
    const staleCls = `stale-${c.staleness || "fresh"}`;
    const dotColor = projectColor(c.project);
    const riskBadge = c.risk_level
      ? `<span class="badge badge-mono badge-neutral">${escapeHtml(c.risk_level)}</span>`
      : "";
    const flowBadge = `<span class="badge badge-neutral">${escapeHtml(c.flow || "development")}</span>`;
    const releaseBadge = c.release_badge
      ? `<span class="badge badge-accent">${escapeHtml(c.release_badge)}</span>`
      : "";
    const closedBadge =
      c.run_status !== "active"
        ? `<span class="badge badge-neutral">${escapeHtml(c.run_status)}</span>`
        : "";

    return `
      <article class="run-card ${staleCls}" data-project-id="${escapeHtml(c.project_id)}" data-run-id="${escapeHtml(c.run_id)}" tabindex="0">
        <div class="run-card-title">${escapeHtml(c.title)}</div>
        <div class="run-card-meta">
          <span class="proj-dot" style="background:${dotColor};"></span>
          <span>${escapeHtml(c.project)}</span>
          <span>·</span>
          <span>${escapeHtml(c.age_label)}</span>
        </div>
        <div class="run-card-badges">
          ${flowBadge}
          ${riskBadge}
          ${gateBadgeHtml(c.gate_type, c.gate_label)}
          ${releaseBadge}
          ${closedBadge}
        </div>
        <div class="run-card-branch" title="${escapeHtml(c.branch)}">${escapeHtml(c.branch)}</div>
      </article>
    `;
  }

  /* ==================== RUN DETAIL DRAWER ==================== */
  async function openRunDrawer(projectId, runId) {
    const reqSeq = ++state.drawerReqSeq;
    state.drawerOpen = true;
    const backdrop = $("drawerBackdrop");
    const drawer = $("runDrawer");
    const body = $("drawerBody");
    backdrop.classList.remove("hidden");
    drawer.classList.remove("hidden");
    $("drawerTitle").textContent = "加载任务详情...";
    $("drawerSubtitle").textContent = runId;
    body.innerHTML = `<div class="page-meta">正在读取账本与阶段产物...</div>`;

    try {
      const detail = await fetchJson(
        `/api/run?project=${encodeURIComponent(projectId)}&run_id=${encodeURIComponent(runId)}`
      );
      if (!state.drawerOpen || reqSeq !== state.drawerReqSeq) return;
      state.drawerRun = detail;
      const firstArtifact = (detail.artifacts || [])[0];
      state.drawerArtifactName = firstArtifact ? firstArtifact.name : "";
      renderRunDrawer();
    } catch (err) {
      if (!state.drawerOpen || reqSeq !== state.drawerReqSeq) return;
      body.innerHTML = `<div class="empty-box">无法读取任务详情：${escapeHtml(err.message)}</div>`;
    }
  }

  function closeRunDrawer() {
    state.drawerOpen = false;
    state.drawerReqSeq += 1;
    $("drawerBackdrop").classList.add("hidden");
    $("runDrawer").classList.add("hidden");
    state.drawerRun = null;
  }

  function renderRunDrawer() {
    const detail = state.drawerRun;
    if (!detail) return;
    const c = detail.card;
    const step = detail.step_spec;
    const artifacts = detail.artifacts || [];
    const activeArt = artifacts.find((a) => a.name === state.drawerArtifactName) || artifacts[0];

    $("drawerTitle").textContent = c.title;
    $("drawerSubtitle").textContent = `${detail.project.name} · ${c.run_id}`;

    $("drawerBody").innerHTML = `
      <div>
        <div class="run-card-badges" style="margin-bottom:12px;">
          <span class="badge badge-accent badge-mono">${escapeHtml(c.stage)} ${escapeHtml(c.stage_name)}</span>
          <span class="badge badge-neutral">流程: ${escapeHtml(c.flow)}</span>
          ${c.risk_level ? `<span class="badge badge-mono badge-neutral">风险: ${escapeHtml(c.risk_level)}</span>` : ""}
          ${gateBadgeHtml(c.gate_type, c.gate_label)}
          <span class="badge badge-neutral">${escapeHtml(c.run_status)}</span>
        </div>

        <div class="kv-table">
          <div class="kv-row"><span class="kv-key">分支 / 基线</span><span class="kv-val badge-mono">${escapeHtml(c.branch)} → ${escapeHtml(c.base_branch)}</span></div>
          <div class="kv-row"><span class="kv-key">工作区路径</span><span class="kv-val badge-mono">${escapeHtml(c.worktree)}</span></div>
          <div class="kv-row"><span class="kv-key">最后更新</span><span class="kv-val">${escapeHtml(c.updated_at_iso)} (${escapeHtml(c.age_label)})</span></div>
          ${
            step
              ? `<div class="kv-row"><span class="kv-key">阶段权限</span><span class="kv-val">${step.allow_edit_code ? "允许改代码" : "代码只读锁"} · ${step.allow_db_readonly ? "允许只读 SQL" : "禁止 DB 查询"} · when=${escapeHtml(step.when)}</span></div>`
              : ""
          }
        </div>
      </div>

      <div>
        <div class="section-label">阶段产物预览（只读）</div>
        <div class="artifact-tabs">
          ${artifacts
            .map(
              (a) =>
                `<button type="button" class="artifact-tab ${activeArt && a.name === activeArt.name ? "active" : ""}" data-art="${escapeHtml(a.name)}">${escapeHtml(a.name)}</button>`
            )
            .join("")}
        </div>
        ${
          activeArt
            ? `<div class="md-preview">${renderSafeMarkdown(activeArt.content)}${activeArt.truncated ? `<p class="page-meta">（内容超过 64KB 已安全截断）</p>` : ""}</div>`
            : `<div class="page-meta">暂无产物文件</div>`
        }
      </div>

      <div>
        <div class="section-label">快捷 CLI 命令（复制到终端 / Agent 执行）</div>
        <div class="cmd-list">
          ${(detail.commands || [])
            .map(
              (item, idx) => `
                <div class="cmd-item">
                  <div class="cmd-item-head">
                    <span>${escapeHtml(item.label)}</span>
                    <button type="button" class="copy-mini-btn" data-copy-cmd="${idx}">复制</button>
                  </div>
                  <code class="cmd-code">${escapeHtml(item.cmd)}</code>
                </div>
              `
            )
            .join("")}
        </div>
      </div>
    `;

    document.querySelectorAll("[data-art]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.drawerArtifactName = btn.dataset.art;
        renderRunDrawer();
      });
    });

    document.querySelectorAll("[data-copy-cmd]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const cmdObj = detail.commands[Number(btn.dataset.copyCmd)];
        if (cmdObj) copyText(cmdObj.cmd, cmdObj.label);
      });
    });
  }

  /* ==================== TAB 2: CONFIG OVERVIEW (ORVIA) ==================== */
  function ensureOverviewShell() {
    if (state.mountedTab === "overview" && $("overviewDynamic")) return;
    state.mountedTab = "overview";
    $("appMain").innerHTML = `
      <div class="page-head">
        <div class="page-title-group">
          <h1 class="page-title">配置总览</h1>
          <span id="overviewPageMeta" class="page-meta"></span>
        </div>
        <div class="search-box">
          <span class="search-icon">⌕</span>
          <input id="overviewSearchInput" class="search-input" type="search" placeholder="搜索流程或操作步骤" value="${escapeHtml(state.overviewSearch)}" />
          <span class="search-kbd">/</span>
        </div>
      </div>
      <div id="overviewDynamic"></div>
    `;

    const sInput = $("overviewSearchInput");
    bindImeSafeSearch(sInput, (val) => {
      state.overviewSearch = val;
      renderOverviewDynamic();
    });
  }

  function renderOverview() {
    ensureOverviewShell();
    const sInput = $("overviewSearchInput");
    if (sInput && document.activeElement !== sInput && sInput.value !== state.overviewSearch) {
      sInput.value = state.overviewSearch;
    }
    renderOverviewDynamic();
  }

  function renderOverviewDynamic() {
    const data = state.overviewData;
    const dyn = $("overviewDynamic");
    if (!data || !dyn) return;

    const projects = data.projects || [];
    const summary = data.summary || {};

    const metaEl = $("overviewPageMeta");
    if (metaEl) {
      metaEl.textContent = `${summary.projects || 0} 个项目 / ${summary.flows || 0} 个流程`;
    }

    if (!projects.length) {
      dyn.innerHTML = `<div class="empty-box">暂无已注册项目。请在项目目录运行 <code>okf_flow.py init-profile</code> 后刷新。</div>`;
      return;
    }

    const proj = projects.find((p) => p.id === state.selectedProjectId) || projects[0];
    state.selectedProjectId = proj.id;

    const q = state.overviewSearch.trim().toLowerCase();
    const visibleFlows = proj.flows.filter((f) => {
      if (!q) return true;
      const hay = `${f.id} ${f.name} ${f.description} ${f.steps.map((s) => `${s.id} ${s.name}`).join(" ")}`.toLowerCase();
      return hay.includes(q);
    });

    const flow = visibleFlows.find((f) => f.id === state.selectedFlowId) || visibleFlows[0] || null;
    if (flow) state.selectedFlowId = flow.id;

    const selectedStep =
      flow && state.selectedStepId
        ? flow.steps.find((s) => s.id === state.selectedStepId) || null
        : null;

    dyn.innerHTML = `
      <section class="project-cards">
        ${projects
          .map((p, idx) => {
            const active = p.id === proj.id;
            return `
              <div class="proj-card ${active ? "active" : `tone-${idx % 4}`}" data-proj-id="${escapeHtml(p.id)}" tabindex="0">
                ${projectWaveSvg(active, idx)}
                <div class="proj-card-content">
                  <div class="proj-card-top">
                    <span class="proj-card-name">${escapeHtml(p.name)}</span>
                    ${active ? `<span aria-label="当前选中">✓</span>` : ""}
                  </div>
                  <div class="proj-card-sub">${p.flow_count} 个流程 · ${p.total_steps} 个操作</div>
                  <div class="proj-card-tags">
                    <span class="proj-card-tag">${escapeHtml(p.mode)}</span>
                    <span class="proj-card-tag">${escapeHtml(p.languages.join("/"))}</span>
                    ${p.active_runs > 0 ? `<span class="proj-card-tag">在办 ${p.active_runs}</span>` : ""}
                  </div>
                </div>
              </div>
            `;
          })
          .join("")}
      </section>

      <section class="overview-grid">
        <div class="panel">
          <div class="panel-head">
            <span class="panel-head-left">
              <span>流程</span>
              <span class="count-chip">${visibleFlows.length}</span>
            </span>
          </div>
          <div class="panel-body">
            <div class="flow-list">
              ${
                visibleFlows.length
                  ? visibleFlows
                      .map(
                        (f) => `
                          <div class="flow-item ${flow && f.id === flow.id ? "active" : ""}" data-flow-id="${escapeHtml(f.id)}">
                            <div class="flow-item-left">
                              <span class="flow-icon">${flowIconSvg(f)}</span>
                              <div style="min-width:0;">
                                <div class="flow-item-name">${escapeHtml(f.name)}</div>
                                <div class="flow-item-sub">${f.step_count} 个操作 · ${f.source === "project" ? "自定义" : "内置"}</div>
                              </div>
                            </div>
                            <span style="color:var(--ink-muted);">›</span>
                          </div>
                        `
                      )
                      .join("")
                  : `<div class="page-meta" style="padding:14px 6px;">无匹配流程</div>`
              }
            </div>
          </div>
        </div>

        <div class="panel">
          <div class="panel-head">
            <span class="panel-head-left">
              <span>操作序列</span>
              <span class="count-chip">${flow ? flow.step_count : 0}</span>
            </span>
            ${flow ? `<span class="badge badge-mono badge-neutral">${escapeHtml(flow.id)}</span>` : ""}
          </div>
          <div class="panel-body">
            <div class="step-list">
              ${
                flow
                  ? flow.steps
                      .map((st) => {
                        const isSel = selectedStep && selectedStep.id === st.id;
                        const num = String(st.index).padStart(2, "0");
                        const whenHint =
                          st.when && st.when !== "always"
                            ? `<div class="step-when-hint">条件: ${escapeHtml(st.when)}</div>`
                            : "";
                        return `
                          <div class="step-row ${isSel ? "active" : ""}" data-step-id="${escapeHtml(st.id)}">
                            <div class="step-row-left">
                              <span class="step-num">${num}</span>
                              <div>
                                <div class="step-title-line">
                                  <span class="step-name">${escapeHtml(st.name)}</span>
                                  <span class="step-id-tag">${escapeHtml(st.id)}</span>
                                  ${st.optional ? `<span class="badge badge-neutral">可选</span>` : ""}
                                </div>
                                ${whenHint}
                              </div>
                            </div>
                            ${gateBadgeHtml(st.gate, st.gate_label)}
                          </div>
                        `;
                      })
                      .join("")
                  : `<div class="page-meta" style="padding:14px 6px;">请选择流程</div>`
              }
            </div>
          </div>
        </div>

        <div class="panel">
          <div class="panel-head">
            <span class="panel-head-left"><span>配置详情</span></span>
            <div class="seg-control">
              <button type="button" class="seg-btn ${state.detailMode === "detail" ? "active" : ""}" data-detail-mode="detail">详情</button>
              <button type="button" class="seg-btn ${state.detailMode === "toml" ? "active" : ""}" data-detail-mode="toml">TOML</button>
              <button type="button" class="seg-btn ${state.detailMode === "profile" ? "active" : ""}" data-detail-mode="profile">Profile</button>
            </div>
          </div>
          <div class="panel-body">
            ${renderOverviewDetail(proj, flow, selectedStep, data.risk_descriptions || {})}
          </div>
        </div>
      </section>
    `;

    dyn.querySelectorAll("[data-proj-id]").forEach((el) => {
      const selectProj = () => {
        state.selectedProjectId = el.dataset.projId;
        state.selectedFlowId = "";
        state.selectedStepId = "";
        updateHash(`overview/${encodeURIComponent(state.selectedProjectId)}`, { suppressLoad: true });
        renderOverviewDynamic();
      };
      el.addEventListener("click", selectProj);
      el.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          selectProj();
        }
      });
    });

    dyn.querySelectorAll("[data-flow-id]").forEach((el) => {
      el.addEventListener("click", () => {
        state.selectedFlowId = el.dataset.flowId;
        state.selectedStepId = "";
        updateHash(
          `overview/${encodeURIComponent(state.selectedProjectId)}/${encodeURIComponent(state.selectedFlowId)}`,
          { suppressLoad: true }
        );
        renderOverviewDynamic();
      });
    });

    dyn.querySelectorAll("[data-step-id]").forEach((el) => {
      el.addEventListener("click", () => {
        const sid = el.dataset.stepId;
        state.selectedStepId = state.selectedStepId === sid ? "" : sid;
        state.detailMode = "detail";
        const suffix = state.selectedStepId ? `/${encodeURIComponent(state.selectedStepId)}` : "";
        updateHash(
          `overview/${encodeURIComponent(state.selectedProjectId)}/${encodeURIComponent(state.selectedFlowId)}${suffix}`,
          { suppressLoad: true }
        );
        renderOverviewDynamic();
      });
    });

    dyn.querySelectorAll("[data-detail-mode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.detailMode = btn.dataset.detailMode;
        renderOverviewDynamic();
      });
    });

    const backBtn = $("backToFlowBtn");
    if (backBtn) {
      backBtn.addEventListener("click", () => {
        state.selectedStepId = "";
        updateHash(
          `overview/${encodeURIComponent(state.selectedProjectId)}/${encodeURIComponent(state.selectedFlowId)}`,
          { suppressLoad: true }
        );
        renderOverviewDynamic();
      });
    }

    dyn.querySelectorAll("[data-jump-cap]").forEach((el) => {
      el.addEventListener("click", () => {
        const flowPart = flow ? `/${encodeURIComponent(flow.id)}` : "";
        updateHash(`capabilities/${encodeURIComponent(proj.id)}${flowPart}`);
      });
    });

    const copyBtn = $("copyTomlBtn");
    if (copyBtn) {
      copyBtn.addEventListener("click", () => {
        const raw = state.detailMode === "profile" ? proj.profile_toml : flow ? flow.raw_toml : "";
        copyText(raw, state.detailMode === "profile" ? "profile.toml" : flow.filename);
      });
    }
  }

  function resolveLevelFlow(routing, lvl) {
    if (routing.levels && routing.levels[lvl]) {
      return routing.levels[lvl];
    }
    const liteLevels = Array.isArray(routing.lite_levels) ? routing.lite_levels : ["L0", "L1"];
    const liteFlow = routing.lite_flow || "development-lite";
    const defaultFlow = routing.default_flow || "development";
    return liteLevels.includes(lvl) ? liteFlow : defaultFlow;
  }

  function renderOverviewDetail(proj, flow, selectedStep, riskDesc) {
    if (state.detailMode === "profile") {
      return `
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
          <span class="badge badge-mono badge-neutral">profile.toml ${proj.profile_exists ? "" : "(未初始化)"}</span>
          <button type="button" id="copyTomlBtn" class="copy-mini-btn">复制 TOML</button>
        </div>
        <pre class="code-pre">${escapeHtml(proj.profile_toml || "# profile.toml 尚未初始化，可运行 okf_flow.py init-profile 创建。")}</pre>
      `;
    }

    if (!flow) {
      return `<div class="page-meta">请从左侧选择一个流程。</div>`;
    }

    if (state.detailMode === "toml") {
      return `
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
          <span class="badge badge-mono badge-neutral">${escapeHtml(flow.filename)}</span>
          <button type="button" id="copyTomlBtn" class="copy-mini-btn">复制 TOML</button>
        </div>
        <pre class="code-pre">${escapeHtml(flow.raw_toml || "# 无原始 TOML 内容")}</pre>
      `;
    }

    if (selectedStep) {
      return `
        <button type="button" id="backToFlowBtn" class="back-link">← 返回流程总览</button>
        <div class="detail-heading">
          <h3>${escapeHtml(selectedStep.id)} ${escapeHtml(selectedStep.name)}</h3>
          ${gateBadgeHtml(selectedStep.gate, selectedStep.gate_label)}
        </div>
        <p class="detail-desc">${escapeHtml(selectedStep.template_title || "")}</p>
        <div class="kv-table">
          <div class="kv-row"><span class="kv-key">阶段产物</span><span class="kv-val badge-mono">${escapeHtml(selectedStep.artifact)}</span></div>
          <div class="kv-row"><span class="kv-key">前置依赖</span><span class="kv-val badge-mono">${selectedStep.needs.length ? escapeHtml(selectedStep.needs.join(", ")) : "无"}</span></div>
          <div class="kv-row"><span class="kv-key">触发条件</span><span class="kv-val badge-mono">${escapeHtml(selectedStep.when)}</span></div>
          <div class="kv-row"><span class="kv-key">默认下一阶段</span><span class="kv-val badge-mono">${escapeHtml(selectedStep.next_default)}</span></div>
          <div class="kv-row"><span class="kv-key">允许改代码</span><span class="kv-val">${selectedStep.allow_edit_code ? "是" : "否（只读锁）"}</span></div>
          <div class="kv-row"><span class="kv-key">只读 SQL</span><span class="kv-val">${selectedStep.allow_db_readonly ? "允许" : "禁止"}</span></div>
          <div class="kv-row"><span class="kv-key">允许跳过</span><span class="kv-val">${selectedStep.optional ? "是（可选阶段）" : "否（必经阶段）"}</span></div>
        </div>
        ${
          selectedStep.template_sections.length
            ? `
              <div class="section-label">产物模板章节</div>
              <div style="display:flex;flex-direction:column;gap:5px;font-size:12.5px;color:var(--ink-secondary);">
                ${selectedStep.template_sections.map((s) => `<div>• ${escapeHtml(s.replace(/^#+\s*/, ""))}</div>`).join("")}
              </div>
            `
            : ""
        }
      `;
    }

    const kindNames = { dev: "开发交付", debug: "只读排查", sop: "专项 SOP" };
    const routing = proj.flow_routing || {};
    const escalateEnabled = routing.escalate_on_sql !== false;
    const escalateTarget = routing.sql_auto_escalate_to || routing.default_flow || "development";
    const capsHtml = flow.requires.length
      ? flow.requires
          .map(
            (cid) =>
              `<span class="badge badge-mono badge-accent cap-link" data-jump-cap="${escapeHtml(cid)}" title="点击查看能力预检">${escapeHtml(cid)}</span>`
          )
          .join(" ")
      : `<span class="page-meta">无额外能力依赖</span>`;

    return `
      <div class="detail-heading">
        <h3>${escapeHtml(flow.name)}</h3>
        <span class="badge badge-mono badge-neutral">${escapeHtml(flow.id)}</span>
      </div>
      <p class="detail-desc">${escapeHtml(flow.description || "无描述")}</p>

      <div class="kv-table">
        <div class="kv-row"><span class="kv-key">流程标识</span><span class="kv-val badge-mono">${escapeHtml(flow.id)}</span></div>
        <div class="kv-row"><span class="kv-key">流程类型</span><span class="kv-val">${escapeHtml(kindNames[flow.kind] || flow.kind)}</span></div>
        <div class="kv-row"><span class="kv-key">配置文件</span><span class="kv-val badge-mono">${escapeHtml(flow.filename)}</span></div>
        <div class="kv-row"><span class="kv-key">操作数量</span><span class="kv-val">${flow.step_count}</span></div>
        <div class="kv-row"><span class="kv-key">依赖能力</span><span class="kv-val">${capsHtml}</span></div>
      </div>

      <div class="section-label">开发选模与风险路由（L0–L3）</div>
      <div class="kv-table" style="border-bottom:0;margin-bottom:0;padding-bottom:0;">
        ${["L0", "L1", "L2", "L3"]
          .map(
            (lvl) => `
              <div class="kv-row">
                <span class="kv-key badge-mono">${lvl}</span>
                <span class="kv-val">
                  <span class="badge badge-mono badge-neutral">${escapeHtml(resolveLevelFlow(routing, lvl))}</span>
                  <span class="page-meta" style="margin-left:4px;font-size:11.5px;">${escapeHtml(riskDesc[lvl] || "")}</span>
                </span>
              </div>
            `
          )
          .join("")}
        <div class="kv-row">
          <span class="kv-key">SQL 升级</span>
          <span class="kv-val">${
            escalateEnabled
              ? `触及 SQL/迁移自动升级至 <span class="badge badge-mono badge-accent">${escapeHtml(escalateTarget)}</span>`
              : `<span class="badge badge-neutral">已关闭（escalate_on_sql = false）</span>`
          }</span>
        </div>
      </div>
    `;
  }

  /* ==================== TAB 3: CAPABILITIES & DOCTOR ==================== */
  function renderCapabilities() {
    state.mountedTab = "capabilities";
    const data = state.doctorData;
    const projects = data.projects || [];
    const selectorProjects = data.all_projects && data.all_projects.length ? data.all_projects : projects;
    if (!projects.length) {
      $("appMain").innerHTML = `<div class="empty-box">暂无已注册项目可供预检。</div>`;
      return;
    }

    const activeProj = projects.find((p) => p.id === state.doctorProjectId) || projects[0];
    state.doctorProjectId = activeProj.id;

    const brainBadge =
      activeProj.okf_brain_status === "ok"
        ? `<span class="badge badge-ok">已连接 (${escapeHtml(activeProj.okf_brain)})</span>`
        : activeProj.okf_brain_status === "missing"
        ? `<span class="badge badge-warn">目录缺失 (${escapeHtml(activeProj.okf_brain)})</span>`
        : `<span class="badge badge-neutral">未配置（独立模式）</span>`;

    $("appMain").innerHTML = `
      <div class="page-head">
        <div class="page-title-group">
          <h1 class="page-title">能力与环境预检</h1>
          <span class="page-meta">实时运行 okf-flow doctor · 跨工具能力状态</span>
        </div>
        <div class="filter-controls">
          <select id="doctorProjSelect" class="select-input" aria-label="选择项目">
            ${selectorProjects
              .map(
                (p) =>
                  `<option value="${escapeHtml(p.id)}" ${p.id === activeProj.id ? "selected" : ""}>${escapeHtml(p.name)}</option>`
              )
              .join("")}
          </select>
          <select id="doctorFlowSelect" class="select-input" aria-label="按流程过滤">
            <option value="">全部能力（项目全量）</option>
            ${(activeProj.available_flows || [])
              .map(
                (f) =>
                  `<option value="${escapeHtml(f.id)}" ${state.doctorFlowId === f.id ? "selected" : ""}>${escapeHtml(f.name)} (${escapeHtml(f.id)})</option>`
              )
              .join("")}
          </select>
          <button type="button" id="recheckDoctorBtn" class="copy-mini-btn" style="height:36px;">重新检测</button>
        </div>
      </div>

      <div class="security-banner">
        <span>🔒 严格脱敏保障：环境变量仅检测是否已配置（<code>SET</code> / <code>MISSING</code>），绝不读取、传输或展示任何密钥明文。</span>
      </div>

      <div class="stat-grid">
        <div class="stat-card">
          <div class="stat-label">就绪能力</div>
          <div class="stat-value" style="color:var(--green);">${activeProj.ready_count}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">缺失 / 未就绪</div>
          <div class="stat-value" style="color:${activeProj.missing_count > 0 ? "var(--red)" : "var(--ink)"};">${activeProj.missing_count}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">项目配置 (profile.toml)</div>
          <div style="margin-top:6px;">
            ${activeProj.profile_exists ? `<span class="badge badge-ok">已初始化</span>` : `<span class="badge badge-warn">未初始化</span>`}
            <span class="badge badge-neutral" style="margin-left:4px;">${escapeHtml(activeProj.mode)}</span>
          </div>
        </div>
        <div class="stat-card">
          <div class="stat-label">OKF 项目大脑</div>
          <div style="margin-top:6px;">${brainBadge}</div>
        </div>
      </div>

      <div class="cap-grid">
        ${(activeProj.capabilities || [])
          .map((cap) => {
            const statusBadge = cap.ok
              ? `<span class="badge badge-ok">READY</span>`
              : cap.configured
              ? `<span class="badge badge-fail">MISSING</span>`
              : `<span class="badge badge-warn">UNDEFINED</span>`;

            const checks = [];
            if (cap.cmd_binary) {
              checks.push(
                `<span class="badge badge-mono ${cap.cmd_ok ? "badge-ok" : "badge-fail"}">cmd: ${escapeHtml(cap.cmd_binary)} = ${cap.cmd_ok ? "OK" : "MISSING"}</span>`
              );
            }
            for (const envItem of cap.env_checks || []) {
              checks.push(
                `<span class="badge badge-mono ${envItem.present ? "badge-ok" : "badge-fail"}">env: ${escapeHtml(envItem.name)} = ${envItem.present ? "SET" : "MISSING"}</span>`
              );
            }
            const usedBy = (cap.used_by_flows || []).length
              ? `<div style="display:flex;gap:5px;flex-wrap:wrap;align-items:center;font-size:12px;color:var(--ink-muted);"><span>关联流程:</span>${cap.used_by_flows
                  .map((fid) => `<span class="badge badge-mono badge-neutral">${escapeHtml(fid)}</span>`)
                  .join("")}</div>`
              : "";

            return `
              <div class="cap-card">
                <div class="cap-card-head">
                  <span class="cap-card-id">${escapeHtml(cap.id)}</span>
                  ${statusBadge}
                </div>
                <div style="font-size:13px;color:var(--ink-secondary);">${escapeHtml(cap.description)}</div>
                <div class="cap-checks">${checks.join("") || `<span class="badge badge-neutral">无外部依赖</span>`}</div>
                ${usedBy}
                ${!cap.ok && cap.hint ? `<div class="cap-hint">💡 ${escapeHtml(cap.hint)}</div>` : ""}
              </div>
            `;
          })
          .join("")}
      </div>

      <div class="panel" style="margin-top:18px;">
        <div class="panel-head">
          <span>项目环境摘要</span>
          <button type="button" id="copyDoctorCmdBtn" class="copy-mini-btn">复制 doctor 命令</button>
        </div>
        <div class="panel-body">
          <div class="kv-table" style="border-bottom:0;margin-bottom:0;padding-bottom:0;">
            <div class="kv-row"><span class="kv-key">账本路径</span><span class="kv-val badge-mono">${escapeHtml(activeProj.flow_root)}</span></div>
            <div class="kv-row"><span class="kv-key">仓库目录</span><span class="kv-val badge-mono">${escapeHtml(activeProj.repo_dir)}</span></div>
            <div class="kv-row"><span class="kv-key">语言 / 栈</span><span class="kv-val">${escapeHtml(activeProj.languages.join(", "))} · ${escapeHtml(activeProj.stack)}</span></div>
            <div class="kv-row"><span class="kv-key">基线 / 平台</span><span class="kv-val badge-mono">${escapeHtml(activeProj.base_branch)} · ${escapeHtml(activeProj.provider)}</span></div>
          </div>
        </div>
      </div>
    `;

    $("doctorProjSelect").addEventListener("change", (e) => {
      state.doctorProjectId = e.target.value;
      state.doctorFlowId = "";
      if (!updateHash(`capabilities/${encodeURIComponent(state.doctorProjectId)}`)) {
        loadCurrentTab();
      }
    });

    $("doctorFlowSelect").addEventListener("change", (e) => {
      state.doctorFlowId = e.target.value;
      const suffix = state.doctorFlowId ? `/${encodeURIComponent(state.doctorFlowId)}` : "";
      if (!updateHash(`capabilities/${encodeURIComponent(state.doctorProjectId)}${suffix}`)) {
        loadCurrentTab();
      }
    });

    $("recheckDoctorBtn").addEventListener("click", () => {
      loadCurrentTab();
      showToast("已完成能力重新检测");
    });

    $("copyDoctorCmdBtn").addEventListener("click", () => {
      const flowFlag = state.doctorFlowId ? ` --flow ${state.doctorFlowId}` : "";
      const cmd = `python3 ~/.agents/skills/okf-flow/scripts/okf_flow.py doctor --root "${activeProj.flow_root}"${flowFlag}`;
      copyText(cmd, "doctor 命令");
    });
  }

  /* ==================== THEME & GLOBAL CONTROLS ==================== */
  function initTheme() {
    const saved = localStorage.getItem("okf_flow_ui_theme");
    if (saved === "dark" || saved === "light") {
      document.documentElement.dataset.theme = saved;
    }
  }

  function toggleTheme() {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    localStorage.setItem("okf_flow_ui_theme", next);
  }

  function toggleAutoRefresh() {
    state.autoRefresh = !state.autoRefresh;
    $("autoRefreshBtn").classList.toggle("active", state.autoRefresh);
    clearInterval(state.autoTimer);
    if (state.autoRefresh) {
      state.autoTimer = setInterval(() => loadCurrentTab(), 30000);
      showToast("已开启 30 秒自动刷新");
    } else {
      showToast("已关闭自动刷新");
    }
  }

  function bindGlobalEvents() {
    window.addEventListener("hashchange", () => {
      if (state.suppressNextHashLoad) {
        state.suppressNextHashLoad = false;
        return;
      }
      parseHash();
      loadCurrentTab();
    });

    $("refreshBtn").addEventListener("click", () => {
      loadCurrentTab();
      showToast("已刷新");
    });
    $("autoRefreshBtn").addEventListener("click", toggleAutoRefresh);
    $("themeBtn").addEventListener("click", toggleTheme);
    $("drawerCloseBtn").addEventListener("click", closeRunDrawer);
    $("drawerBackdrop").addEventListener("click", closeRunDrawer);

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        closeRunDrawer();
        return;
      }
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      const tag = (e.target && e.target.tagName) || "";
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (e.key === "/") {
        const input = $("boardSearchInput") || $("overviewSearchInput");
        if (input) {
          e.preventDefault();
          input.focus();
        }
      } else if (e.key === "r" || e.key === "R") {
        loadCurrentTab();
        showToast("已刷新");
      }
    });
  }

  initTheme();
  bindGlobalEvents();
  parseHash();
  loadCurrentTab();
})();
